# MCP server (for AI coding agents)

HiveGPU has an MCP server. An AI coding agent (Google Antigravity, opencode, Claude Code, Codex or any MCP client) can check the pool, queue a job, wait for it and fetch the output. The user only says "render this video with the pool's GPU" or "run this model job".

The agent never signs in to Google or Kaggle. The Colab and Kaggle worker notebooks stay the only place where a GPU account connects: they read the `HIVE_REPO_TOKEN` secret and work from the same workspace repo queue. The MCP server is one more client of that repo, next to the worker, the CLI and the dashboard.

## Install and run

```bash
pip install "hivegpu[mcp] @ git+https://github.com/zarifsharker4/hivegpu.git"
export HIVE_REPO=your-name/hivegpu-workspace
export HIVE_REPO_TOKEN=github_pat_your_token
hivegpu mcp                         # or: python -m hivegpu.mcp_server
```

- The server uses the official `mcp` Python SDK over **stdio**. It works with SDK 1.x (`FastMCP`) and 2.x (`MCPServer`).
- `HIVE_REPO` is the private workspace repo (`owner/name`).
- `HIVE_REPO_TOKEN` is the same fine-grained token as the worker: Repository access = only the workspace repo, Permissions = Contents: Read and write. The token stays in the server's environment. The agent never sees it in a prompt and cannot use it for Google or Kaggle.
- Without `HIVE_REPO` or `HIVE_REPO_TOKEN`, the server still starts and lists its tools, but every tool call returns a clear configuration error.

## Tools

| Tool | Inputs | What it returns |
| --- | --- | --- |
| `pool_status` | none | Connected accounts (idle, busy with job id/progress/stage, or offline), online counts, queue counts, pending and running jobs. |
| `list_job_kinds` | none | Every job kind (`inference`, `codegen`, `video_render`, `render_fix`) with description, GPU need and a JSON schema of its input fields. |
| `submit_job` | `kind`, `prompt` (optional), `params` (optional object), `skill` (optional), `title` (optional), `on_success` / `on_failure` (optional lists of templates) | Job id and queue path. `prompt` goes to `params.prompt`, `skill` goes to `params.skill`. Chains use the same `{{job_id}}`, `{{parent_job}}`, `{{result_text}}` placeholders as the CLI and dashboard. |
| `job_status` | `job_id` | State (`pending`, `running`, `done`, `failed`), progress, stage, account, last 20 log lines, checkpoint keys, output manifest, `result_text` or `error`, and the inference endpoint URL when there is one. |
| `wait_for_job` | `job_id`, `timeout_seconds` (default 60, max 3600), `poll_seconds` (default 5) | The same summary when the job is done or failed. When time runs out: `timed_out: true` and the current state; call again to keep waiting. |
| `fetch_output` | `job_id`, `name` (optional), `save_to` (optional local folder) | Output files with `backend` (`repo`, `release` or `huggingface`), `url` (Release/Hugging Face download link, or GitHub contents API URL for repo files), `repo_path` and a `hivegpu download` hint. With `save_to`, the files are downloaded to that folder through the server. |
| `upload_file` | `name`, `content` (text) or `path` (local file), `skill` (optional), `note` (optional) | Uploads a context file to `files/` (over 16 MB goes to Releases automatically), or a skill file to `skills/<skill>/<name>` when `skill` is set. |
| `list_skills` | none | Skills in the workspace: name, description, files, front matter. |

All tools reuse the core code in `hivegpu/workspace.py`, `hivegpu/storage.py` and `hivegpu/jobs/`. There is no second queue and no second storage path. Big files still go to GitHub Releases (tag `artifacts`) or Hugging Face, exactly as for a job created in the dashboard.

## Client configs

### Google Antigravity

File: `~/.gemini/config/mcp_config.json` for all projects, or `<workspace>/.agents/mcp_config.json` for one project. Restart the agent after editing.

```json
{
  "mcpServers": {
    "hivegpu": {
      "command": "hivegpu",
      "args": ["mcp"],
      "env": {
        "HIVE_REPO": "your-name/hivegpu-workspace",
        "HIVE_REPO_TOKEN": "github_pat_your_token"
      }
    }
  }
}
```

If `hivegpu` is not on the PATH that Antigravity uses, give the full path to the script, for example `"command": "/home/you/.venvs/hivegpu/bin/hivegpu"`, or `"command": "python3", "args": ["-m", "hivegpu.mcp_server"]`.

### opencode

File: `opencode.json` (or `opencode.jsonc`) in the project, or `~/.config/opencode/opencode.json` for all projects. OpenCode 2 keeps servers under `mcp.servers`; OpenCode 1 puts the server directly under `mcp` (remove the `"servers"` level). `{env:HIVE_REPO_TOKEN}` reads the token from your shell so the file holds no secret.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "hivegpu": {
        "type": "local",
        "command": ["hivegpu", "mcp"],
        "environment": {
          "HIVE_REPO": "your-name/hivegpu-workspace",
          "HIVE_REPO_TOKEN": "{env:HIVE_REPO_TOKEN}"
        }
      }
    }
  }
}
```

### Claude Code

```bash
claude mcp add hivegpu -e HIVE_REPO=your-name/hivegpu-workspace -e HIVE_REPO_TOKEN=github_pat_your_token -- hivegpu mcp
```

Add `--scope user` before the server name to use it in all projects. Check it with `claude mcp list` or `/mcp` inside a session. `.mcp.json` in the project root uses the same `mcpServers` block as Antigravity.

### Codex and other MCP clients

Any client that starts a local stdio server works. Use command `hivegpu`, args `["mcp"]`, and env `HIVE_REPO` + `HIVE_REPO_TOKEN` (or command `python3`, args `["-m", "hivegpu.mcp_server"]`).

## Worked example

**User to the agent:**

> Render a 24-second video with the pool's GPU: a whale made of stars rises over a dark sea, then rain falls on a floating island. Use the story cards skill and save the MP4 in this folder.

**1. The agent checks the pool.**

`pool_status`

```json
{
  "workspace": "your-name/hivegpu-workspace",
  "accounts": [
    {"account": "colab-amina", "provider": "colab", "status": "idle", "gpu": "Tesla T4"},
    {"account": "kaggle-amina", "provider": "kaggle", "status": "offline"}
  ],
  "online": 1, "idle": 1, "busy": 0,
  "queue": {"pending": 0, "running": 0, "done": 12, "failed": 1}
}
```

**2. The agent reads the job kinds, then submits the job.**

`list_job_kinds` shows `video_render` with `skill`, `prompt`, `title`, `duration_seconds`, `filename`.

`submit_job`

```json
{
  "kind": "video_render",
  "skill": "story_cards",
  "title": "The star whale",
  "params": {"prompt": "A whale made of stars rises over a dark sea. Rain falls on a floating island.", "duration_seconds": 24, "filename": "star-whale.mp4"}
}
```

Result: `{"job_id": "job-20261228-114512-a1b2c3", "state": "pending", ...}`. The job is a file in `queue/pending/`.

**3. A worker runs the job.**

The Colab notebook (`colab_worker.ipynb`) is running in the user's own signed-in Colab tab with the `hivegpu` worker. It claims the job atomically, renders scene by scene, and pushes `status.json`, `log.txt`, `checkpoint.json` and a checkpoint after every scene. If the Colab session ends after scene 2, the job goes back to `queue/pending/` and the next account resumes at scene 3.

**4. The agent waits.**

`wait_for_job` with `{"job_id": "job-20261228-114512-a1b2c3", "timeout_seconds": 60}` returns `timed_out: true`, `state: "running"`, `progress: 40`, `stage: "scene 2"`. The agent calls it again (or calls `job_status`). A later call returns:

```json
{
  "state": "done",
  "progress": 100,
  "account": "colab-amina",
  "result_text": "Rendered star-whale.mp4 (2 scenes, 24s) with skill 'story_cards'.",
  "timed_out": false,
  "outputs": [{"name": "star-whale.mp4", "backend": "release", "size": 5242880, "url": "https://github.com/.../artifacts/..."}]
}
```

**5. The agent fetches the MP4.**

`fetch_output` with `{"job_id": "job-20261228-114512-a1b2c3", "save_to": "."}` downloads `star-whale.mp4` into the current folder and returns `saved: [{"name": "star-whale.mp4", "path": "./star-whale.mp4", "bytes": 5242880}]`. The agent then tells the user the file path.

**6. Optional chain.** Instead of waiting for one job, the agent can ask for a plan and a video in one call: `submit_job` with `kind: "codegen"` and `on_success: [{"kind": "video_render", "params": {"skill": "story_cards", "prompt_from_parent": true}}]`. When the codegen job finishes, the worker queues the render for whichever account is free next.

## Shell-only agents (no MCP)

A coding agent that only has a shell can use the same tools through the CLI:

```bash
pip install "git+https://github.com/zarifsharker4/hivegpu.git"
export HIVE_REPO=your-name/hivegpu-workspace HIVE_REPO_TOKEN=github_pat_your_token
hivegpu submit video_render --skill story_cards \
  --input "A whale made of stars rises. Rain falls on a floating island." \
  --wait --timeout 1800 --out ./out
```

- `--input` becomes `params.prompt`; `--skill` becomes `params.skill`; `--params '{"duration_seconds": 24}'` adds more fields.
- `--title`, `--on-success '<JSON list>'` and `--on-failure '<JSON list>'` work like the MCP tool inputs.
- Without `--wait` it prints the job id and exits. With `--wait` it prints progress, the result text and every output (name, storage backend, link). `--out` downloads the outputs into a local folder.
- Exit code is 1 when the job failed or the timeout ended before it finished.

## Notes and limits

- **No Google or Kaggle automation.** The server never asks for, stores or scrapes Google or Kaggle passwords, cookies or tokens. Only the GitHub workspace token is used.
- **A job needs a connected worker.** `wait_for_job` returns `timed_out: true` while no worker is running. Tell the user to open `worker/colab_worker.ipynb` or `worker/kaggle_worker.ipynb` and run it (see [docs/WORKER_SETUP.md](WORKER_SETUP.md)).
- **Keep tool waits short.** Many clients time out a tool call after 30-180 seconds. Use `timeout_seconds` of 60 or less in a loop with `job_status` for long jobs.
- **Big files are unchanged.** Over 16 MB (`HIVE_SMALL_FILE_MB`) outputs go to GitHub Releases (tag `artifacts`) or Hugging Face (when `HIVE_HF_REPO` + `HIVE_HF_TOKEN` are set). `fetch_output` lists the real backend and link.
- **Privacy.** The workspace repo is private. Download links for Release assets need the token, and `fetch_output` with `save_to` downloads through the server with the token you already gave it.
