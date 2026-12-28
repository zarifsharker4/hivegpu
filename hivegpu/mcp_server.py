"""HiveGPU MCP server: let an AI coding agent use the GPU pool directly.

Run it over stdio with ``hivegpu mcp`` or ``python -m hivegpu.mcp_server``.

It talks to the same private workspace repo as the worker, the CLI and the dashboard.
The agent never signs in to Google or Kaggle: the Colab and Kaggle worker notebooks stay
the only place where a GPU account connects, through the HIVE_REPO_TOKEN secret.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .github import GitHub
from .jobs import get_kind, list_kinds, load_jobs
from .storage import safe_name
from .workspace import (
    ACCOUNTS,
    DONE,
    ENDPOINTS,
    FAILED,
    HEARTBEATS,
    JOBS,
    PENDING,
    RUNNING,
    SKILLS,
    Workspace,
    slug,
)

ONLINE_WINDOW_SECONDS = 90
STALE_CLAIM_SECONDS = 900
DEFAULT_WAIT_SECONDS = 60
MAX_WAIT_SECONDS = 3600
LOG_TAIL_LINES = 20
MAX_RESULT_CHARS = 6000


class McpConfigError(RuntimeError):
    """The MCP server is not configured (missing HIVE_REPO or HIVE_REPO_TOKEN)."""


def workspace_from_env(environ: Optional[Dict[str, str]] = None) -> Workspace:
    """Build a Workspace from HIVE_REPO and HIVE_REPO_TOKEN."""
    env = os.environ if environ is None else environ
    repo = str(env.get("HIVE_REPO") or "").strip()
    token = str(env.get("HIVE_REPO_TOKEN") or env.get("GITHUB_TOKEN") or "").strip()
    if not repo or "/" not in repo:
        raise McpConfigError("Set HIVE_REPO=owner/name (the private workspace repo) for this MCP server.")
    if not token:
        raise McpConfigError("Set HIVE_REPO_TOKEN (fine-grained GitHub token for the workspace repo, "
                             "Contents: read and write) for this MCP server.")
    owner, name = repo.split("/", 1)
    return Workspace(GitHub(token, owner.strip(), name.strip()))


def _age_seconds(value: Any) -> float:
    if not value:
        return float("inf")
    try:
        stamp = _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return float("inf")
    return time.time() - stamp


# -- tool handlers (plain functions so tests and the CLI can reuse them) -----

def pool_status(ws: Workspace) -> Dict[str, Any]:
    """Accounts, who is idle or busy, and queued job counts."""
    now = time.time()
    registered = ws.get_json(ACCOUNTS) or []
    accounts: Dict[str, Dict[str, Any]] = {}

    def entry(acc_id: str, provider: str = "colab", label: Optional[str] = None) -> Dict[str, Any]:
        if acc_id not in accounts:
            accounts[acc_id] = {"account": acc_id, "label": label or acc_id, "provider": provider,
                                "status": "offline", "job_id": None, "progress": None, "stage": None,
                                "gpu": None, "last_seen": None}
        return accounts[acc_id]

    for rec in registered if isinstance(registered, list) else []:
        if isinstance(rec, dict) and rec.get("id"):
            entry(str(rec["id"]), str(rec.get("provider") or "colab"), rec.get("label"))

    for item in ws.gh.list_dir(HEARTBEATS):
        if item.get("type") != "file" or not item.get("name", "").endswith(".json"):
            continue
        hb = ws.get_json(item["path"])
        if not isinstance(hb, dict) or not hb.get("account"):
            continue
        acc = entry(str(hb["account"]), str(hb.get("provider") or "colab"))
        acc["provider"] = str(hb.get("provider") or acc["provider"])
        if hb.get("gpu"):
            acc["gpu"] = hb["gpu"]
        acc["last_seen"] = hb.get("updated_at")
        if _age_seconds(hb.get("updated_at")) < ONLINE_WINDOW_SECONDS:
            acc["status"] = str(hb.get("status") or "idle")
            acc["job_id"] = hb.get("job_id")
            acc["progress"] = hb.get("progress")
            acc["stage"] = hb.get("stage")

    pending = ws.list_pending()
    running = ws.list_running()
    done = ws.list_done()
    failed = ws.list_failed()

    running_jobs: List[Dict[str, Any]] = []
    for job in running:
        claim = job.get("claim") or {}
        acc_id = str(claim.get("account") or "")
        job_id = job.get("id")
        status = ws.get_status(str(job_id)) or {}
        progress = status.get("progress")
        stage = status.get("stage")
        running_jobs.append({"job_id": job_id, "kind": job.get("kind"), "title": job.get("title"),
                             "account": acc_id or None, "progress": progress, "stage": stage})
        if not acc_id:
            continue
        acc = entry(acc_id, str(job.get("provider") or "colab"))
        claim_at = claim.get("heartbeat_at") or claim.get("claimed_at")
        claim_age = now - (_dt.datetime.fromisoformat(str(claim_at).replace("Z", "+00:00")).timestamp()
                           if claim_at else now)
        if claim_age <= STALE_CLAIM_SECONDS:
            acc["status"] = "busy"
            acc["job_id"] = job_id
            acc["progress"] = progress if progress is not None else acc.get("progress")
            acc["stage"] = stage if stage is not None else acc.get("stage")
            if not acc.get("last_seen") or _age_seconds(acc["last_seen"]) > claim_age:
                acc["last_seen"] = claim_at

    listed = sorted(accounts.values(), key=lambda a: a["account"])
    return {
        "workspace": ws.full_name,
        "accounts": listed,
        "online": sum(1 for a in listed if a["status"] != "offline"),
        "idle": sum(1 for a in listed if a["status"] == "idle"),
        "busy": sum(1 for a in listed if a["status"] == "busy"),
        "queue": {"pending": len(pending), "running": len(running), "done": len(done), "failed": len(failed)},
        "pending_jobs": [{"job_id": j.get("id"), "kind": j.get("kind"), "title": j.get("title"),
                          "created_at": j.get("created_at")} for j in pending],
        "running_jobs": running_jobs,
    }


def _param_schema(help_text: str) -> Dict[str, Any]:
    low = help_text.lower()
    prop: Dict[str, Any] = {"description": help_text}
    if low.startswith(("true", "false")) or "true/false" in low or "true:" in low:
        prop["type"] = "boolean"
    else:
        match = re.search(r"default\s+([0-9]+(?:\.[0-9]+)?)", low)
        if match:
            prop["type"] = "number" if "." in match.group(1) else "integer"
    return prop


def list_job_kinds() -> Dict[str, Any]:
    """The pluggable job kinds with their input fields."""
    kinds = []
    for kind in list_kinds():
        props = {key: _param_schema(help_text) for key, help_text in kind.params_help.items()}
        kinds.append({
            "name": kind.name,
            "description": kind.description,
            "needs_gpu": kind.needs_gpu,
            "input_schema": {"type": "object", "properties": props, "additionalProperties": True},
        })
    return {"kinds": kinds,
            "note": "Pass these fields in submit_job params. A kind can also be chained with on_success / on_failure."}


def _validate_chain(templates: Any, field: str, known: Any) -> List[Dict[str, Any]]:
    if templates is None:
        return []
    if not isinstance(templates, list):
        raise ValueError(f"{field} must be a list of job templates like {{\"kind\": \"video_render\", \"params\": {{...}}}}.")
    for template in templates:
        if not isinstance(template, dict) or not template.get("kind"):
            raise ValueError(f"Each {field} entry needs a 'kind'.")
        if template["kind"] not in known:
            raise ValueError(f"{field} uses unknown job kind {template['kind']!r}. Known kinds: {', '.join(sorted(known))}.")
        _validate_chain(template.get("on_success"), "on_success", known)
        _validate_chain(template.get("on_failure"), "on_failure", known)
    return templates


def submit_job(ws: Workspace, kind: str, prompt: Optional[str] = None,
               params: Optional[Dict[str, Any]] = None, skill: Optional[str] = None,
               title: Optional[str] = None, on_success: Optional[List[Dict[str, Any]]] = None,
               on_failure: Optional[List[Dict[str, Any]]] = None,
               created_by: str = "mcp") -> Dict[str, Any]:
    """Queue a job in the workspace and return its job id."""
    known = set(load_jobs().keys())
    if not kind or kind not in known:
        raise ValueError(f"Unknown job kind {kind!r}. Known kinds: {', '.join(sorted(known))}.")
    if params is not None and not isinstance(params, dict):
        raise ValueError("params must be a JSON object (dictionary) of job params.")
    merged: Dict[str, Any] = dict(params or {})
    if prompt not in (None, ""):
        merged.setdefault("prompt", str(prompt))
    if skill:
        merged.setdefault("skill", slug(skill))
    on_success = _validate_chain(on_success, "on_success", known)
    on_failure = _validate_chain(on_failure, "on_failure", known)
    job = ws.enqueue(kind=kind, params=merged, title=title or (str(prompt).strip().splitlines()[0][:60]
                                                              if prompt else kind),
                     on_success=on_success, on_failure=on_failure, created_by=created_by)
    return {"job_id": job["id"], "kind": job["kind"], "title": job["title"], "state": "pending",
            "queue_path": f"{PENDING}/{job['id']}.json",
            "message": f"Job queued. Call wait_for_job or job_status with job_id '{job['id']}'."}


def _find_job(ws: Workspace, job_id: str) -> Any:
    for folder, state in ((RUNNING, "running"), (DONE, "done"), (FAILED, "failed"), (PENDING, "pending")):
        data = ws.get_json(f"{folder}/{job_id}.json")
        if isinstance(data, dict) and data.get("id"):
            return state, data
    record = ws.get_json(f"{JOBS}/{job_id}/job.json")
    status = ws.get_status(job_id)
    if isinstance(record, dict) or isinstance(status, dict):
        base = record if isinstance(record, dict) else {}
        state = (status or {}).get("state") or base.get("state") or "unknown"
        return state, base
    raise ValueError(f"Job not found: {job_id}")


def _artifact_view(ws: Workspace, entry: Dict[str, Any]) -> Dict[str, Any]:
    backend = entry.get("backend") or "repo"
    view: Dict[str, Any] = {"name": entry.get("name"), "size": entry.get("size"), "backend": backend}
    if entry.get("note"):
        view["note"] = entry["note"]
    if entry.get("sha256"):
        view["sha256"] = entry["sha256"]
    if backend == "release":
        view["release_tag"] = entry.get("release_tag")
        view["asset"] = entry.get("asset")
        view["url"] = entry.get("url")
    elif backend == "huggingface":
        view["hf_repo"] = entry.get("hf_repo")
        view["repo_path"] = entry.get("path")
        view["url"] = entry.get("url")
    else:
        view["repo_path"] = entry.get("path")
        view["url"] = (f"https://api.github.com/repos/{ws.gh.owner}/{ws.gh.repo}/contents/"
                       f"{entry.get('path')}")
    return view


def job_status(ws: Workspace, job_id: str) -> Dict[str, Any]:
    """State, progress, last log lines, checkpoint info and output manifest of one job."""
    state, record = _find_job(ws, job_id)
    status = ws.get_status(job_id) or {}
    lines = ws.read_log(job_id).splitlines()
    checkpoint = ws.load_checkpoint(job_id)
    manifest = ws.load_manifest(job_id)
    result = record.get("result") if isinstance(record.get("result"), dict) else {}
    claim = record.get("claim") if isinstance(record.get("claim"), dict) else {}
    out: Dict[str, Any] = {
        "job_id": job_id,
        "kind": record.get("kind") or status.get("kind"),
        "title": record.get("title") or status.get("title"),
        "state": state,
        "progress": status.get("progress", 100 if state == "done" else 0),
        "stage": status.get("stage"),
        "account": status.get("account") or claim.get("account"),
        "parent": record.get("parent"),
        "attempts": record.get("attempts"),
        "created_at": record.get("created_at"),
        "updated_at": status.get("updated_at"),
        "finished_at": record.get("finished_at") or status.get("finished_at"),
        "log_tail": lines[-LOG_TAIL_LINES:],
        "checkpoint": {"saved": bool(checkpoint), "updated_at": checkpoint.get("updated_at"),
                       "keys": sorted(k for k in checkpoint if k != "updated_at")},
        "outputs": [_artifact_view(ws, a) for a in manifest.get("artifacts", [])],
    }
    if record.get("error"):
        out["error"] = record["error"]
    if result.get("result_text"):
        out["result_text"] = str(result["result_text"])[:MAX_RESULT_CHARS]
    endpoint = ws.get_json(f"{ENDPOINTS}/{job_id}.json")
    if isinstance(endpoint, dict) and endpoint.get("url"):
        out["endpoint"] = endpoint
    return out


def wait_for_job(ws: Workspace, job_id: str, timeout_seconds: float = DEFAULT_WAIT_SECONDS,
                 poll_seconds: float = 5.0,
                 on_update: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
    """Wait until a job is done or failed, or until the timeout ends."""
    try:
        timeout = float(timeout_seconds)
    except (TypeError, ValueError):
        timeout = float(DEFAULT_WAIT_SECONDS)
    timeout = max(0.0, min(timeout, float(MAX_WAIT_SECONDS)))
    try:
        poll = float(poll_seconds)
    except (TypeError, ValueError):
        poll = 5.0
    poll = max(1.0, poll)
    started = time.time()
    last_sig: Any = None
    while True:
        status = job_status(ws, job_id)
        state = status["state"]
        if on_update is not None:
            sig = (state, status.get("progress"), status.get("stage"), status.get("account"))
            if sig != last_sig:
                on_update(status)
                last_sig = sig
        if state in ("done", "failed"):
            status["timed_out"] = False
            status["waited_seconds"] = round(time.time() - started, 1)
            return status
        remaining = timeout - (time.time() - started)
        if remaining <= 0:
            status["timed_out"] = True
            status["waited_seconds"] = round(time.time() - started, 1)
            status["message"] = (f"Job is still {state} after {timeout:.0f}s. Call wait_for_job again or "
                                 "check job_status. A worker must be connected for the job to run.")
            return status
        time.sleep(min(poll, remaining))


def fetch_output(ws: Workspace, job_id: str, name: Optional[str] = None,
                 save_to: Optional[str] = None) -> Dict[str, Any]:
    """Download links and the file list for a job's outputs. With save_to, download the files."""
    manifest = ws.load_manifest(job_id)
    artifacts = list(manifest.get("artifacts", []))
    if name:
        artifacts = [a for a in artifacts if a.get("name") == name]
        if not artifacts:
            available = [a.get("name") for a in manifest.get("artifacts", [])]
            raise ValueError(f"{name!r} is not an output of {job_id}. Available: {available or 'none'}.")
    if not artifacts:
        return {"job_id": job_id, "outputs": [],
                "message": "This job has no outputs yet. Check job_status to see if it is still running."}
    outputs = []
    for artifact in artifacts:
        view = _artifact_view(ws, artifact)
        view["cli_download"] = f"hivegpu download --job {job_id} --name {artifact.get('name')}"
        outputs.append(view)
    out: Dict[str, Any] = {
        "job_id": job_id,
        "outputs": outputs,
        "note": ("Big files live in GitHub Releases or Hugging Face and are listed transparently. "
                 "Pass save_to (a local folder) to download the selected files through this server."),
    }
    if save_to:
        target = Path(save_to).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        saved = []
        for artifact in artifacts:
            data = ws.artifacts.get(artifact)
            dest = target / safe_name(artifact.get("name") or "output.bin")
            dest.write_bytes(data)
            saved.append({"name": artifact.get("name"), "path": str(dest), "bytes": len(data)})
        out["saved"] = saved
    return out


def upload_file(ws: Workspace, name: str, content: Optional[str] = None, path: Optional[str] = None,
                skill: Optional[str] = None, note: str = "") -> Dict[str, Any]:
    """Upload a small context file (files/) or a skill file (skills/<skill>/<name>) to the workspace."""
    if not name or not str(name).strip():
        raise ValueError("name is required (the file name in the workspace).")
    if content is None and path is None:
        raise ValueError("Pass content (text) or path (a local file on this machine).")
    if content is not None:
        data = content.encode("utf-8") if isinstance(content, str) else bytes(content)
    else:
        local = Path(str(path)).expanduser()
        if not local.is_file():
            raise ValueError(f"Local file not found: {local}")
        data = local.read_bytes()
    if skill:
        skill_name = slug(skill)
        filename = safe_name(name)
        if len(data) > ws.artifacts.small_limit:
            raise ValueError(f"Skill files must be at most {ws.artifacts.small_limit // (1024 * 1024)} MB "
                             "(they live in the git repo).")
        repo_path = f"{SKILLS}/{skill_name}/{filename}"
        ws.put(repo_path, data, f"skills: upload {skill_name}/{filename}")
        return {"uploaded": filename, "skill": skill_name, "backend": "repo", "path": repo_path, "size": len(data)}
    entry = ws.upload_file(str(name), data, note)
    out = {"uploaded": entry.get("name") or safe_name(name), "backend": entry.get("backend"),
           "size": entry.get("size", len(data)), "path": entry.get("path")}
    for key in ("asset", "url", "release_tag", "hf_repo"):
        if entry.get(key):
            out[key] = entry[key]
    if note:
        out["note"] = note
    return out


def list_skills(ws: Workspace) -> Dict[str, Any]:
    """List the skills available in the workspace."""
    skills = []
    for skill in ws.list_skills():
        skills.append({"name": skill.get("name"), "description": skill.get("description"),
                       "files": skill.get("files", []), "meta": skill.get("meta", {})})
    return {"skills": skills}


# -- MCP server --------------------------------------------------------------

SERVER_INSTRUCTIONS = (
    "HiveGPU is a shared GPU pool: free Google Colab and Kaggle T4 accounts run jobs from one "
    "private GitHub workspace repo. Use these tools to check the pool, submit a job, wait for it "
    "and fetch the outputs. The user runs the worker notebooks themselves; never ask for Google or "
    "Kaggle passwords or try to sign in for them. Typical flow: pool_status -> list_job_kinds -> "
    "submit_job -> wait_for_job -> fetch_output. Big outputs (over 16 MB) live in GitHub Releases "
    "or Hugging Face and fetch_output lists them."
)

DESC_POOL_STATUS = ("Show the GPU pool: connected accounts (idle, busy or offline with their job), "
                    "and the number of pending, running, done and failed jobs.")
DESC_LIST_JOB_KINDS = ("List the job kinds (inference, codegen, video_render, render_fix) with a "
                       "description and the JSON schema of their input fields. Call this before submit_job.")
DESC_SUBMIT_JOB = ("Queue a job in the shared pool and return its job_id. Give kind, prompt (or params), "
                   "optional skill name, and optional on_success/on_failure chains of job templates. "
                   "A connected worker picks it up; the job survives session ends through checkpoints.")
DESC_JOB_STATUS = ("Get one job: state (pending, running, done, failed), progress, stage, which account "
                   "runs it, the last log lines, checkpoint keys and the output manifest.")
DESC_WAIT_FOR_JOB = ("Wait up to timeout_seconds for a job to finish and return its result summary, "
                     "log tail and outputs. Returns timed_out=true when the job is still running; call "
                     "again if so. Keep timeouts short for the client (60 s is a good default).")
DESC_FETCH_OUTPUT = ("List a job's outputs with download links (GitHub Release or Hugging Face for big "
                     "files, repo path for small ones). Pass save_to as a local folder to download the "
                     "selected files through this server.")
DESC_UPLOAD_FILE = ("Upload a small context file to files/, or with skill='<name>' upload a skill file "
                    "to skills/<name>/<file>. Give text in content, or give a local file path in path. "
                    "Big context files go to Releases automatically.")
DESC_LIST_SKILLS = "List the skills in the workspace (name, description, files, front matter)."


def mcp_server_class():
    """Return MCPServer (mcp 2.x) or FastMCP (mcp 1.x)."""
    try:
        from mcp.server.mcpserver import MCPServer  # type: ignore

        return MCPServer
    except ImportError:
        pass
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore

        return FastMCP
    except ImportError as exc:
        raise RuntimeError('The MCP server needs the official MCP Python SDK. Install it: pip install "mcp" '
                           '(or pip install "hivegpu[mcp]").') from exc


def build_server(ws: Optional[Workspace] = None):
    """Create the MCP server with the HiveGPU tools registered."""
    server_cls = mcp_server_class()
    server = server_cls(name="HiveGPU", instructions=SERVER_INSTRUCTIONS)

    def get_ws() -> Workspace:
        return ws if ws is not None else workspace_from_env()

    def call(fn: Callable[[Workspace], Dict[str, Any]]) -> Dict[str, Any]:
        """Run a handler. A missing HIVE_REPO / HIVE_REPO_TOKEN is returned as data, so the agent sees it."""
        try:
            return fn(get_ws())
        except McpConfigError as exc:
            return {"error": str(exc),
                    "hint": "Add HIVE_REPO and HIVE_REPO_TOKEN to the MCP server env in the client config."}

    @server.tool(name="pool_status", description=DESC_POOL_STATUS)
    def _pool_status() -> Dict[str, Any]:
        return call(pool_status)

    @server.tool(name="list_job_kinds", description=DESC_LIST_JOB_KINDS)
    def _list_job_kinds() -> Dict[str, Any]:
        return list_job_kinds()

    @server.tool(name="submit_job", description=DESC_SUBMIT_JOB)
    def _submit_job(kind: str, prompt: Optional[str] = None, params: Optional[Dict[str, Any]] = None,
                    skill: Optional[str] = None, title: Optional[str] = None,
                    on_success: Optional[List[Dict[str, Any]]] = None,
                    on_failure: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        return call(lambda w: submit_job(w, kind, prompt=prompt, params=params, skill=skill, title=title,
                                         on_success=on_success, on_failure=on_failure, created_by="mcp"))

    @server.tool(name="job_status", description=DESC_JOB_STATUS)
    def _job_status(job_id: str) -> Dict[str, Any]:
        return call(lambda w: job_status(w, job_id))

    @server.tool(name="wait_for_job", description=DESC_WAIT_FOR_JOB)
    def _wait_for_job(job_id: str, timeout_seconds: int = DEFAULT_WAIT_SECONDS,
                      poll_seconds: float = 5.0) -> Dict[str, Any]:
        return call(lambda w: wait_for_job(w, job_id, timeout_seconds=timeout_seconds, poll_seconds=poll_seconds))

    @server.tool(name="fetch_output", description=DESC_FETCH_OUTPUT)
    def _fetch_output(job_id: str, name: Optional[str] = None,
                      save_to: Optional[str] = None) -> Dict[str, Any]:
        return call(lambda w: fetch_output(w, job_id, name=name, save_to=save_to))

    @server.tool(name="upload_file", description=DESC_UPLOAD_FILE)
    def _upload_file(name: str, content: Optional[str] = None, path: Optional[str] = None,
                     skill: Optional[str] = None, note: str = "") -> Dict[str, Any]:
        return call(lambda w: upload_file(w, name, content=content, path=path, skill=skill, note=note))

    @server.tool(name="list_skills", description=DESC_LIST_SKILLS)
    def _list_skills() -> Dict[str, Any]:
        return call(list_skills)

    return server


def main() -> None:
    server = build_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
