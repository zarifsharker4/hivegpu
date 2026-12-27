"""Job kind API. A job kind is one function registered with @register_job."""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..session import SessionEnding, SessionGuard
from ..workspace import Workspace

REGISTRY: Dict[str, "JobKind"] = {}


class JobError(RuntimeError):
    """A job failed for a reason the user can act on."""


@dataclass
class JobKind:
    name: str
    description: str
    run: Callable[["JobContext"], Optional[Dict[str, Any]]]
    params_help: Dict[str, str] = field(default_factory=dict)
    needs_gpu: bool = True


def register_job(name: str, description: str = "", params_help: Optional[Dict[str, str]] = None,
                 needs_gpu: bool = True):
    def decorator(fn: Callable[["JobContext"], Optional[Dict[str, Any]]]):
        REGISTRY[name] = JobKind(name=name, description=description, run=fn,
                                 params_help=params_help or {}, needs_gpu=needs_gpu)
        return fn

    return decorator


class JobContext:
    """Everything a job kind can use: params, logging, checkpoints, outputs and session limits."""

    def __init__(self, ws: Workspace, job: Dict[str, Any], account: str, guard: SessionGuard,
                 work_root: Path, flush_interval: float = 45.0,
                 log: Optional[Callable[[str], None]] = None):
        self.ws = ws
        self.job = job
        self.job_id = job["id"]
        self.params: Dict[str, Any] = job.get("params") or {}
        self.account = account
        self.guard = guard
        self.flush_interval = max(5.0, float(flush_interval))
        self._print = log or (lambda line: print(line, flush=True))
        self.workdir = Path(work_root) / self.job_id
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.cp: Dict[str, Any] = ws.load_checkpoint(self.job_id) or {}
        self._log_lines: List[str] = []
        self._last_flush = 0.0
        self._progress = 0.0
        self._stage = "starting"
        self._last_status_save = 0.0
        self._last_log_save = 0.0

    # -- logging and progress ------------------------------------------------
    def log(self, message: str) -> None:
        line = f"[{self.account}] {time.strftime('%H:%M:%S')} {message}"
        self._print(line)
        self._log_lines.append(line)
        if len(self._log_lines) > 300:
            self.flush(force=False)

    def flush(self, force: bool = False) -> None:
        now = time.time()
        self._progress = min(max(float(self._progress), 0.0), 100.0)
        status = {
            "job_id": self.job_id, "kind": self.job.get("kind"), "title": self.job.get("title"),
            "account": self.account, "state": "running", "progress": round(self._progress, 1),
            "stage": self._stage,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "log_tail": "\n".join(self._log_lines[-8:]),
        }
        if force or now - self._last_status_save >= 15:
            try:
                self.ws.save_status(self.job_id, status)
                self.ws.touch_claim(self.job_id, self.account)
            except Exception as exc:
                self._print(f"[{self.account}] warning: status update failed: {exc}")
            self._last_status_save = now
        if self._log_lines and (force or now - self._last_log_save >= self.flush_interval):
            text = "\n".join(self._log_lines) + "\n"
            self._log_lines = []
            try:
                self.ws.append_log(self.job_id, text)
            except Exception as exc:
                self._print(f"[{self.account}] warning: log push failed: {exc}")
            self._last_log_save = now
        self._last_flush = now

    def tick(self, progress: Optional[float] = None, stage: Optional[str] = None) -> None:
        """Call often. Saves progress, pushes logs every interval, and raises SessionEnding when the session must stop."""
        if progress is not None:
            self._progress = float(progress)
        if stage:
            self._stage = stage
        if time.time() - self._last_flush >= self.flush_interval:
            self.flush(force=False)
        if self.guard.should_stop():
            raise SessionEnding(self.guard.reason())

    def check_stop(self) -> None:
        if self.guard.should_stop():
            raise SessionEnding(self.guard.reason())

    # -- checkpoints -----------------------------------------------------------
    def checkpoint(self, updates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if updates:
            self.cp.update(updates)
        self.cp["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.ws.save_checkpoint(self.job_id, self.cp)
        self.log("checkpoint saved")
        return self.cp

    def load_checkpoint(self) -> Dict[str, Any]:
        return self.cp

    # -- outputs ---------------------------------------------------------------
    def save_output(self, name: str, data: Any, note: str = "") -> Dict[str, Any]:
        entry = self.ws.save_output(self.job_id, name, data, note=note)
        self.log(f"output saved: {name} ({entry.get('backend')}, {entry.get('size', 0)} bytes)")
        return entry

    # -- workspace helpers -----------------------------------------------------
    def skill(self, name: str) -> Optional[Dict[str, Any]]:
        return self.ws.get_skill(name)

    def context_dir(self) -> Path:
        """Download small context files from files/ into the job work folder."""
        target = self.workdir / "context"
        target.mkdir(parents=True, exist_ok=True)
        for item in self.ws.list_files():
            name = item["name"]
            dest = target / name
            if dest.exists() or int(item.get("size") or 0) > 5 * 1024 * 1024:
                continue
            try:
                dest.write_bytes(self.ws.download_file(name))
            except Exception as exc:
                self.log(f"context file {name} skipped: {exc}")
        return target

    def run_command(self, cmd: List[Any], cwd: Optional[Path] = None, env: Optional[Dict[str, str]] = None,
                    check: bool = True, label: Optional[str] = None) -> int:
        """Run a command and stream its output into the job log. Stops the command when the session ends."""
        label = label or " ".join(str(c) for c in cmd[:2])
        full_env = os.environ.copy()
        if env:
            full_env.update(env)
        self.log(f"$ {label}")
        proc = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd or self.workdir), env=full_env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        tail: List[str] = []
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    tail.append(line)
                    tail = tail[-40:]
                    self.log(line[:1000])
                self.tick()
            code = proc.wait()
        except SessionEnding:
            self.log("session ending: stopping the running command")
            try:
                proc.terminate()
                proc.wait(timeout=20)
            except Exception:
                proc.kill()
            self.flush(force=True)
            raise
        if code != 0 and check:
            raise JobError(f"{label} failed with exit code {code}: " + " | ".join(tail[-5:]))
        return code
