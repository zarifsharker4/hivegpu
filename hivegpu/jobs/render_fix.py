"""Fix a rendering problem and re-render. Diagnoses the failed job, applies a fix and renders again."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .base import JobContext, JobError, register_job
from .video_render import ffmpeg_bin, render_video

AUDIO_WORDS = ("audio", "sound", "voice", "music", "mute", "silent")


def probe_video(path: Path) -> Dict[str, Any]:
    """Read duration, size and stream info with ffmpeg -i (no ffprobe needed)."""
    info: Dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0,
                            "duration": 0.0, "has_video": False, "has_audio": False, "raw": ""}
    if not path.exists() or info["bytes"] == 0:
        return info
    try:
        ffmpeg = ffmpeg_bin()
    except JobError:
        return info
    res = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, timeout=120)
    text = res.stdout or ""
    info["raw"] = text[-1500:]
    info["has_video"] = "Video:" in text
    info["has_audio"] = "Audio:" in text
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if match:
        info["duration"] = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
    return info


def _run_ffmpeg(args: List[str], cwd: Path, timeout: int = 900) -> Tuple[int, str]:
    res = subprocess.run([ffmpeg_bin(), "-y", *args], cwd=str(cwd), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return res.returncode, (res.stdout or "")[-1200:]


def add_silent_audio(src: Path, dest: Path, cwd: Path) -> bool:
    """Give a silent video a silent stereo audio track. Returns True when it worked."""
    for codec in ("aac", "libmp3lame"):
        code, _out = _run_ffmpeg(["-i", str(src), "-f", "lavfi", "-i",
                                  "anullsrc=channel_layout=stereo:sample_rate=44100", "-shortest", "-c:v", "copy",
                                  "-c:a", codec, "-b:a", "128k", "-movflags", "+faststart", str(dest)], cwd)
        if code == 0 and dest.exists() and dest.stat().st_size > 0:
            return True
    return False


def find_source_video(ctx: JobContext, failed_id: str) -> Optional[Path]:
    manifest = ctx.ws.load_manifest(failed_id)
    candidates = [a for a in manifest.get("artifacts", []) if str(a.get("name", "")).lower().endswith(".mp4")]
    if not candidates:
        return None
    entry = candidates[-1]
    try:
        data = ctx.ws.artifacts.get(entry)
    except Exception as exc:
        ctx.log(f"could not download source video: {exc}")
        return None
    local = ctx.workdir / "source" / re.sub(r"[^A-Za-z0-9._-]+", "-", str(entry.get("name") or "source.mp4"))
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(data)
    return local


def _save_report(ctx: JobContext, lines: List[str]) -> None:
    ctx.save_output("fix_report.md", ("\n".join(lines) + "\n").encode("utf-8"), note="render_fix report")


@register_job(
    "render_fix",
    description="Diagnose a failed or broken render, apply a fix (silent audio track, corrected length, safer settings) and render again.",
    params_help={
        "failed_job": "id of the failed render job (default: parent job)",
        "problem": "description of the problem, or auto",
        "skill": "override the skill",
        "prompt": "override the prompt for the new render",
        "duration_seconds": "override the target length",
    },
)
def run_render_fix(ctx: JobContext) -> Dict[str, Any]:
    p = ctx.params
    failed_id = str(p.get("failed_job") or p.get("parent_job") or ctx.job.get("parent") or "")
    problem = str(p.get("problem") or "auto").lower()
    failed = ctx.ws.get_job_record(failed_id) if failed_id else None
    failed_params: Dict[str, Any] = dict((failed or {}).get("params") or {})
    error = str((failed or {}).get("error") or "")
    diag: Dict[str, Any] = {"failed_job": failed_id or None, "problem": problem, "error": error[:600],
                            "checks": [], "actions": []}
    report: List[str] = ["# Render fix report", ""]
    if failed_id:
        report.append(f"- Failed job: `{failed_id}` ({'found' if failed else 'not found in queue'})")
    report.append(f"- Problem given: {problem}")
    if error:
        report.append(f"- Error from the failed job: `{error[:400]}`")
    report.append("")
    ctx.tick(progress=8, stage="diagnosing")

    source = find_source_video(ctx, failed_id) if failed_id else None
    probe: Dict[str, Any] = {}
    if source:
        probe = probe_video(source)
        diag["checks"].append({"source": source.name,
                               **{k: probe[k] for k in ("bytes", "duration", "has_video", "has_audio")}})
        report.append(f"- Source video: {source.name}, {probe['bytes']} bytes, {probe['duration']:.1f}s, "
                      f"video={probe['has_video']}, audio={probe['has_audio']}")
    else:
        report.append("- No source video found in the failed job outputs")

    want_audio = any(word in problem for word in AUDIO_WORDS)
    audio_missing = bool(source) and not probe.get("has_audio")
    broken = bool(source) and (probe.get("bytes", 0) < 4000 or probe.get("duration", 0) <= 0 or not probe.get("has_video"))
    rerender_words = ("short", "length", "black", "blank", "corrupt", "re-render", "rerender")
    need_rerender = source is None or broken or any(word in problem for word in rerender_words)
    prompt = str(p.get("prompt") or failed_params.get("prompt") or "")
    skill_name = str(p.get("skill") or failed_params.get("skill") or "story_cards")
    out_dir = ctx.workdir / "fix"
    out_dir.mkdir(parents=True, exist_ok=True)
    orig_name = Path(str(failed_params.get("filename") or (source.name if source else "video.mp4"))).name
    if not orig_name.endswith(".mp4"):
        orig_name += ".mp4"
    base_name = "fixed-" + orig_name
    if base_name.startswith("fixed-fixed-"):
        base_name = base_name[len("fixed-"):]
    final_local = out_dir / base_name

    if source is not None and not need_rerender:
        ctx.tick(progress=35, stage="applying fix to the existing video")
        if want_audio and not probe.get("has_audio"):
            if add_silent_audio(source, final_local, out_dir):
                diag["actions"].append("added a silent stereo audio track")
            else:
                diag["actions"].append("could not add audio; kept the source video")
                shutil.copyfile(source, final_local)
        elif want_audio:
            diag["actions"].append("source already has an audio track; kept it")
            shutil.copyfile(source, final_local)
        else:
            diag["actions"].append("re-encoded with safe ffmpeg settings")
            code, _out = _run_ffmpeg(["-i", str(source), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt",
                                      "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(final_local)], out_dir)
            if code != 0:
                shutil.copyfile(source, final_local)

    if need_rerender or not final_local.exists():
        ctx.tick(progress=20, stage="preparing re-render")
        render_params: Dict[str, Any] = dict(failed_params)
        for key in ("prompt", "title", "duration_seconds", "filename", "fps", "width", "height", "max_scenes"):
            if p.get(key) is not None:
                render_params[key] = p[key]
        render_params["skill"] = skill_name
        if prompt:
            render_params["prompt"] = prompt
        if any(word in problem for word in ("short", "length")):
            base_duration = float(render_params.get("duration_seconds") or 24)
            render_params["duration_seconds"] = round(base_duration * 1.25, 2)
            diag["actions"].append(f"increased duration target to {render_params['duration_seconds']}s")
        if error or broken or any(word in problem for word in ("black", "blank", "corrupt")):
            render_params["width"] = int(p.get("width") or 854)
            render_params["height"] = int(p.get("height") or 480)
            render_params["fps"] = int(p.get("fps") or 18)
            diag["actions"].append("re-rendered with safer settings (854x480, 18 fps)")
        if not render_params.get("prompt"):
            render_params["parent_job"] = failed_id
        render_params["filename"] = "rerender.mp4"
        try:
            res = render_video(ctx, render_params, state_key="rerender")
        except JobError as exc:
            diag["actions"].append("re-render was not possible: " + str(exc))
            report.append(f"- Re-render was not possible: `{exc}`")
            report.append("")
            report.append("## Actions")
            report += [f"- {a}" for a in diag["actions"]]
            _save_report(ctx, report)
            raise
        rendered = Path(res["local_path"])
        rend_probe = probe_video(rendered)
        diag["checks"].append({"rerender": {k: rend_probe[k] for k in ("bytes", "duration", "has_video", "has_audio")}})
        report.append(f"- Re-rendered video: {rendered.name}, {rend_probe['bytes']} bytes, {rend_probe['duration']:.1f}s")
        if (want_audio or audio_missing) and not rend_probe.get("has_audio"):
            if add_silent_audio(rendered, final_local, out_dir):
                diag["actions"].append("added a silent stereo audio track to the new render")
            else:
                shutil.copyfile(rendered, final_local)
        else:
            shutil.copyfile(rendered, final_local)

    ctx.tick(progress=92, stage="verifying the fixed video")
    final_probe = probe_video(final_local)
    valid = final_probe.get("bytes", 0) > 0 and bool(final_probe.get("has_video")) and final_probe.get("duration", 0) > 0
    report.append(f"- Final video: {final_local.name}, {final_probe['bytes']} bytes, {final_probe['duration']:.1f}s, "
                  f"video={final_probe['has_video']}, audio={final_probe['has_audio']}")
    report.append("")
    report.append("## Actions")
    report += [f"- {a}" for a in diag["actions"]] or ["- none"]
    _save_report(ctx, report)
    if not valid:
        raise JobError("render_fix produced no valid video. See outputs/.../fix_report.md")
    entry = ctx.save_output(base_name, final_local.read_bytes(), note="render_fix")
    return {"result_text": f"Fixed {base_name}: " + "; ".join(diag["actions"])[:500], "artifacts": [entry],
            "video": entry, "diagnosis": diag, "failed_job": failed_id or None}
