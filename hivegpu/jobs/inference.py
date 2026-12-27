"""Host an AI model as an HTTP inference server while the worker session is alive."""
from __future__ import annotations

import os
import platform
import re
import shutil
import stat
import subprocess
import threading
import time
import urllib.request
from typing import Any, Dict, Optional, Tuple

from .base import JobContext, JobError, register_job

DEFAULT_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


def _ensure_cloudflared(workdir, ctx: JobContext) -> Optional[str]:
    """Find cloudflared or download it for a public quick tunnel (no account needed)."""
    found = shutil.which("cloudflared")
    if found:
        return found
    if os.environ.get("HIVE_NO_DOWNLOAD_CLOUDFLARED"):
        return None
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("aarch64", "arm64") else "amd64"
    url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-{arch}"
    target = workdir / "cloudflared"
    if not target.exists():
        ctx.log("downloading cloudflared for a public quick tunnel")
        try:
            urllib.request.urlretrieve(url, target)
            target.chmod(target.stat().st_mode | stat.S_IEXEC)
        except Exception as exc:
            ctx.log(f"could not download cloudflared: {exc}")
            return None
    return str(target)


def _start_tunnel(ctx: JobContext, port: int) -> Tuple[Optional[subprocess.Popen], Optional[str]]:
    binary = _ensure_cloudflared(ctx.workdir, ctx)
    if not binary:
        ctx.log("tunnel skipped: cloudflared is not available")
        return None, None
    proc = subprocess.Popen([binary, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
                            cwd=str(ctx.workdir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    holder: Dict[str, Optional[str]] = {"url": None}

    def _reader() -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if match and not holder["url"]:
                holder["url"] = match.group(0)

    threading.Thread(target=_reader, daemon=True).start()
    deadline = time.time() + 30
    while time.time() < deadline and not holder["url"] and proc.poll() is None:
        ctx.tick()
        time.sleep(0.5)
    if not holder["url"]:
        ctx.log("tunnel did not start; the local URL still works inside the session")
        proc.terminate()
        return None, None
    return proc, holder["url"]


def _build_app(pipe: Any, model_id: str) -> Any:
    from fastapi import FastAPI  # type: ignore
    from pydantic import BaseModel  # type: ignore

    app = FastAPI(title="HiveGPU inference")

    class GenerateBody(BaseModel):
        prompt: str
        max_new_tokens: int = 128
        temperature: float = 0.2

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"ok": True, "model": model_id}

    @app.get("/v1/models")
    def models() -> Dict[str, Any]:
        return {"data": [{"id": model_id, "object": "model"}]}

    def _run(prompt: str, max_new_tokens: int, temperature: float) -> str:
        out = pipe(prompt, max_new_tokens=max_new_tokens, do_sample=temperature > 0,
                   temperature=max(temperature, 0.01))
        if isinstance(out, list) and out:
            first = out[0]
            text = str(first.get("generated_text", "")) if isinstance(first, dict) else str(first)
        else:
            text = str(out)
        if text.startswith(prompt):
            text = text[len(prompt):]
        return text.strip()

    @app.post("/generate")
    def generate(body: GenerateBody) -> Dict[str, str]:
        return {"text": _run(body.prompt, body.max_new_tokens, body.temperature)}

    @app.post("/v1/chat/completions")
    def chat(body: Dict[str, Any]) -> Dict[str, Any]:
        messages = body.get("messages") or []
        prompt = "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in messages) + "\nassistant:"
        text = _run(prompt, int(body.get("max_tokens") or 128), float(body.get("temperature") or 0.2))
        return {"id": "chatcmpl-hivegpu", "object": "chat.completion", "model": model_id,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                             "finish_reason": "stop"}]}

    return app


@register_job(
    "inference",
    description="Host an AI model on the T4 as an HTTP inference API while the worker session is alive. Publishes the endpoint to state/endpoints/ with an optional trycloudflare tunnel.",
    params_help={
        "model": "Hugging Face model id (default Qwen/Qwen2.5-1.5B-Instruct)",
        "port": "local port (default 8000)",
        "duration_minutes": "how long to serve (default 45, 0 = until session ends)",
        "tunnel": "true: open a public trycloudflare.com URL (default true)",
    },
)
def run_inference(ctx: JobContext) -> Dict[str, Any]:
    p = ctx.params
    model_id = str(p.get("model") or DEFAULT_MODEL)
    port = int(p.get("port") or 8000)
    duration_min = float(p.get("duration_minutes") if p.get("duration_minutes") is not None else 45)
    use_tunnel = bool(p.get("tunnel", True))
    try:
        import torch  # type: ignore
        from transformers import pipeline  # type: ignore
        import uvicorn  # type: ignore
        from fastapi import FastAPI  # noqa: F401
    except ImportError as exc:
        raise JobError("inference needs torch, transformers, accelerate, fastapi and uvicorn. "
                       f"Install them with: pip install torch transformers accelerate fastapi uvicorn ({exc})")
    ctx.tick(progress=5, stage=f"loading {model_id}")
    ctx.log(f"loading {model_id}")
    try:
        pipe = pipeline("text-generation", model=model_id, device_map="auto", torch_dtype="auto")
    except Exception as exc:
        raise JobError(f"could not load model {model_id}: {exc}")
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    ctx.log(f"model loaded on {gpu}")
    app = _build_app(pipe, model_id)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    time.sleep(1.5)
    local_url = f"http://127.0.0.1:{port}"
    tunnel_proc: Optional[subprocess.Popen] = None
    public_url: Optional[str] = None
    if use_tunnel:
        tunnel_proc, public_url = _start_tunnel(ctx, port)
    base = public_url or local_url
    ctx.tick(progress=100, stage=f"serving at {base}")
    started = time.time()
    endpoint = {
        "job_id": ctx.job_id, "model": model_id, "account": ctx.account, "gpu": gpu,
        "local_url": local_url, "public_url": public_url, "health": base + "/health",
        "openai_base_url": base + "/v1",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_minutes": duration_min,
        "note": "These URLs work only while this worker session is alive.",
    }
    ctx.ws.endpoint_save(ctx.job_id, endpoint)
    ctx.log(f"endpoint ready: {base}")
    deadline = started + duration_min * 60 if duration_min > 0 else None
    try:
        while not server.should_exit:
            ctx.tick(stage=f"serving at {base}")
            if deadline and time.time() >= deadline:
                ctx.log(f"served for {duration_min:.0f} minutes, shutting down")
                break
            time.sleep(5)
    finally:
        try:
            ctx.ws.endpoint_remove(ctx.job_id)
        except Exception:
            pass
        server.should_exit = True
        if tunnel_proc is not None:
            tunnel_proc.terminate()
    return {"result_text": f"Served {model_id} for {int((time.time() - started) // 60)} min at {base}.",
            "endpoint": endpoint, "artifacts": []}
