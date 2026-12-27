"""The workspace is one GitHub repository: queue, state, files, skills and outputs."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from .github import GitHub, GitHubError
from .storage import ArtifactStore, now_iso, safe_name

PENDING = "queue/pending"
RUNNING = "queue/running"
DONE = "queue/done"
FAILED = "queue/failed"
JOBS = "jobs"
OUTPUTS = "outputs"
FILES = "files"
FILE_LINKS = "files/.links"
SKILLS = "skills"
HEARTBEATS = "state/heartbeats"
ACCOUNTS = "state/accounts.json"
ENDPOINTS = "state/endpoints"

MAX_CHAIN_DEPTH = 5
MAX_RESULT_TEXT = 6000
MAX_ATTEMPTS = 25


def slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value).strip()).strip("-")
    return value or "account"


def new_job_id() -> str:
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"job-{stamp}-{os.urandom(3).hex()}"


def _parse_iso(value: str) -> float:
    return _dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def parse_front_matter(text: str) -> Tuple[Dict[str, Any], str]:
    """Parse a tiny YAML-style header (key: value lines between --- markers). No YAML dependency."""
    meta: Dict[str, Any] = {}
    body = text or ""
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) == 3:
            header, body = parts[1], parts[2].lstrip("\n")
            for line in header.splitlines():
                line = line.strip()
                if not line or line.startswith("#") or ":" not in line:
                    continue
                key, _, value = line.partition(":")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if value.startswith("[") and value.endswith("]"):
                    meta[key] = [v.strip().strip('"').strip("'") for v in value[1:-1].split(",") if v.strip()]
                elif value.lower() in ("true", "false"):
                    meta[key] = value.lower() == "true"
                elif re.fullmatch(r"-?\d+", value):
                    meta[key] = int(value)
                elif re.fullmatch(r"-?\d+\.\d+", value):
                    meta[key] = float(value)
                else:
                    meta[key] = value
    return meta, body


def _substitute(value: Any, mapping: Dict[str, str]) -> Any:
    if isinstance(value, str):
        for key, replacement in mapping.items():
            value = value.replace("{{" + key + "}}", str(replacement))
        return value
    if isinstance(value, list):
        return [_substitute(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, mapping) for key, item in value.items()}
    return value


class Workspace:
    """All repo-backed operations a worker, the CLI or the dashboard needs."""

    def __init__(self, gh: GitHub, artifacts: Optional[ArtifactStore] = None):
        self.gh = gh
        self.artifacts = artifacts or ArtifactStore(gh)

    @property
    def full_name(self) -> str:
        return f"{self.gh.owner}/{self.gh.repo}"

    def put(self, path: str, data: Any, message: str) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8")
        found = self.gh.get_file(path)
        self.gh.put_file(path, data, message, sha=found["sha"] if found else None)

    def get_json(self, path: str) -> Any:
        found = self.gh.get_file(path)
        if found is None or not found["bytes"].strip():
            return None
        return json.loads(found["bytes"].decode("utf-8"))

    # -- accounts and heartbeats -------------------------------------------
    def register_account(self, account_id: str, provider: str, label: Optional[str] = None,
                         extra: Optional[Dict[str, Any]] = None) -> None:
        account_id = slug(account_id)

        def _update(current: Any) -> Any:
            accounts = current if isinstance(current, list) else []
            for item in accounts:
                if isinstance(item, dict) and item.get("id") == account_id:
                    item["provider"] = provider
                    if label:
                        item["label"] = label
                    item["last_started_at"] = now_iso()
                    if extra:
                        item.update(extra)
                    return accounts
            entry: Dict[str, Any] = {"id": account_id, "provider": provider,
                                      "label": label or account_id, "created_at": now_iso()}
            if extra:
                entry.update(extra)
            accounts.append(entry)
            return accounts

        self.gh.update_json(ACCOUNTS, _update, f"state: register account {account_id}")

    def heartbeat(self, account_id: str, provider: str, status: str, job_id: Optional[str] = None,
                  progress: Optional[float] = None, stage: Optional[str] = None,
                  gpu: Optional[str] = None) -> None:
        account_id = slug(account_id)
        payload: Dict[str, Any] = {"account": account_id, "provider": provider, "status": status,
                                   "job_id": job_id, "progress": progress, "stage": stage, "updated_at": now_iso()}
        if gpu:
            payload["gpu"] = gpu

        def _update(current: Any) -> Any:
            data = dict(current) if isinstance(current, dict) else {}
            data.update(payload)
            data.setdefault("first_seen_at", now_iso())
            return data

        self.gh.update_json(f"{HEARTBEATS}/{account_id}.json", _update, f"heartbeat: {account_id} {status}")

    # -- queue ---------------------------------------------------------------
    def enqueue(self, kind: str, params: Optional[Dict[str, Any]] = None, title: Optional[str] = None,
                on_success: Optional[List[Dict[str, Any]]] = None, on_failure: Optional[List[Dict[str, Any]]] = None,
                parent: Optional[str] = None, depth: int = 0, created_by: str = "cli",
                job_id: Optional[str] = None) -> Dict[str, Any]:
        job_id = job_id or new_job_id()
        job: Dict[str, Any] = {
            "id": job_id, "kind": kind, "title": title or kind, "params": params or {},
            "created_at": now_iso(), "created_by": created_by, "parent": parent, "depth": depth,
            "attempts": 0, "on_success": on_success or [], "on_failure": on_failure or [],
        }
        created = self.gh.create_file(f"{PENDING}/{job_id}.json", json.dumps(job, indent=2) + "\n",
                                      f"queue: add {job_id} ({kind})")
        if not created:
            raise GitHubError(409, f"job {job_id} already exists in the queue")
        return job

    def _read_queue_docs(self, folder: str) -> List[Dict[str, Any]]:
        docs: List[Dict[str, Any]] = []
        for item in self.gh.list_dir(folder):
            if item.get("type") != "file" or not item.get("name", "").endswith(".json"):
                continue
            found = self.gh.get_file(f"{folder}/{item['name']}")
            if found is None:
                continue
            try:
                docs.append(json.loads(found["bytes"].decode("utf-8")))
            except Exception:
                continue
        docs.sort(key=lambda d: d.get("created_at", ""))
        return docs

    def list_pending(self) -> List[Dict[str, Any]]:
        return self._read_queue_docs(PENDING)

    def list_running(self) -> List[Dict[str, Any]]:
        return self._read_queue_docs(RUNNING)

    def list_done(self) -> List[Dict[str, Any]]:
        return self._read_queue_docs(DONE)

    def list_failed(self) -> List[Dict[str, Any]]:
        return self._read_queue_docs(FAILED)

    def claim(self, account_id: str, stale_after: int = 900) -> Optional[Dict[str, Any]]:
        """Claim the oldest pending job, or take over a running job whose worker went quiet."""
        account_id = slug(account_id)
        now = time.time()
        for doc in self.list_running():
            claim = doc.get("claim") or {}
            hb = claim.get("heartbeat_at") or doc.get("claimed_at")
            if not hb:
                continue
            try:
                age = now - _parse_iso(hb)
            except Exception:
                continue
            if age > stale_after:
                doc["claim"] = {"account": account_id, "claimed_at": now_iso(), "heartbeat_at": now_iso()}
                self.gh.update_json(f"{RUNNING}/{doc['id']}.json", lambda _cur, d=doc: d,
                                    f"queue: {account_id} takes over stale {doc['id']}")
                doc["_resumed"] = True
                return doc
        for job in self.list_pending():
            job_id = job["id"]
            if int(job.get("attempts", 0)) >= MAX_ATTEMPTS:
                self.gh.delete_file(f"{PENDING}/{job_id}.json", f"queue: give up {job_id}")
                failed = dict(job, state="failed", error=f"gave up after {MAX_ATTEMPTS} attempts", finished_at=now_iso())
                self.put(f"{FAILED}/{job_id}.json", json.dumps(failed, indent=2) + "\n", f"queue: failed {job_id}")
                continue
            running = dict(job)
            running["claim"] = {"account": account_id, "claimed_at": now_iso(), "heartbeat_at": now_iso()}
            running["attempts"] = int(job.get("attempts", 0)) + 1
            created = self.gh.create_file(f"{RUNNING}/{job_id}.json", json.dumps(running, indent=2) + "\n",
                                          f"queue: {account_id} claims {job_id}")
            if not created:
                continue
            self.gh.delete_file(f"{PENDING}/{job_id}.json", f"queue: {account_id} took {job_id}")
            self.put(f"{JOBS}/{job_id}/job.json", json.dumps(running, indent=2) + "\n", f"job: record {job_id}")
            return running
        return None

    def touch_claim(self, job_id: str, account_id: str) -> None:
        def _update(current: Any) -> Any:
            if not isinstance(current, dict):
                return current
            claim = current.setdefault("claim", {})
            claim["heartbeat_at"] = now_iso()
            claim["account"] = slug(account_id)
            return current

        self.gh.update_json(f"{RUNNING}/{job_id}.json", _update, f"job: heartbeat {job_id}")

    def _finish_status(self, job_id: str, job: Dict[str, Any], state: str) -> None:
        status = self.get_status(job_id) or {}
        status.update({"job_id": job_id, "kind": job.get("kind"), "title": job.get("title"),
                       "state": state, "updated_at": now_iso(), "finished_at": now_iso(),
                       "progress": 100 if state == "done" else status.get("progress", 0)})
        if state == "failed":
            status["error"] = job.get("error")
        self.put(f"{JOBS}/{job_id}/status.json", json.dumps(status, indent=2) + "\n", f"job: {state} {job_id}")

    def complete_job(self, job: Dict[str, Any], result: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        job_id = job["id"]
        done = dict(job)
        done.update({"finished_at": now_iso(), "state": "done", "result": result or {}})
        self.put(f"{DONE}/{job_id}.json", json.dumps(done, indent=2) + "\n", f"queue: done {job_id}")
        self.gh.delete_file(f"{RUNNING}/{job_id}.json", f"queue: clear running {job_id}")
        self._finish_status(job_id, done, "done")
        return done

    def fail_job(self, job: Dict[str, Any], error: str) -> Dict[str, Any]:
        job_id = job["id"]
        failed = dict(job)
        failed.update({"finished_at": now_iso(), "state": "failed", "error": error[:4000]})
        self.put(f"{FAILED}/{job_id}.json", json.dumps(failed, indent=2) + "\n", f"queue: failed {job_id}")
        self.gh.delete_file(f"{RUNNING}/{job_id}.json", f"queue: clear running {job_id}")
        self._finish_status(job_id, failed, "failed")
        return failed

    def requeue_job(self, job: Dict[str, Any], reason: str) -> Dict[str, Any]:
        """Return a job to pending. The next worker resumes it from the checkpoint."""
        job_id = job["id"]
        pending = dict(job)
        pending.pop("claim", None)
        pending["last_reason"] = reason
        pending["requeued_at"] = now_iso()
        self.put(f"{PENDING}/{job_id}.json", json.dumps(pending, indent=2) + "\n", f"queue: requeue {job_id} ({reason})")
        self.gh.delete_file(f"{RUNNING}/{job_id}.json", f"queue: release {job_id}")
        return pending

    def get_job_record(self, job_id: str) -> Optional[Dict[str, Any]]:
        for folder in (RUNNING, DONE, FAILED, PENDING):
            data = self.get_json(f"{folder}/{job_id}.json")
            if isinstance(data, dict) and data.get("id"):
                return data
        data = self.get_json(f"{JOBS}/{job_id}/job.json")
        return data if isinstance(data, dict) else None

    def save_status(self, job_id: str, status: Dict[str, Any]) -> None:
        self.put(f"{JOBS}/{job_id}/status.json", json.dumps(status, indent=2) + "\n", f"job: status {job_id}")

    def get_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        data = self.get_json(f"{JOBS}/{job_id}/status.json")
        return data if isinstance(data, dict) else None

    def save_checkpoint(self, job_id: str, data: Dict[str, Any]) -> None:
        self.put(f"{JOBS}/{job_id}/checkpoint.json", json.dumps(data, indent=2) + "\n", f"job: checkpoint {job_id}")

    def load_checkpoint(self, job_id: str) -> Dict[str, Any]:
        data = self.get_json(f"{JOBS}/{job_id}/checkpoint.json")
        return data if isinstance(data, dict) else {}

    def append_log(self, job_id: str, text: str, max_bytes: int = 80000) -> None:
        if not text:
            return
        path = f"{JOBS}/{job_id}/log.txt"
        found = self.gh.get_file(path)
        old = found["bytes"] if found else b""
        new = old + text.encode("utf-8")
        if len(new) > max_bytes:
            new = new[-max_bytes:]
        self.gh.put_file(path, new, f"job: log {job_id}", sha=found["sha"] if found else None)

    def read_log(self, job_id: str) -> str:
        return self.gh.get_text(f"{JOBS}/{job_id}/log.txt", "") or ""

    def enqueue_children(self, job: Dict[str, Any], event: str,
                         result: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Queue the on_success / on_failure chain of a finished job."""
        templates = job.get(event) or []
        children: List[Dict[str, Any]] = []
        depth = int(job.get("depth", 0))
        if depth >= MAX_CHAIN_DEPTH or not templates:
            return children
        result_text = ""
        if isinstance(result, dict):
            result_text = str(result.get("result_text") or "")[:MAX_RESULT_TEXT]
        mapping = {"job_id": job["id"], "parent_job": job["id"], "result_text": result_text}
        for template in templates:
            kind = template.get("kind")
            if not kind:
                continue
            params = _substitute(template.get("params") or {}, mapping)
            if kind == "render_fix" and isinstance(params, dict) and not params.get("failed_job"):
                params["failed_job"] = job["id"]
            child = self.enqueue(
                kind=kind, params=params, title=_substitute(template.get("title") or kind, mapping),
                on_success=template.get("on_success") or [], on_failure=template.get("on_failure") or [],
                parent=job["id"], depth=depth + 1, created_by=f"{event}:{job['id']}",
            )
            children.append(child)
        return children

    # -- files and skills ----------------------------------------------------
    def list_files(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for item in self.gh.list_dir(FILES):
            if item.get("type") == "file" and item.get("name") != ".gitkeep":
                out.append({"name": item["name"], "path": item["path"], "size": item.get("size", 0),
                            "sha": item.get("sha"), "backend": "repo"})
        for item in self.gh.list_dir(FILE_LINKS):
            if item.get("type") == "file" and item.get("name", "").endswith(".json"):
                data = self.get_json(item["path"])
                if isinstance(data, dict) and data.get("name"):
                    data.setdefault("backend", "release")
                    out.append(dict(data, path=item["path"]))
        out.sort(key=lambda f: f["name"].lower())
        return out

    def upload_file(self, name: str, data: Any, note: str = "") -> Dict[str, Any]:
        """Upload a context file. Small files go into files/; big ones go to Releases and are listed by a link file."""
        if isinstance(data, str):
            data = data.encode("utf-8")
        clean = safe_name(name)
        if len(data) <= self.artifacts.small_limit:
            self.put(f"{FILES}/{clean}", data, f"files: upload {clean}")
            return {"name": clean, "path": f"{FILES}/{clean}", "size": len(data), "backend": "repo"}
        entry = self.artifacts.put(f"{FILES}/{clean}", data, f"files: upload big file {clean}", asset_prefix="files")
        entry["name"] = clean
        if note:
            entry["note"] = note
        self.put(f"{FILE_LINKS}/{clean}.json", json.dumps(entry, indent=2) + "\n", f"files: link {clean}")
        return dict(entry, path=f"{FILE_LINKS}/{clean}.json")

    def download_file(self, name: str) -> bytes:
        clean = safe_name(name)
        link = self.get_json(f"{FILE_LINKS}/{clean}.json")
        if isinstance(link, dict):
            return self.artifacts.get(link)
        found = self.gh.get_file(f"{FILES}/{clean}")
        if found is None:
            raise GitHubError(404, f"file {clean} not found in files/")
        return found["bytes"]

    def delete_file(self, name: str) -> None:
        clean = safe_name(name)
        if not self.gh.delete_file(f"{FILE_LINKS}/{clean}.json", f"files: remove link {clean}"):
            self.gh.delete_file(f"{FILES}/{clean}", f"files: remove {clean}")

    def list_skills(self) -> List[Dict[str, Any]]:
        skills: List[Dict[str, Any]] = []
        for item in self.gh.list_dir(SKILLS):
            if item.get("type") != "dir":
                continue
            name = item["name"]
            files = self.gh.list_dir(f"{SKILLS}/{name}")
            md = next((f for f in files if f.get("name") == "SKILL.md"), None)
            meta: Dict[str, Any] = {}
            readme = ""
            if md:
                meta, body = parse_front_matter(self.gh.get_text(md["path"], "") or "")
                readme = body.strip()
            desc = str(meta.get("description") or (readme.splitlines()[0] if readme else ""))
            skills.append({"name": name, "description": desc, "meta": meta,
                           "files": [f["name"] for f in files if f.get("type") == "file"]})
        skills.sort(key=lambda s: s["name"])
        return skills

    def get_skill(self, name: str) -> Optional[Dict[str, Any]]:
        name = slug(name)
        files = [f for f in self.gh.list_dir(f"{SKILLS}/{name}") if f.get("type") == "file"]
        if not files:
            return None
        out_files: Dict[str, bytes] = {}
        for item in files:
            found = self.gh.get_file(item["path"])
            if found is not None:
                out_files[item["name"]] = found["bytes"]
        raw_md = out_files.get("SKILL.md", b"").decode("utf-8", errors="replace")
        meta, body = parse_front_matter(raw_md)
        desc = str(meta.get("description") or (body.strip().splitlines()[0] if body.strip() else ""))
        return {"name": name, "description": desc, "meta": meta, "readme": body.strip(), "files": out_files}

    # -- outputs ---------------------------------------------------------------
    def save_output(self, job_id: str, name: str, data: Any, note: str = "") -> Dict[str, Any]:
        if isinstance(data, str):
            data = data.encode("utf-8")
        rel = name.lstrip("/")
        entry = self.artifacts.put(f"{OUTPUTS}/{job_id}/{rel}", data, f"output: {job_id} {rel}",
                                   asset_prefix=f"outputs--{job_id}")
        entry["job_id"] = job_id
        entry["name"] = rel
        if note:
            entry["note"] = note
        self._add_to_manifest(job_id, entry)
        return entry

    def _add_to_manifest(self, job_id: str, entry: Dict[str, Any]) -> None:
        def _update(current: Any) -> Any:
            manifest = current if isinstance(current, dict) else {"job_id": job_id, "artifacts": []}
            artifacts = [a for a in manifest.get("artifacts", []) if a.get("name") != entry.get("name")]
            artifacts.append(entry)
            manifest["artifacts"] = artifacts
            manifest["updated_at"] = now_iso()
            return manifest

        self.gh.update_json(f"{OUTPUTS}/{job_id}/manifest.json", _update, f"output: manifest {job_id} {entry.get('name')}")

    def load_manifest(self, job_id: str) -> Dict[str, Any]:
        data = self.get_json(f"{OUTPUTS}/{job_id}/manifest.json")
        return data if isinstance(data, dict) else {"job_id": job_id, "artifacts": []}

    def list_outputs(self) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        seen = set()
        for item in self.gh.list_dir(OUTPUTS):
            if item.get("type") != "dir":
                continue
            manifest = self.load_manifest(item["name"])
            for art in manifest.get("artifacts", []):
                art.setdefault("job_id", item["name"])
                key = (art.get("backend"), art.get("path") or art.get("asset") or art.get("url"))
                if key not in seen:
                    seen.add(key)
                    entries.append(art)
        entries.sort(key=lambda e: (e.get("job_id") or "", e.get("name") or ""), reverse=True)
        return entries

    def endpoint_save(self, job_id: str, data: Dict[str, Any]) -> None:
        self.put(f"{ENDPOINTS}/{job_id}.json", json.dumps(data, indent=2) + "\n", f"endpoint: {job_id}")

    def endpoint_remove(self, job_id: str) -> None:
        self.gh.delete_file(f"{ENDPOINTS}/{job_id}.json", f"endpoint: remove {job_id}")
