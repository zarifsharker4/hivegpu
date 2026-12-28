# HiveGPU

**A team GPU pool on free Google Colab T4 and Kaggle T4 accounts.** One private GitHub repo is the shared workspace: job queue, context files, skills, checkpoints and outputs. Teammates connect their own accounts with a one-click worker notebook, and the next free account picks up the next job.

[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b.svg)](LICENSE)
[![CI](https://github.com/zarifsharker4/hivegpu/actions/workflows/ci.yml/badge.svg)](https://github.com/zarifsharker4/hivegpu/actions/workflows/ci.yml)
[![Android APK](https://github.com/zarifsharker4/hivegpu/actions/workflows/android.yml/badge.svg)](https://github.com/zarifsharker4/hivegpu/actions/workflows/android.yml)
[![Download APK](https://img.shields.io/badge/APK-download-22c55e.svg)](https://github.com/zarifsharker4/hivegpu/releases/download/android-latest/hivegpu-android.apk)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-38bdf8.svg)](#contributing)
[![GitHub stars](https://img.shields.io/github/stars/zarifsharker4/hivegpu?style=social)](https://github.com/zarifsharker4/hivegpu/stargazers)

- **Live dashboard (demo mode, no login, read-only sample data):** https://hivegpu-2epk3x.freebuff.site
- **Android APK (built by GitHub Actions):** https://github.com/zarifsharker4/hivegpu/releases/tag/android-latest
- **Colab notebook:** https://colab.research.google.com/github/zarifsharker4/hivegpu/blob/main/worker/colab_worker.ipynb
- **Kaggle notebook:** https://www.kaggle.com/kernels/welcome?src=https://raw.githubusercontent.com/zarifsharker4/hivegpu/main/worker/kaggle_worker.ipynb

> **Read this first:** pooling many free Colab or Kaggle accounts to get around free-tier limits can break their terms of service. HiveGPU never handles Google or Kaggle passwords. You run the worker in your own signed-in session. Read [docs/TOS_AND_LIMITS.md](docs/TOS_AND_LIMITS.md) before you connect accounts.

## What is HiveGPU

- **One shared pool.** Every Colab and Kaggle account your team connects adds its GPU hours. There is no limit on the number of accounts. One job runs at a time per account; whichever account is idle claims the next job from the shared queue.
- **The repo is the workspace.** A private GitHub repo holds everything a GPU produces (rendered `.mp4`, model weights, checkpoints, logs, configs) and everything you give it (context files, skills).
- **Nothing is lost when a session ends.** Workers push checkpoints and outputs every few minutes and after every chunk. A long render or training run resumes on any other account from the last checkpoint.
- **Pluggable job kinds, chainable.** Inference model hosting, codegen, video render from a skill + prompt, and render_fix (diagnose, fix and re-render). Chain them: an LLM plans or generates, a worker renders, another fixes a bad render.
- **Works from AI coding agents (MCP).** Any MCP client (Antigravity, opencode, Claude Code, ...) can check the pool, submit jobs and fetch the MP4 with the tools in `hivegpu mcp`. The agent never signs in to Google or Kaggle.
- **Dark, simple dashboard** (web + Android) with no ads, no analytics and no HiveGPU sign-in. No HiveGPU server either: the page uses your own GitHub token from your browser.
- **Big files handled for you.** Files over 16 MB go to GitHub Releases or Hugging Face automatically, and the dashboard lists where every file lives.

## How it works

```
  Colab T4 worker ─┐   claim / run / checkpoint
  Colab T4 worker ─┼───────────────┐
  Kaggle T4 worker ─┤               ▼
  team laptop ─────┘   ┌───────────────────────────────┐
                       │  private GitHub repo          │
  Dashboard (static) ─▶│  queue/   jobs/   outputs/    │──▶ Releases: big files
  Android app ────────▶│  files/   skills/ state/      │
  CLI (hivegpu ...) ──▶│                               │
  AI agent (MCP) ─────▶│                               │
                       └───────────────────────────────┘
```

1. You create a job in the dashboard (or CLI). It lands in `queue/pending/<job-id>.json`.
2. A worker claims it by creating `queue/running/<job-id>.json`. GitHub allows only one create, so only one account wins the job.
3. The worker runs the job kind, pushing `jobs/<id>/status.json`, `log.txt`, `checkpoint.json` and partial outputs every 45 s and after every chunk.
4. When the job is done it moves to `queue/done/`, writes `outputs/<id>/manifest.json`, and queues the `on_success` children. On failure it moves to `queue/failed/` and queues the `on_failure` children.
5. When a session ends (Colab warning, session budget, Ctrl+C) the worker saves, returns the job to `queue/pending/`, and another account resumes from the last checkpoint. If a worker dies silently, its job is taken over after 15 minutes.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

**1. Make the workspace repo.** Create a private repo on GitHub, for example `your-name/hivegpu-workspace`. The dashboard and the worker create the folders on first use.

**2. Make one fine-grained token.** Go to https://github.com/settings/personal-access-tokens/new, set **Repository access = only `your-name/hivegpu-workspace`** and **Permissions = Contents: Read and write**. Copy the token.

**3. Open the dashboard** at https://hivegpu-2epk3x.freebuff.site (or run your own copy: `cd web && npm install && npm run dev`). Enter owner, repo and token, then **Connect workspace**. The token stays in your browser and goes only to `api.github.com`.

**4. Start a worker for each account:**

| Account | Open | Settings | Where the one secret goes |
| --- | --- | --- | --- |
| Google Colab T4 | [colab_worker.ipynb](https://colab.research.google.com/github/zarifsharker4/hivegpu/blob/main/worker/colab_worker.ipynb) | Runtime = T4 GPU | Colab **Secrets** (key icon in the left sidebar), secret name `HIVE_REPO_TOKEN` |
| Kaggle T4 x2 | [kaggle_worker.ipynb](https://www.kaggle.com/kernels/welcome?src=https://raw.githubusercontent.com/zarifsharker4/hivegpu/main/worker/kaggle_worker.ipynb) | Settings = Accelerator GPU T4 x2, Internet on | Kaggle **Add-ons > Secrets**, secret name `HIVE_REPO_TOKEN`, attach it to the notebook |

In the notebook's config cell set `HIVE_REPO = "your-name/hivegpu-workspace"` and a unique `HIVE_ACCOUNT = "colab-yourname"` (one per Google/Kaggle account). Then **Run all**. The notebook installs `hivegpu` from this repo, starts the worker and keeps it running while the tab is open.

**The only secret is `HIVE_REPO_TOKEN`**, and its value is the fine-grained GitHub token from step 2. Never type a Google or Kaggle password into HiveGPU or into a notebook.

**5. Create a job** in the **Jobs** tab, watch progress in **Overview** and **Jobs**, and download results in **Outputs**.

Step-by-step help: [docs/WORKER_SETUP.md](docs/WORKER_SETUP.md).

## Job kinds

Every kind is defined in one place: a function in `hivegpu/jobs/<name>.py` registered with `@register_job`. The folder is scanned automatically, so a new file is a new kind (run `hivegpu kinds` to list them with parameter help).

| Kind | Needs GPU | What it does | Main params |
| --- | --- | --- | --- |
| `inference` | yes | Loads a Hugging Face model on the T4 and serves an HTTP inference API while the session is alive. Publishes the URL in `state/endpoints/`. | `model`, `port`, `duration_minutes`, `tunnel` |
| `codegen` | no | Generates code from a prompt, or fixes code and errors. Uses a hosted LLM API or a local coder model on the worker GPU. | `mode` (`generate`/`fix`), `prompt`, `language`, `context`, `input_code`, `error`, `output_file`, `provider`, `model` |
| `video_render` | yes | Renders an `.mp4` from a skill + prompt. One scene = one chunk = one checkpoint. | `skill`, `prompt`, `title`, `filename`, `duration_seconds`, `prompt_from_parent` |
| `render_fix` | yes | Diagnoses a failed or broken render, applies a fix (silent audio track, corrected length, safer settings) and renders again. | `failed_job`, `problem`, `skill`, `prompt`, `duration_seconds` |

### Chains

A job can carry `on_success` and `on_failure` templates. The worker queues them in the same shared pool when the parent finishes, so the next step runs on whichever account is free next.

- `{{job_id}}` / `{{parent_job}}`: the finished job id.
- `{{result_text}}`: the result text of the parent job (for `on_failure` chains it is the error text).
- `render_fix` children get `failed_job` filled in automatically.
- `video_render` with `prompt_from_parent: true` renders from the parent's result text.
- Limits: chain depth 5, 25 attempts per job.

Ready-made specs are in [examples/jobs](examples/jobs): codegen -> video_render -> render_fix, a LUXEN short with a render_fix check, a failed-render fix, and a model host. More: [docs/JOBS.md](docs/JOBS.md).

## Skills

A skill is `skills/<name>/SKILL.md`: front matter (`renderer`, `fps`, `width`, `height`, `per_scene_seconds`, `max_scenes`, `palette`, `entrypoint`) plus a body with steps. The built-in `story_cards` renderer needs no extra code; add `entrypoint: entrypoint.py` for a full custom renderer (voice-over, captions, music) that resumes from `HIVE_CHECKPOINT`. See [docs/SKILLS.md](docs/SKILLS.md) and [examples/skills](examples/skills).

## Large files

- Up to 16 MB (`HIVE_SMALL_FILE_MB`): committed to the git repo.
- Bigger: GitHub Releases asset on tag `artifacts`, or Hugging Face when `HIVE_HF_REPO` + `HIVE_HF_TOKEN` are set on the worker.
- The dashboard shows the real location of every file (`In repo`, `GitHub Release`, `Hugging Face`) and never hides a big file. Details: [docs/LARGE_FILES.md](docs/LARGE_FILES.md).

## Dashboard and Android app

- **Web:** static React + Vite app in [web](web). Connect workspace, accounts with live status, upload/download files and skills, create jobs and chains, watch progress and logs live, see which account runs what, download outputs. Read-only demo mode when no repo is connected.
- **Android:** source in [android](android). The APK is built by `.github/workflows/android.yml` and published on every change: [download hivegpu-android.apk](https://github.com/zarifsharker4/hivegpu/releases/download/android-latest/hivegpu-android.apk). Install it (allow install from this source when Android asks). It opens the same dashboard, saves downloads to your Downloads folder, and its menu opens the Colab and Kaggle notebooks to add a new worker account.

## CLI

```bash
pip install "git+https://github.com/zarifsharker4/hivegpu.git"
export HIVE_REPO=your-name/hivegpu-workspace HIVE_REPO_TOKEN=...
hivegpu init                      # create folders and a sample skill (a fresh repo only)
hivegpu kinds                     # list job kinds and their params
hivegpu enqueue --file examples/jobs/video_render_luxen.json
hivegpu submit video_render --skill story_cards --input "One dark sea. A whale of stars rises." --wait --out ./out
hivegpu status
hivegpu upload my-brief.md
hivegpu download --job <job-id> --name sky-whale.mp4
hivegpu worker --account laptop-1 --provider local   # or colab / kaggle
hivegpu requeue --job <job-id>
hivegpu mcp                       # MCP server over stdio for AI coding agents
```

## Use it from an AI coding agent (MCP)

HiveGPU has an MCP server. An AI coding agent (Google Antigravity, opencode, Claude Code, Codex or any MCP client) can check the pool, queue a job, wait for it and fetch the output. The user only says "render this video with the pool's GPU" or "run this model job". The agent never signs in to Google or Kaggle: the Colab and Kaggle worker notebooks stay the only place where an account connects.

**Install (once):**

```bash
pip install "hivegpu[mcp] @ git+https://github.com/zarifsharker4/hivegpu.git"
```

The server reads the same two environment variables as the worker. `HIVE_REPO_TOKEN` is the fine-grained GitHub token for the private workspace repo (Contents: read and write). It stays in the server environment and never goes to the agent.

| Variable | Value |
| --- | --- |
| `HIVE_REPO` | `your-name/hivegpu-workspace` |
| `HIVE_REPO_TOKEN` | `github_pat_your_token` |

Run it by hand with `hivegpu mcp` (or `python -m hivegpu.mcp_server`). Tools: `pool_status`, `list_job_kinds`, `submit_job`, `job_status`, `wait_for_job`, `fetch_output`, `upload_file`, `list_skills`.

### Google Antigravity

File: `~/.gemini/config/mcp_config.json` (all projects) or `<workspace>/.agents/mcp_config.json` (one project). Restart Antigravity after editing.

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

### opencode

File: `opencode.json` in the project (or `~/.config/opencode/opencode.json` for all projects). OpenCode 2 keeps servers under `mcp.servers`; OpenCode 1 puts the server directly under `mcp` (remove the `"servers"` level). With `{env:HIVE_REPO_TOKEN}` the token stays in your shell, not in the file.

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

Add `--scope user` before the server name to use the server in all projects. A project `.mcp.json` uses the same `mcpServers` block as Antigravity.

Worked example (user prompt, agent tool calls, worker run, MP4 download) and all tool inputs: [docs/MCP.md](docs/MCP.md).

### Shell-only agents

An agent with only a shell can use `hivegpu submit ... --wait`; it prints the result and the output paths, and `--out` downloads the files:

```bash
hivegpu submit video_render --skill story_cards \
  --input "One dark sea. A whale made of stars rises." --wait --out ./out
hivegpu submit codegen --input "Write 5 short story lines." --wait
```

## Limits and terms of service (plain words)

- **Colab and Kaggle do not expose the exact remaining session time.** Any tool that says it knows it exactly is guessing. HiveGPU is safe because it checkpoints every 45 s and after every chunk, uses a 660-minute safety budget, stops cleanly before it, and on Colab listens for the disconnect warning (`--colab-hook`). At most a couple of minutes of work can be lost.
- **Pooling free accounts can break the rules.** Free tiers are for interactive use by one person. Using many accounts, or keeping sessions busy non-stop, to get around free-tier limits can get accounts limited or banned. Connect only accounts you own, use it at a small scale, and read [docs/TOS_AND_LIMITS.md](docs/TOS_AND_LIMITS.md).
- **No credential collection.** HiveGPU never asks for, stores or scrapes Google or Kaggle passwords or cookies. A worker runs in your own signed-in notebook session and only gets the GitHub token you created.
- **No warranty.** MIT license. You use it at your own risk and you are responsible for how you use your accounts.

Other limits: 16 MB repo threshold, 2 GB per GitHub release asset, 25 attempts per job, chain depth 5, heartbeats count as online for 90 s. One job per account at a time.

## Docs

- [docs/WORKER_SETUP.md](docs/WORKER_SETUP.md) - connect your first Colab and Kaggle account, troubleshooting
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) - queue protocol, storage, dashboard, Android
- [docs/JOBS.md](docs/JOBS.md) - every job kind and its params, chains, adding a kind
- [docs/SKILLS.md](docs/SKILLS.md) - SKILL.md format, renderer, custom entrypoint
- [docs/LARGE_FILES.md](docs/LARGE_FILES.md) - Releases, Hugging Face, Git LFS note
- [docs/TOS_AND_LIMITS.md](docs/TOS_AND_LIMITS.md) - fair use, terms, limits, secrets
- [docs/MCP.md](docs/MCP.md) - MCP server for AI coding agents, client configs, worked example
- [docs/PROMOTION.md](docs/PROMOTION.md) - launch post drafts (X, Reddit, Hacker News, Product Hunt)
- [worker/README.md](worker/README.md) - what the worker does, environment variables

## Contributing

PRs are welcome. Good first contributions: a new job kind (one file in `hivegpu/jobs/`), a skill (one `SKILL.md`), a renderer for a skill (`entrypoint.py`), or docs fixes. Run `pip install -e ".[dev]" && pytest -q` before you open a PR. CI runs the same tests.

## Star this repo

If HiveGPU saves one of your sessions, please **star the repo**. Stars help other people find it: https://github.com/zarifsharker4/hivegpu/stargazers

## License

[MIT](LICENSE) (c) 2026 zarifsharker4
