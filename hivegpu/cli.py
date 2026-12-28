"""Command line interface: hivegpu worker | status | enqueue | submit | kinds | init | upload | download | requeue | mcp."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from . import __version__
from .github import GitHub
from .workspace import Workspace

SAMPLE_SKILL = """---
name: story_cards
description: Built-in renderer. Turns a prompt into story cards and renders each scene as an .mp4 chunk (Pillow + ffmpeg).
fps: 24
width: 1280
height: 720
per_scene_seconds: 4.5
max_scenes: 6
palette: ["#0b1120", "#111827", "#f59e0b", "#f8fafc", "#38bdf8"]
---

# Story cards skill

This skill uses the renderer built into HiveGPU (`video_render`). It splits the prompt into up to `max_scenes` scenes and renders each scene as a card. Each scene is a chunk and is checkpointed right after it is encoded, so a session can end after any scene and another account continues.

## Prompt tips
- Write one sentence per scene.
- Keep each sentence under 20 words for a clean card.
- Put the title in the job `title` field or in `title` in the job params.

## Options
Set `fps`, `width`, `height`, `per_scene_seconds`, `max_scenes` or `palette` in the front matter, or `duration_seconds`, `title` and `filename` in the job params.
"""

SAMPLE_README = """# HiveGPU workspace

This private repository is the shared workspace of a HiveGPU team GPU pool.

| Folder | What it holds |
| --- | --- |
| `queue/pending`, `queue/running`, `queue/done`, `queue/failed` | job queue |
| `jobs/<job-id>/` | status, checkpoint and log of each job |
| `outputs/<job-id>/` | outputs and manifest of each job |
| `files/` | context files for jobs (big files are listed in `files/.links/`) |
| `skills/<name>/SKILL.md` | skills that workers use for jobs |
| `state/heartbeats/` | live state of each connected account |
| `state/accounts.json` | accounts added from the dashboard |
| `state/endpoints/` | public URLs of running inference servers |
| `app/` | copy of the HiveGPU dashboard source |

Big files (over 16 MB) go to this repo's Releases (tag `artifacts`) or to a Hugging Face dataset. The dashboard lists all of them.

Connect an account: open the worker notebook in Colab or Kaggle, add a secret `HIVE_REPO_TOKEN` (fine-grained token for this repo, Contents: read and write), set `HIVE_REPO` to this repo, and run it.

Full docs: https://github.com/zarifsharker4/hivegpu
"""

SAMPLE_WELCOME = "# Welcome\n\nUpload context files here. Workers can read them: codegen includes them in prompts, and skills get them in HIVE_CONTEXT_DIR.\n"


def resolve_token(explicit: Optional[str] = None) -> str:
    if explicit:
        return explicit
    env = os.environ.get("HIVE_REPO_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if env:
        return env
    try:
        from google.colab import userdata  # type: ignore
        value = userdata.get("HIVE_REPO_TOKEN")
        if value:
            return str(value)
    except Exception:
        pass
    try:
        from kaggle_secrets import UserSecretsClient  # type: ignore
        value = UserSecretsClient().get_secret("HIVE_REPO_TOKEN")
        if value:
            return str(value)
    except Exception:
        pass
    if sys.stdin.isatty():
        return getpass.getpass("GitHub token for the workspace repo (Contents: read and write): ")
    raise SystemExit("No token. Set HIVE_REPO_TOKEN or pass --token.")


def resolve_repo(explicit: Optional[str]) -> tuple:
    repo = explicit or os.environ.get("HIVE_REPO")
    if not repo:
        try:
            from google.colab import userdata  # type: ignore
            repo = userdata.get("HIVE_REPO")
        except Exception:
            repo = None
    if not repo or "/" not in str(repo):
        raise SystemExit("Set --repo owner/name or HIVE_REPO=owner/name.")
    owner, name = str(repo).split("/", 1)
    return owner.strip(), name.strip()


def make_github(args: argparse.Namespace) -> GitHub:
    owner, name = resolve_repo(getattr(args, "repo", None))
    token = resolve_token(getattr(args, "token", None))
    return GitHub(token, owner, name)


def cmd_init(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    files = (
        ("README.md", SAMPLE_README),
        ("skills/story_cards/SKILL.md", SAMPLE_SKILL),
        ("files/welcome.md", SAMPLE_WELCOME),
        ("state/accounts.json", "[]\n"),
        ("queue/pending/.gitkeep", ""),
        ("queue/running/.gitkeep", ""),
        ("queue/done/.gitkeep", ""),
        ("queue/failed/.gitkeep", ""),
        ("state/heartbeats/.gitkeep", ""),
        ("state/endpoints/.gitkeep", ""),
        ("outputs/.gitkeep", ""),
    )
    created = []
    for path, content in files:
        if ws.gh.create_file(path, content, f"init: {path}"):
            created.append(path)
    print(f"Workspace {ws.full_name}: created {len(created)} file(s)")
    for path in created:
        print("  +", path)
    print("Next: upload a skill or context file, then start a worker notebook.")


def cmd_kinds(args: argparse.Namespace) -> None:
    from .jobs import list_kinds

    for kind in list_kinds():
        gpu = "GPU" if kind.needs_gpu else "CPU"
        print(f"{kind.name}  [{gpu}]")
        print(f"  {kind.description}")
        for key, help_text in kind.params_help.items():
            print(f"    {key}: {help_text}")
        print()


def cmd_enqueue(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    if args.file:
        spec = json.loads(Path(args.file).read_text(encoding="utf-8"))
        job = ws.enqueue(kind=spec.get("kind", ""), params=spec.get("params") or {}, title=spec.get("title"),
                         on_success=spec.get("on_success") or [], on_failure=spec.get("on_failure") or [],
                         created_by="cli")
    else:
        if not args.kind:
            raise SystemExit("Pass --kind or --file spec.json")
        params = json.loads(args.params) if args.params else {}
        job = ws.enqueue(kind=args.kind, params=params, title=args.title, created_by="cli")
    print(f"queued {job['id']} ({job['kind']}): {job['title']}")


def cmd_status(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    print(f"workspace: {ws.full_name}")
    accounts = ws.get_json("state/accounts.json") or []
    hbs: Dict[str, Any] = {}
    for item in ws.gh.list_dir("state/heartbeats"):
        if item.get("type") == "file" and item["name"].endswith(".json"):
            data = ws.get_json(item["path"])
            if isinstance(data, dict) and data.get("account"):
                hbs[data["account"]] = data

    def describe(acc_id: str, provider: str) -> str:
        hb = hbs.get(acc_id)
        if not hb:
            return f"  {acc_id:<14} {provider:<7} offline (never connected)"
        extra = ""
        if hb.get("job_id"):
            extra = f" job={hb['job_id']} {hb.get('progress', 0)}% {hb.get('stage') or ''}"
        return f"  {acc_id:<14} {provider:<7} {hb.get('status', '?'):<7} updated {hb.get('updated_at')}{extra}"

    print("\naccounts:")
    seen = set()
    for acc in accounts if isinstance(accounts, list) else []:
        if isinstance(acc, dict) and acc.get("id"):
            seen.add(acc["id"])
            print(describe(acc["id"], str(acc.get("provider") or "")))
    for acc_id, hb in hbs.items():
        if acc_id not in seen:
            print(describe(acc_id, str(hb.get("provider") or "")))
    if not accounts and not hbs:
        print("  (none)")

    print("\nqueue:")
    for name, docs in (("pending", ws.list_pending()), ("running", ws.list_running()),
                       ("done", ws.list_done()), ("failed", ws.list_failed())):
        print(f"  {name}: {len(docs)}")
        shown = docs[-5:] if name in ("done", "failed") else docs
        for d in shown:
            who = f" @{d['claim']['account']}" if d.get("claim") else ""
            print(f"    {d.get('id')}  {str(d.get('kind', '')):<13} {d.get('title', '')}{who}")


def cmd_upload(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    path = Path(args.path)
    if not path.is_file():
        raise SystemExit(f"file not found: {path}")
    data = path.read_bytes()
    if args.folder == "files":
        entry = ws.upload_file(args.name or path.name, data)
    else:
        folder = args.folder.strip("/")
        remote = f"{folder}/{args.name or path.name}"
        entry = ws.artifacts.put(remote, data, f"upload: {remote}", asset_prefix=folder)
    print(f"uploaded {path.name} -> {entry.get('backend')} ({entry.get('size', len(data))} bytes)")
    if entry.get("path"):
        print("  path:", entry["path"])
    if entry.get("asset"):
        print("  release asset:", entry["asset"])
    if entry.get("url"):
        print("  url:", entry["url"])


def cmd_download(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    if args.path:
        found = ws.gh.get_file(args.path)
        if found is None:
            raise SystemExit(f"not found in repo: {args.path}")
        data = found["bytes"]
        name = args.out or Path(args.path).name
    elif args.job and args.name:
        manifest = ws.load_manifest(args.job)
        entry = next((a for a in manifest.get("artifacts", []) if a.get("name") == args.name), None)
        if entry is None:
            raise SystemExit(f"{args.name} is not in outputs/{args.job}/manifest.json")
        data = ws.artifacts.get(entry)
        name = args.out or Path(args.name).name
    else:
        raise SystemExit("Use --path <repo path> or --job <job id> --name <output name>")
    dest = Path(name)
    dest.write_bytes(data)
    print(f"saved {dest} ({len(data)} bytes)")


def cmd_requeue(args: argparse.Namespace) -> None:
    ws = Workspace(make_github(args))
    running = ws.list_running()
    if args.job:
        targets = [d for d in running if d.get("id") == args.job]
        if not targets:
            record = ws.get_job_record(args.job)
            if record is None:
                raise SystemExit(f"job not found: {args.job}")
            print(f"{args.job} is not running (it is finished or pending already)")
            return
    else:
        targets = running
    if not targets:
        print("no running jobs")
        return
    for doc in targets:
        ws.requeue_job(doc, "requeued from the CLI")
        print("requeued", doc["id"])


def cmd_mcp(args: argparse.Namespace) -> None:
    from .mcp_server import build_server

    build_server().run(transport="stdio")


def cmd_submit(args: argparse.Namespace) -> None:
    from .mcp_server import fetch_output, submit_job, wait_for_job

    ws = Workspace(make_github(args))
    params = json.loads(args.params) if args.params else {}
    on_success = json.loads(args.on_success) if args.on_success else []
    on_failure = json.loads(args.on_failure) if args.on_failure else []
    job = submit_job(ws, args.kind, prompt=args.input, skill=args.skill, title=args.title,
                     params=params, on_success=on_success, on_failure=on_failure, created_by="cli submit")
    print(f"queued {job['job_id']} ({job['kind']}): {job['title']}", flush=True)
    if not args.wait:
        print(f"job id: {job['job_id']} (add --wait to wait for the result)", flush=True)
        return

    def on_update(status: Dict[str, Any]) -> None:
        who = status.get("account") or "no worker yet"
        print(f"  {status['job_id']}: {status.get('state')} {status.get('progress')}% "
              f"{status.get('stage') or ''} ({who})", flush=True)

    result = wait_for_job(ws, job["job_id"], timeout_seconds=args.timeout, poll_seconds=args.poll,
                          on_update=on_update)
    state = result.get("state")
    if state == "failed":
        print("failed: " + str(result.get("error") or "unknown error"))
        raise SystemExit(1)
    if result.get("timed_out"):
        print(f"still {state} after {result.get('waited_seconds')}s. Add --timeout, or call again with the same job.")
        raise SystemExit(1)
    print("result: " + (result.get("result_text") or "(no result text)"))
    outputs = result.get("outputs") or []
    if args.out and outputs:
        saved = fetch_output(ws, job["job_id"], save_to=args.out).get("saved", [])
        for item in saved:
            print(f"saved {item['name']} -> {item['path']} ({item['bytes']} bytes)")
    elif outputs:
        for art in outputs:
            where = art.get("url") or art.get("repo_path")
            print(f"output {art.get('name')} ({art.get('backend')}, {art.get('size')} bytes): {where}")
    else:
        print("outputs: none")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hivegpu",
                                     description="HiveGPU - a team GPU pool on free Colab and Kaggle T4 accounts.")
    parser.add_argument("--version", action="version", version=f"hivegpu {__version__}")
    sub = parser.add_subparsers(dest="command")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", help="workspace repo as owner/name (or env HIVE_REPO)")
    common.add_argument("--token", help="GitHub token (or env HIVE_REPO_TOKEN; never commit it)")

    worker = sub.add_parser("worker", parents=[common], help="run the worker inside this Colab/Kaggle session")
    worker.add_argument("--account", default=os.environ.get("HIVE_ACCOUNT") or "worker-1")
    worker.add_argument("--provider", choices=["colab", "kaggle", "local"], default="colab")
    worker.add_argument("--poll", type=float, default=12.0, help="seconds between queue polls")
    worker.add_argument("--checkpoint-interval", type=float, default=45.0,
                        help="seconds between log/status/checkpoint pushes (default 45)")
    worker.add_argument("--session-minutes", type=float, default=None, help="safe session budget in minutes (0 = no limit)")
    worker.add_argument("--stale-after", type=int, default=900, help="take over a quiet running job after N seconds")
    worker.add_argument("--once", action="store_true", help="run at most one job, then exit")
    worker.add_argument("--work-dir", default=None, help="local scratch folder for job files")
    worker.add_argument("--colab-hook", action="store_true", help="listen for the Colab session-ending warning")

    p_init = sub.add_parser("init", parents=[common], help="create the workspace folders and sample skill")
    p_init.set_defaults(func=cmd_init)
    p_kinds = sub.add_parser("kinds", help="list job kinds and their params")
    p_kinds.set_defaults(func=cmd_kinds)
    p_status = sub.add_parser("status", parents=[common], help="show accounts and queue state")
    p_status.set_defaults(func=cmd_status)
    p_enqueue = sub.add_parser("enqueue", parents=[common], help="add a job to the queue")
    p_enqueue.add_argument("--kind")
    p_enqueue.add_argument("--title")
    p_enqueue.add_argument("--params", help="JSON object of job params")
    p_enqueue.add_argument("--file", help="job spec JSON file (kind, params, on_success, on_failure)")
    p_enqueue.set_defaults(func=cmd_enqueue)
    p_upload = sub.add_parser("upload", parents=[common], help="upload a context file (small -> repo, big -> Releases/HF)")
    p_upload.add_argument("path")
    p_upload.add_argument("--name", help="remote file name")
    p_upload.add_argument("--folder", default="files", help="repo folder (default files)")
    p_upload.set_defaults(func=cmd_upload)
    p_download = sub.add_parser("download", parents=[common], help="download an output or repo file")
    p_download.add_argument("--job", help="job id (with --name)")
    p_download.add_argument("--name", help="output name from the job manifest")
    p_download.add_argument("--path", help="repo file path")
    p_download.add_argument("--out", help="local file name")
    p_download.set_defaults(func=cmd_download)
    p_requeue = sub.add_parser("requeue", parents=[common], help="move running job(s) back to pending")
    p_requeue.add_argument("--job", help="job id (default: all running jobs)")
    p_requeue.set_defaults(func=cmd_requeue)

    p_mcp = sub.add_parser("mcp", help="run the MCP server over stdio so an AI coding agent can use the pool")
    p_mcp.set_defaults(func=cmd_mcp)

    p_submit = sub.add_parser("submit", parents=[common],
                              help="queue a job in one command; --wait prints the result and output paths")
    p_submit.add_argument("kind", help="job kind (run 'hivegpu kinds' to list them)")
    p_submit.add_argument("--input", help="prompt or input text for the job (stored in params.prompt)")
    p_submit.add_argument("--params", help="JSON object of extra job params")
    p_submit.add_argument("--skill", help="skill folder under skills/ (stored in params.skill)")
    p_submit.add_argument("--title", help="job title")
    p_submit.add_argument("--on-success", dest="on_success", help="JSON list of chained job templates")
    p_submit.add_argument("--on-failure", dest="on_failure", help="JSON list of chained job templates")
    p_submit.add_argument("--wait", action="store_true", help="wait for the job to finish and print the result")
    p_submit.add_argument("--timeout", type=float, default=1800.0, help="seconds to wait with --wait (default 1800)")
    p_submit.add_argument("--poll", type=float, default=5.0, help="seconds between status checks (default 5)")
    p_submit.add_argument("--out", help="download outputs into this local folder after the job finishes")
    p_submit.set_defaults(func=cmd_submit)
    return parser


def main(argv: Optional[list] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "worker":
        from .worker import run_worker
        run_worker(args)
        return
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return
    func(args)
