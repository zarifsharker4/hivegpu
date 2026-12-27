"""Generate or fix code. Hosted LLM API when a key is set, else a local model on the GPU."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import requests

from .base import JobContext, JobError, register_job

SYSTEM_PROMPT = ("You are a precise coding assistant. Return only the requested code or text, "
                 "without markdown fences or extra explanation.")
_PIPELINES: Dict[str, Any] = {}


def pick_provider() -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    return "local"


def _openai(prompt: str, model: str) -> str:
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
        json={"model": model or "gpt-4o-mini", "temperature": 0.2,
              "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]},
        timeout=120,
    )
    if resp.status_code >= 400:
        raise JobError(f"OpenAI API error {resp.status_code}: {resp.text[:300]}")
    return resp.json()["choices"][0]["message"]["content"]


def _anthropic(prompt: str, model: str) -> str:
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
        json={"model": model or "claude-3-5-sonnet-latest", "max_tokens": 2048,
              "system": SYSTEM_PROMPT, "messages": [{"role": "user", "content": prompt}]},
        timeout=120,
    )
    if resp.status_code >= 400:
        raise JobError(f"Anthropic API error {resp.status_code}: {resp.text[:300]}")
    blocks = resp.json().get("content") or []
    return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def _gemini(prompt: str, model: str) -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    resp = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model or 'gemini-2.0-flash'}:generateContent",
        params={"key": key},
        json={"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
              "contents": [{"parts": [{"text": prompt}]}]},
        timeout=120,
    )
    if resp.status_code >= 400:
        raise JobError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")
    candidates = resp.json().get("candidates") or []
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts)


def _local(prompt: str, model: str, ctx: JobContext) -> str:
    try:
        from transformers import pipeline  # type: ignore
    except ImportError:
        raise JobError("No LLM API key and transformers is not installed. Set OPENAI_API_KEY, ANTHROPIC_API_KEY "
                       "or GEMINI_API_KEY in the notebook secrets, or run: pip install transformers accelerate")
    model_id = model or "Qwen/Qwen2.5-Coder-1.5B-Instruct"
    if model_id not in _PIPELINES:
        ctx.log(f"loading local model {model_id} (the first run downloads it)")
        _PIPELINES[model_id] = pipeline("text-generation", model=model_id, device_map="auto", torch_dtype="auto")
    pipe = _PIPELINES[model_id]
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
    out = pipe(messages, max_new_tokens=1024, do_sample=False)
    generated = out[0]["generated_text"] if out else ""
    if isinstance(generated, list):
        last = generated[-1]
        return str(last.get("content") if isinstance(last, dict) else last)
    text = str(generated)
    return text.split(SYSTEM_PROMPT)[-1].strip() if SYSTEM_PROMPT in text else text


def strip_fences(text: str) -> str:
    text = (text or "").strip()
    match = re.match(r"^```[A-Za-z0-9_+-]*\n(.*)\n```$", text, flags=re.S)
    return match.group(1).strip() if match else text


def generate_text(prompt: str, model: str, provider: str, ctx: JobContext) -> str:
    if provider == "openai":
        text = _openai(prompt, model)
    elif provider == "anthropic":
        text = _anthropic(prompt, model)
    elif provider == "gemini":
        text = _gemini(prompt, model)
    else:
        text = _local(prompt, model, ctx)
    return strip_fences(text)


def build_prompt(ctx: JobContext, p: Dict[str, Any], mode: str) -> str:
    parts: List[str] = []
    language = p.get("language") or "python"
    context_paths = p.get("context") or []
    if isinstance(context_paths, str):
        context_paths = [c.strip() for c in context_paths.split(",") if c.strip()]
    if p.get("use_all_context"):
        context_paths = [f["name"] for f in ctx.ws.list_files()]
    for name in context_paths[:6]:
        try:
            text = ctx.ws.download_file(name).decode("utf-8", errors="replace")[:6000]
            parts.append(f"Context file files/{name}:\n{text}")
        except Exception as exc:
            ctx.log(f"context {name} skipped: {exc}")
    if mode == "fix":
        code = p.get("input_code")
        if not code and p.get("input_file"):
            code = ctx.ws.download_file(str(p["input_file"])).decode("utf-8", errors="replace")
        if not code and p.get("source_job"):
            record = ctx.ws.get_job_record(str(p["source_job"])) or {}
            for art in (record.get("result") or {}).get("artifacts") or []:
                if str(art.get("name", "")).endswith((".py", ".js", ".ts", ".txt", ".sh")):
                    code = ctx.ws.artifacts.get(art).decode("utf-8", errors="replace")
                    break
        if not code:
            raise JobError("codegen fix mode needs input_code, input_file (under files/) or source_job")
        error = p.get("error") or p.get("prompt") or ""
        parts.append(f"Language: {language}\nFix the code below.\nProblem or error:\n{error[:3000]}\n\n"
                     f"Code:\n{code[:12000]}\n\nReturn the complete fixed code only.")
    else:
        request = p.get("prompt") or ""
        if not request:
            raise JobError("codegen generate mode needs a prompt")
        parts.append(f"Language: {language}\nTask:\n{request}\n\nReturn only the code.")
    return "\n\n".join(parts)


EXT_BY_LANGUAGE = {"python": "py", "py": "py", "javascript": "js", "js": "js", "typescript": "ts", "ts": "ts",
                   "html": "html", "css": "css", "bash": "sh", "shell": "sh", "json": "json", "sql": "sql",
                   "markdown": "md"}


@register_job(
    "codegen",
    description="Generate code from a prompt, or fix code from an error message, with a hosted LLM API or a local model on the worker GPU.",
    params_help={
        "mode": "generate (default) or fix",
        "prompt": "what to write (generate mode)",
        "language": "python, javascript, bash, ...",
        "context": "comma list of files in files/ to include in the prompt",
        "input_code": "code to fix (fix mode)",
        "input_file": "file under files/ to fix (fix mode)",
        "error": "error message or problem for fix mode",
        "model": "model name for the chosen provider",
        "provider": "auto, openai, anthropic, gemini or local",
        "output_file": "name under outputs/<job>/code/",
    },
    needs_gpu=False,
)
def run_codegen(ctx: JobContext) -> Dict[str, Any]:
    p = ctx.params
    mode = "fix" if str(p.get("mode") or "generate").lower() == "fix" else "generate"
    choice = str(p.get("provider") or "auto")
    provider = pick_provider() if choice == "auto" else choice
    cp = ctx.load_checkpoint().get("codegen") or {}
    if not cp.get("planned"):
        cp = {"planned": True, "mode": mode, "provider": provider, "prompt": build_prompt(ctx, p, mode)}
        ctx.checkpoint({"codegen": cp})
    ctx.tick(progress=15, stage=f"calling {cp['provider']} ({cp['mode']})")
    if not cp.get("code"):
        ctx.log(f"asking {cp['provider']} model {p.get('model') or '(default)'} to {cp['mode']} code")
        cp["code"] = generate_text(cp["prompt"], str(p.get("model") or ""), cp["provider"], ctx)
        if not cp["code"].strip():
            raise JobError("the model returned empty output")
        ctx.checkpoint({"codegen": cp})
    ctx.tick(progress=85, stage="saving code")
    filename = str(p.get("output_file") or ("fixed_code" if mode == "fix" else "generated"))
    if "." not in filename:
        filename += "." + EXT_BY_LANGUAGE.get(str(p.get("language") or "python").lower(), "txt")
    entry = ctx.save_output("code/" + filename, cp["code"].encode("utf-8"),
                           note=f"codegen {mode} via {cp['provider']}")
    return {"result_text": cp["code"][:6000], "code": cp["code"], "artifacts": [entry],
            "provider": cp["provider"], "mode": mode}
