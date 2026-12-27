"""Render a video from a skill and a prompt. Scenes are chunks; every finished scene is checkpointed."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import JobContext, JobError, register_job

DEFAULTS = {
    "fps": 24, "width": 1280, "height": 720, "per_scene_seconds": 4.5, "max_scenes": 6,
    "palette": ["#0b1120", "#111827", "#f59e0b", "#f8fafc", "#38bdf8"],
}


def _slug(text: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text).strip().lower()).strip("-")
    return value or "hivegpu-video"


def _sentences(prompt: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", (prompt or "").strip())
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p.strip()]


def _title_from(prompt: str) -> str:
    first = _sentences(prompt)
    title = first[0] if first else "HiveGPU video"
    title = title.rstrip(".!?")
    return (title[:40] + "...") if len(title) > 43 else title


def build_plan(prompt: str, skill: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
    meta: Dict[str, Any] = dict(skill.get("meta") or {})
    fps = int(params.get("fps") or meta.get("fps") or DEFAULTS["fps"])
    width = int(params.get("width") or meta.get("width") or DEFAULTS["width"])
    height = int(params.get("height") or meta.get("height") or DEFAULTS["height"])
    max_scenes = max(1, int(params.get("max_scenes") or meta.get("max_scenes") or DEFAULTS["max_scenes"]))
    palette = params.get("palette") or meta.get("palette") or DEFAULTS["palette"]
    if isinstance(palette, str):
        palette = [p.strip() for p in palette.split(",") if p.strip()]
    palette = [str(c) for c in palette]
    while len(palette) < 5:
        palette.append(DEFAULTS["palette"][len(palette)])
    sentences = _sentences(prompt) or ["HiveGPU"]
    if len(sentences) > max_scenes:
        per = (len(sentences) + max_scenes - 1) // max_scenes
        sentences = [" ".join(sentences[i:i + per]) for i in range(0, len(sentences), per)][:max_scenes]
    total = len(sentences)
    duration = params.get("duration_seconds")
    if duration:
        per_scene = max(2.0, min(float(duration) / total, 30.0))
    else:
        per_scene = float(params.get("per_scene_seconds") or meta.get("per_scene_seconds") or DEFAULTS["per_scene_seconds"])
    title = str(params.get("title") or _title_from(prompt))
    scenes = [
        {"index": i, "heading": ("1. " + title) if i == 0 else f"{i + 1}", "text": text,
         "seconds": round(per_scene, 2)}
        for i, text in enumerate(sentences)
    ]
    return {"title": title, "fps": fps, "width": width, "height": height, "palette": palette,
            "scenes": scenes, "duration": round(per_scene * total, 2), "skill": skill.get("name")}


def ffmpeg_bin() -> str:
    candidate = os.environ.get("HIVE_FFMPEG") or shutil.which("ffmpeg")
    if candidate:
        return candidate
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise JobError("ffmpeg not found. Install it with: pip install imageio-ffmpeg (or use a skill with entrypoint.py)")


def _run(cmd: List[Any], cwd: Path, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], cwd=str(cwd), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=timeout)


def _font(size: int):
    from PIL import ImageFont  # type: ignore

    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(text: str, font: Any, max_width: int, draw: Any) -> List[str]:
    lines: List[str] = []
    current = ""
    for word in text.split():
        trial = (current + " " + word).strip()
        try:
            too_wide = draw.textlength(trial, font=font) > max_width
        except Exception:
            too_wide = len(trial) > max_width // (font.size if hasattr(font, "size") else 20)
        if too_wide and current:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines[:8]


def render_card(scene: Dict[str, Any], plan: Dict[str, Any], out_png: Path) -> None:
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        raise JobError("Pillow is missing. Install it with: pip install pillow imageio-ffmpeg (or use a skill with entrypoint.py)")
    width, height = plan["width"], plan["height"]
    bg, panel, accent, ink, accent2 = plan["palette"][:5]
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([int(width * 0.05), int(height * 0.12), int(width * 0.95), int(height * 0.82)],
                           radius=int(height * 0.05), fill=panel)
    draw.rectangle([0, int(height * 0.82), width, height], fill=accent)
    draw.rectangle([0, 0, width, int(height * 0.035)], fill=accent2)
    draw.text((int(width * 0.09), int(height * 0.17)), str(scene["heading"])[:44], font=_font(int(height * 0.085)), fill=accent)
    draw.rectangle([int(width * 0.09), int(height * 0.30), int(width * 0.28), int(height * 0.308)], fill=accent2)
    text_font = _font(int(height * 0.068))
    y = int(height * 0.36)
    for line in _wrap(scene["text"], text_font, int(width * 0.80), draw):
        draw.text((int(width * 0.09), y), line, font=text_font, fill=ink)
        y += int(height * 0.092)
    footer = f"HiveGPU . {plan['title']} . scene {scene['index'] + 1}/{len(plan['scenes'])}"
    draw.text((int(width * 0.09), int(height * 0.875)), footer[:90], font=_font(int(height * 0.045)), fill=bg)
    image.save(out_png)


def render_scene(scene: Dict[str, Any], plan: Dict[str, Any], out_mp4: Path, workdir: Path) -> None:
    png = workdir / f"card-{scene['index']:03d}.png"
    render_card(scene, plan, png)
    cmd = [ffmpeg_bin(), "-y", "-loop", "1", "-framerate", str(plan["fps"]), "-t", str(scene["seconds"]),
           "-i", str(png), "-vf", f"scale={plan['width']}:{plan['height']},format=yuv420p", "-r", str(plan["fps"]),
           "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-movflags", "+faststart", str(out_mp4)]
    res = _run(cmd, workdir)
    if res.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size == 0:
        raise JobError("ffmpeg could not encode a scene: " + (res.stdout or "")[-600:])


def concat_scenes(chunk_paths: List[Path], out_mp4: Path, workdir: Path) -> None:
    listing = workdir / "concat.txt"
    listing.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in chunk_paths), encoding="utf-8")
    ffmpeg = ffmpeg_bin()
    res = _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
                "-movflags", "+faststart", str(out_mp4)], workdir)
    if res.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size == 0:
        res = _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c:v", "libx264",
                    "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4)], workdir)
    if res.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size == 0:
        raise JobError("ffmpeg could not join the scenes: " + (res.stdout or "")[-600:])


def _prompt_for(ctx: JobContext, params: Dict[str, Any], prompt_override: Optional[str]) -> str:
    prompt = (prompt_override or params.get("prompt") or "").strip()
    parent_id = str(params.get("parent_job") or ctx.job.get("parent") or "")
    if not prompt and parent_id:
        parent = ctx.ws.get_job_record(parent_id) or {}
        prompt = str((parent.get("result") or {}).get("result_text") or "").strip()
    if not prompt and params.get("prompt_from_parent"):
        for other in ctx.ws.list_done():
            if other.get("kind") == "codegen" and (other.get("result") or {}).get("result_text"):
                prompt = str(other["result"]["result_text"]).strip()
                break
    return prompt


def render_video(ctx: JobContext, params: Dict[str, Any], state_key: str = "render",
                 prompt_override: Optional[str] = None) -> Dict[str, Any]:
    skill_name = str(params.get("skill") or "story_cards")
    skill = ctx.skill(skill_name)
    if skill is None:
        raise JobError(f"skill '{skill_name}' not found. Add skills/{skill_name}/SKILL.md to the workspace first.")
    prompt = _prompt_for(ctx, params, prompt_override)
    if not prompt:
        raise JobError("video_render needs a prompt (or prompt_from_parent: true, or a parent job with result_text).")
    cp = ctx.load_checkpoint().get(state_key) or {}
    if "plan" not in cp:
        cp = {"plan": build_plan(prompt, skill, params), "done": [], "skill": skill_name}
        ctx.checkpoint({state_key: cp})
    plan = cp["plan"]
    total = len(plan["scenes"])
    work = ctx.workdir / state_key
    chunks_dir = work / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    entry_name = (skill.get("meta") or {}).get("entrypoint") or ("entrypoint.py" if "entrypoint.py" in skill["files"] else None)
    if entry_name:
        return run_skill_entry(ctx, skill, prompt, cp, state_key, str(entry_name))
    ctx.log(f"skill '{skill_name}': {total} scenes, {plan['width']}x{plan['height']} at {plan['fps']} fps, {plan['duration']}s")
    for i, scene in enumerate(plan["scenes"]):
        if i in cp["done"]:
            ctx.log(f"scene {i + 1}/{total} already rendered (checkpoint), skipping")
            continue
        ctx.tick(progress=5 + 85 * len(cp["done"]) / total, stage=f"scene {i + 1}/{total}")
        out_chunk = chunks_dir / f"scene-{i:03d}.mp4"
        render_scene(scene, plan, out_chunk, work)
        ctx.log(f"scene {i + 1}/{total} rendered ({out_chunk.stat().st_size} bytes)")
        cp["done"].append(i)
        ctx.checkpoint({state_key: cp})
    ctx.tick(progress=94, stage="joining scenes")
    filename = str(params.get("filename") or _slug(plan["title"]))
    if not filename.endswith(".mp4"):
        filename += ".mp4"
    final = work / filename
    concat_scenes([chunks_dir / f"scene-{i:03d}.mp4" for i in range(total)], final, work)
    entry = ctx.save_output(filename, final.read_bytes(), note=f"video_render skill={skill_name} scenes={total}")
    return {"result_text": f"Rendered {filename} ({total} scenes, {plan['duration']}s) with skill '{skill_name}'.",
            "artifacts": [entry], "video": entry, "filename": filename, "local_path": str(final), "scenes": total}


def run_skill_entry(ctx: JobContext, skill: Dict[str, Any], prompt: str, cp: Dict[str, Any],
                    state_key: str, entry_name: str) -> Dict[str, Any]:
    work = ctx.workdir / state_key
    skill_dir = work / "skill"
    skill_dir.mkdir(parents=True, exist_ok=True)
    for rel, data in skill["files"].items():
        dest = skill_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    entry_path = skill_dir / entry_name
    if not entry_path.exists():
        raise JobError(f"skill '{skill['name']}' has no {entry_name} file")
    out_dir = work / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    prompt_file = work / "prompt.txt"
    prompt_file.write_text(prompt, encoding="utf-8")
    checkpoint_file = work / "skill-checkpoint.json"
    if not checkpoint_file.exists():
        checkpoint_file.write_text(json.dumps(cp.get("skill_state") or {}, indent=2), encoding="utf-8")
    env = {
        "HIVE_JOB_ID": ctx.job_id, "HIVE_PROMPT": prompt, "HIVE_PROMPT_FILE": str(prompt_file),
        "HIVE_OUT_DIR": str(out_dir), "HIVE_WORKDIR": str(work), "HIVE_SKILL_DIR": str(skill_dir),
        "HIVE_CHECKPOINT": str(checkpoint_file), "HIVE_CONTEXT_DIR": str(ctx.context_dir()),
        "HIVE_SKILL": str(skill["name"]),
    }
    ctx.tick(progress=10, stage=f"skill {skill['name']} entrypoint")
    try:
        ctx.run_command([sys.executable, str(entry_path)], cwd=skill_dir, env=env,
                        label=f"{skill['name']}/{entry_name}")
    except Exception:
        try:
            cp["skill_state"] = json.loads(checkpoint_file.read_text(encoding="utf-8"))
            ctx.checkpoint({state_key: cp})
        except Exception:
            pass
        raise
    try:
        cp["skill_state"] = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    except Exception:
        pass
    files = sorted(p for p in out_dir.rglob("*") if p.is_file())
    if not files:
        raise JobError(f"skill '{skill['name']}' finished but wrote no files to HIVE_OUT_DIR")
    artifacts = []
    ctx.tick(progress=90, stage="uploading skill outputs")
    for path in files:
        rel = path.relative_to(out_dir).as_posix()
        artifacts.append(ctx.save_output(rel, path.read_bytes(), note=f"skill={skill['name']}"))
    cp["skill_files"] = [p.relative_to(out_dir).as_posix() for p in files]
    ctx.checkpoint({state_key: cp})
    video = next((a for a in artifacts if str(a.get("name", "")).endswith(".mp4")), None)
    return {"result_text": f"Skill '{skill['name']}' produced {len(artifacts)} file(s).", "artifacts": artifacts, "video": video}


@register_job(
    "video_render",
    description="Render an .mp4 from a skill (skills/<name>/) and a prompt. Each scene is a chunk and is checkpointed, so another account can resume after a session ends.",
    params_help={
        "skill": "skill folder under skills/ (default: story_cards)",
        "prompt": "text for the video, one sentence per scene",
        "title": "video title (default: first prompt sentence)",
        "duration_seconds": "target total length in seconds",
        "filename": "output file name (default: <title>.mp4)",
        "prompt_from_parent": "true: use the parent job result_text when prompt is empty",
    },
)
def run_video_render(ctx: JobContext) -> Dict[str, Any]:
    return render_video(ctx, ctx.params)
