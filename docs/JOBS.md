# Jobs

A job is a small JSON file in the workspace queue. You create it from the dashboard, from the CLI (`hivegpu enqueue`), or with a spec file.

```json
{
  "kind": "video_render",
  "title": "LUXEN short: The sky whale",
  "params": { "skill": "luxen_yt_studio", "prompt": "In this world, every island floats in the sky. ..." },
  "on_success": [
    { "kind": "render_fix", "params": { "problem": "auto" } }
  ],
  "on_failure": []
}
```

A worker claims the job, runs it, pushes status/log/checkpoint every 45 s and after every chunk, and moves it to `queue/done/` or `queue/failed/`. You can list every kind and its params with `hivegpu kinds`.

## Built-in kinds

### `inference` (GPU)

Host a Hugging Face model on the T4 as an HTTP inference API while the worker session is alive. The worker publishes the endpoint URL to `state/endpoints/` (with an optional public trycloudflare.com tunnel), so other jobs or your apps can call it.

| Param | Meaning |
| --- | --- |
| `model` | Hugging Face model id. Default `Qwen/Qwen2.5-1.5B-Instruct`. |
| `port` | Local port. Default `8000`. |
| `duration_minutes` | How long to serve. Default `45`; `0` = until the session ends. |
| `tunnel` | `true` (default): open a public trycloudflare.com URL. `false`: local only. |

Example: [examples/jobs/host_model.json](../examples/jobs/host_model.json).

### `codegen` (no GPU needed)

Generate code from a prompt, or fix code and error messages. Uses a hosted LLM API or a local coder model on the worker GPU (`provider: auto` picks what is available).

| Param | Meaning |
| --- | --- |
| `mode` | `generate` (default) or `fix`. |
| `prompt` | What to write, or what the fix should do. |
| `language` | `python`, `javascript`, `bash`, ... |
| `context` | Comma list of files in `files/` to include in the prompt. |
| `input_code` | Code to fix (`fix` mode). |
| `input_file` | Or a file under `files/` to fix (`fix` mode). |
| `error` | Error message or problem description (`fix` mode). |
| `model` | Model name for the chosen provider. |
| `provider` | `auto`, `openai`, `anthropic`, `gemini` or `local`. |
| `output_file` | Name for the answer under `outputs/<job>/code/`. |

### `video_render` (GPU)

Render an `.mp4` from a skill (`skills/<name>/`) and a prompt. Each scene is a chunk: it is rendered, encoded and checkpointed on its own, so another account can resume at the next scene after a session ends. The result is the joined video plus a manifest.

| Param | Meaning |
| --- | --- |
| `skill` | Skill folder under `skills/`. Default `story_cards`. |
| `prompt` | Text for the video, one sentence per scene. |
| `title` | Video title. Default: first prompt sentence. |
| `duration_seconds` | Target total length in seconds. |
| `filename` | Output file name. Default `<title>.mp4`. |
| `prompt_from_parent` | `true`: use the parent job's result text when `prompt` is empty. |

Example: [examples/jobs/video_render_luxen.json](../examples/jobs/video_render_luxen.json).

### `render_fix` (GPU)

Diagnose a failed or broken render, apply a fix (silent audio track, corrected length, safer settings) and render again. The fixed video and a fix report are saved as outputs.

| Param | Meaning |
| --- | --- |
| `failed_job` | Id of the failed render job. Default: the parent job (chains fill it in for you). |
| `problem` | Description of the problem, or `auto`. |
| `skill` | Override the skill for the new render. |
| `prompt` | Override the prompt for the new render. |
| `duration_seconds` | Override the target length. |

Example: [examples/jobs/fix_failed_render.json](../examples/jobs/fix_failed_render.json).

## Chains

A job can carry `on_success` and `on_failure`: lists of job templates. When the job finishes, the worker queues them in the same shared pool, so the next step runs on whichever account is free next.

- `{{job_id}}` and `{{parent_job}}` become the parent job id.
- `{{result_text}}` becomes the parent's result text. In an `on_failure` chain it is the error message.
- A `render_fix` child gets `failed_job` filled in automatically if you leave it empty.
- `video_render` with `prompt_from_parent: true` renders from the parent's result text (for example the story that `codegen` wrote).
- Child templates can have their own chains. Depth is limited to 5; a job is tried at most 25 times.

A full example: `codegen` writes 5 story lines -> `on_success` `video_render` renders them with `roblox_story_video` -> `on_success` `render_fix` checks the video; `codegen` `on_failure` starts a diagnostic `codegen` with the error text. See [examples/jobs/codegen_then_render.json](../examples/jobs/codegen_then_render.json).

## Add a new job kind

A kind is one Python function in `hivegpu/jobs/<name>.py`, registered with `@register_job`. The folder is scanned automatically (`load_jobs()`), so there is nothing else to edit: `hivegpu kinds`, the worker, chains and the CLI all see it at once.

```python
# hivegpu/jobs/transcribe.py
from .base import JobContext, JobError, register_job


@register_job(
    "transcribe",
    description="Transcribe an audio file from files/ with whisper on the T4.",
    params_help={"file": "audio file name in files/", "output": "output text file name"},
    needs_gpu=True,
)
def run_transcribe(ctx: JobContext):
    name = str(ctx.params.get("file") or "")
    if not name:
        raise JobError("params.file is required")
    ctx.log(f"transcribing {name}")
    ctx.tick(progress=10, stage="loading model")
    done = ctx.load_checkpoint().get("done_seconds", 0)
    # ... do work in chunks, call ctx.checkpoint({"done_seconds": x}) and ctx.flush() after every chunk
    ctx.save_output(str(ctx.params.get("output") or "transcript.txt"), "hello world")
    ctx.tick(progress=100, stage="done")
    return {"result_text": "hello world"}
```

What a kind gets from `ctx` (`JobContext` in `hivegpu/jobs/base.py`):

| Member | Use |
| --- | --- |
| `ctx.params` | Job params. |
| `ctx.log(text)` | Write to the job log shown in the dashboard. |
| `ctx.tick(progress, stage)` | Set progress (0-100) and stage. Also raises `SessionEnding` when the session must stop. |
| `ctx.flush(force=True)` | Push status, log and checkpoint now. |
| `ctx.checkpoint(updates)` / `ctx.load_checkpoint()` | Save and read resume state for this job. |
| `ctx.save_output(name, data, note="")` | Store an output (small in the repo, big in Releases/Hugging Face) and add it to the manifest. |
| `ctx.skill(name)` / `ctx.context_dir()` | Read a skill from `skills/`; get the folder with context files from `files/`. |
| `ctx.run_command(cmd, cwd=None, env=None)` | Run a shell command, stream its output to the job log. |

When the session ends, `ctx.tick()` raises `SessionEnding`: do not catch it, let it out, and the worker will save and return the job to the queue. For a custom long-running script, pass `ctx.check_stop` where it can check the session state.
