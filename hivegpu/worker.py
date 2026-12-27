"""The HiveGPU worker: one process inside one Colab or Kaggle session."""
from __future__ import annotations

import os
import time
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

from .github import GitHub
from .jobs import JobContext, JobError, get_kind, load_jobs
from .session import SessionEnding, SessionGuard, register_colab_hook
from .workspace import Workspace, slug


def detect_gpu() -> str:
    try:
        import torch  # type: ignore
        if torch.cuda.is_available():
            return str(torch.cuda.get_device_name(0))
    except Exception:
        pass
    return os.environ.get("HIVE_GPU", "GPU not detected (install torch to see it)")


class Worker:
    """Claims jobs from the workspace queue and runs them in this session."""

    def __init__(self, gh: GitHub, account: str, provider: str = "colab", poll_interval: float = 12.0,
                 flush_interval: float = 45.0, session_minutes: Optional[float] = None,
                 stale_after: int = 900, once: bool = False, work_root: Optional[str] = None,
                 colab_hook: bool = False, workspace: Optional[Workspace] = None):
        self.gh = gh
        self.account = slug(account)
        self.provider = provider
        self.poll_interval = float(poll_interval)
        self.flush_interval = float(flush_interval)
        self.guard = SessionGuard(provider=provider, max_minutes=session_minutes)
        self.stale_after = int(stale_after)
        self.once = once
        self.work_root = Path(work_root or os.environ.get("HIVE_WORK_DIR") or (Path.home() / ".hivegpu" / "work"))
        self.ws = workspace or Workspace(gh)
        self.gpu = detect_gpu()
        self.stop_requested = False
        if colab_hook:
            ok = register_colab_hook(self.guard)
            self.say("Colab warning hook registered." if ok else "Colab warning hook is not available; time budget only.")

    def say(self, message: str) -> None:
        print(f"[hivegpu {self.account}] {message}", flush=True)

    def beat(self, status: str, job_id: Optional[str] = None, progress: Optional[float] = None,
             stage: Optional[str] = None) -> None:
        try:
            self.ws.heartbeat(self.account, self.provider, status, job_id=job_id, progress=progress,
                              stage=stage, gpu=self.gpu)
        except Exception as exc:
            self.say(f"heartbeat failed: {exc}")

    def run_forever(self) -> None:
        load_jobs()
        self.ws.register_account(self.account, self.provider)
        self.say(f"connected to {self.ws.full_name} as {self.account} ({self.provider})")
        self.say(self.guard.describe())
        self.say(f"GPU: {self.gpu}")
        self.say(f"checkpoints: every {self.flush_interval:.0f}s and after every chunk; poll: every {self.poll_interval:.0f}s")
        while not self.stop_requested:
            if self.guard.should_stop():
                self.say(f"session ending ({self.guard.reason()}); worker stops here.")
                break
            self.beat("idle")
            job = None
            try:
                job = self.ws.claim(self.account, stale_after=self.stale_after)
            except Exception as exc:
                self.say(f"claim failed: {exc}")
            if job is None:
                if self.once:
                    break
                self.sleep(self.poll_interval)
                continue
            if job.get("_resumed"):
                self.say(f"took over a stale job: {job['id']} ({job.get('kind')})")
            else:
                self.say(f"picked job {job['id']} ({job.get('kind')}): {job.get('title')}")
            self.run_job(job)
            if self.once:
                break
        self.beat("offline")

    def sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self.stop_requested:
            time.sleep(min(1.0, max(0.0, end - time.time())))

    def run_job(self, job: Dict[str, Any]) -> None:
        job_id = job["id"]
        kind_name = job.get("kind", "")
        kind = get_kind(kind_name)
        self.beat("busy", job_id=job_id, progress=0, stage="starting")
        if kind is None:
            error = f"unknown job kind '{kind_name}'. Known kinds: {', '.join(sorted(load_jobs().keys()))}"
            self.ws.fail_job(job, error)
            self.ws.enqueue_children(job, "on_failure", {"error": error, "result_text": error})
            self.say("failed: " + error)
            return
        ctx = JobContext(self.ws, job, self.account, self.guard, self.work_root,
                         flush_interval=self.flush_interval, log=self.say)
        try:
            ctx.tick(progress=1, stage="starting")
            ctx.log(f"job {job_id} ({kind_name}) starting on {self.account} [{self.gpu}]")
            result = kind.run(ctx) or {}
            ctx.tick(progress=100, stage="finishing")
            ctx.flush(force=True)
            done = self.ws.complete_job(job, result)
            children = self.ws.enqueue_children(done, "on_success", result)
            if children:
                self.say("queued next jobs: " + ", ".join(f"{c['kind']}({c['id']})" for c in children))
            self.say(f"done: {job_id}")
        except SessionEnding as exc:
            ctx.log(f"session ending: {exc}. Saving and returning the job to the queue.")
            ctx.flush(force=True)
            try:
                self.ws.requeue_job(job, f"session ending on {self.account}: {exc}")
                self.say(f"returned {job_id} to the queue; another account resumes from the checkpoint.")
            except Exception as requeue_exc:
                self.say(f"could not requeue {job_id}: {requeue_exc}")
        except JobError as exc:
            self.handle_failure(ctx, job, str(exc))
        except Exception as exc:
            ctx.log("error: " + repr(exc))
            ctx.log(traceback.format_exc())
            self.handle_failure(ctx, job, f"{type(exc).__name__}: {exc}")
        finally:
            self.beat("busy" if self.guard.should_stop() else "idle", job_id=None)

    def handle_failure(self, ctx: JobContext, job: Dict[str, Any], error: str) -> None:
        ctx.log("job failed: " + error)
        try:
            ctx.flush(force=True)
            failed = self.ws.fail_job(job, error)
            children = self.ws.enqueue_children(failed, "on_failure", {"error": error, "result_text": error})
            if children:
                self.say("queued recovery jobs: " + ", ".join(f"{c['kind']}({c['id']})" for c in children))
        except Exception as exc:
            ctx.log(f"could not record failure: {exc}")
        self.say(f"failed: {job['id']}: {error}")


def run_worker(args: Any) -> None:
    from .cli import make_github

    load_jobs()
    gh = make_github(args)
    worker = Worker(
        gh, account=args.account, provider=args.provider, poll_interval=args.poll,
        flush_interval=args.checkpoint_interval, session_minutes=args.session_minutes,
        stale_after=args.stale_after, once=args.once, work_root=args.work_dir, colab_hook=args.colab_hook,
    )
    worker.run_forever()
