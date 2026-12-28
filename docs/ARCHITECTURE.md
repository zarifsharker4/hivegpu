# Architecture

HiveGPU has four parts. There is no HiveGPU server: the shared private GitHub repo **is** the workspace, the queue and the file store.

```
  Colab T4 worker ─┐
  Colab T4 worker ─┼─ claim / run / checkpoint ─┐
  Kaggle T4 worker ─┤                          ▼
  team laptop ─────┘               ┌───────────────────────────┐
                                   │  private GitHub repo      │
  Dashboard (static site) ────────▶│  queue/  jobs/  outputs/  │
  Android app (WebView) ──────────▶│  files/  skills/  state/  │
  CLI (hivegpu ...) ──────────────▶│  Releases: big artifacts  │
                                   └───────────────────────────┘
```

## Parts

| Part | Code | What it does |
| --- | --- | --- |
| Worker | `hivegpu/worker.py`, `hivegpu/jobs/*.py` | One process in each Colab/Kaggle session. Claims a job, runs it, checkpoints, uploads. |
| Core library | `hivegpu/github.py`, `workspace.py`, `storage.py`, `session.py` | GitHub API client, queue protocol, artifact storage, session guard. |
| CLI | `hivegpu/cli.py` | `hivegpu worker | init | status | enqueue | submit | kinds | upload | download | requeue | mcp`. |
| MCP server | `hivegpu/mcp_server.py` | Stdio MCP tools for AI coding agents (`pool_status`, `list_job_kinds`, `submit_job`, `job_status`, `wait_for_job`, `fetch_output`, `upload_file`, `list_skills`). Reuses `Workspace`; it never touches Google or Kaggle accounts. |
| Dashboard | `web/` (React + Vite + TypeScript) | Static site. Talks straight to the GitHub REST API with your token. |
| Android app | `android/` (Java WebView) | The same dashboard plus menu links for new worker notebooks. Built by GitHub Actions. |

## Workspace repo layout

| Path | Content |
| --- | --- |
| `queue/pending/<job-id>.json`, `queue/running/...`, `queue/done/...`, `queue/failed/...` | The job queue. A job object moves between these folders. |
| `jobs/<job-id>/status.json`, `log.txt`, `checkpoint.json` | Live state pushed by the worker every 45 s and after every chunk. |
| `outputs/<job-id>/...` + `manifest.json` | Job outputs and their storage location. |
| `files/`, `files/.links/` | Context files. Big ones have a small pointer JSON in `.links/`. |
| `skills/<name>/SKILL.md` | Skills (front matter + body + optional `entrypoint.py`). |
| `state/accounts.json`, `state/heartbeats/<account>.json` | Accounts added from the dashboard and their live heartbeats. |
| `state/endpoints/` | Public URLs published by `inference` jobs. |

## Queue protocol

1. **Enqueue**: the dashboard or CLI creates `queue/pending/<id>.json`. Job ids are timestamp + random.
2. **Claim**: a worker tries to create `queue/running/<id>.json` with the same content. GitHub allows only one create, so only one worker wins. The claim records `account`, `claimed_at`, `heartbeat_at`.
3. **Run**: the job kind runs through `JobContext`. `ctx.tick()` and `ctx.flush()` push status, log and checkpoint; `ctx` flushes every 45 s and whenever a kind calls `ctx.flush()` (after every chunk).
4. **Complete**: the job moves to `queue/done/<id>.json` (or `queue/failed/`), the worker writes the manifest, and it queues the `on_success` (or `on_failure`) children. Child params get `{{job_id}}`, `{{parent_job}}` and `{{result_text}}` filled in (the error text for failure chains).
5. **Session end**: `ctx.tick()` raises `SessionEnding` when the budget or the Colab hook fires. The worker saves, then moves the job back to `queue/pending/` with a note.
6. **Stale takeover**: a running job whose heartbeat is older than 900 s can be claimed by another account (`_resumed`). Attempts are counted; 25 attempts is the limit. Chain depth is limited to 5.

## Job kinds in one place

Every kind is one function in `hivegpu/jobs/<name>.py`, registered with `@register_job(name, description=..., params_help=..., needs_gpu=...)`. `hivegpu/jobs/__init__.py` imports every module in the folder (`load_jobs()`), so a new file is automatically discovered by `hivegpu kinds`, the worker, chains and the CLI. The function takes a `JobContext` (`ctx`) and returns a dict with at least `result_text`. When the session must stop, `ctx.tick()` raises `SessionEnding`; the worker saves and requeues the job. See [docs/JOBS.md](JOBS.md) for a full example.

## Storage layer

`hivegpu/storage.py` has one `Artifacts.put/get` helper. It keeps files up to 16 MB in the repo, puts bigger ones in GitHub Releases (tag `artifacts`) and uses Hugging Face instead when `HIVE_HF_REPO` + `HIVE_HF_TOKEN` are set. The manifest records `backend`, `asset`/`path`/`url` and `size`, so the dashboard can show every file in one list.

## Dashboard

- React 18 + Vite + TypeScript, no UI framework, no analytics, no backend.
- `src/adapter.ts` defines `WorkspaceAdapter`. `GitHubWorkspace` (`workspace.ts` + `workspaceFiles.ts`) is the real one; `demo.ts` serves read-only sample data when you have not connected a repo yet.
- The token is saved in `localStorage` and is sent only to `api.github.com`. Small files go through the Contents API; big files go to Release assets.
- Polling: every 6 s the dashboard fetches heartbeats and active jobs; it reloads all lists when the active set changes.
- Deployed as static files on Freebuff Sites. `deploy.json` sets the `worker` entrypoint; `worker/index.js` adds the single-page-app fallback to `index.html`.

## Android app

Native Java WebView (`org.hivegpu.app`) that opens the deployed dashboard. A JS bridge (`AndroidDownloader.saveBase64`) saves downloads into the phone's Downloads folder. The overflow menu opens the Colab notebook, the Kaggle notebook, the dashboard in the browser, the GitHub repo and Reload. `.github/workflows/android.yml` builds the debug APK with Gradle 8.9 + JDK 17 and uploads it to the release `android-latest`.
