"""Two-worker batch queue for isolated Instagram automation runs."""
import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from automation.engine import AutomationEngine
from automation.instagram import InstagramCredentials
from automation.states import AutomationState
from browser.session import BrowserSession
from utils.logger import log_event


MAX_BATCH_ACCOUNTS = 5
MAX_PARALLEL_ACCOUNTS = 2


@dataclass(repr=False)
class BatchJob:
    job_id: int
    username: str
    credentials: Optional[InstagramCredentials]
    status: str = "QUEUED"
    engine: Optional[AutomationEngine] = None
    session: Optional[BrowserSession] = None
    error: Optional[str] = None
    state_listener: Optional[Callable[[dict], None]] = field(default=None, repr=False)

    def discard_credentials(self):
        if self.credentials:
            self.credentials.password = ""
            self.credentials.totp_secret = None
        self.credentials = None

    def to_dict(self) -> dict:
        engine_status = self.engine.get_status() if self.engine else None
        return {
            "job_id": self.job_id,
            "username": self.username,
            "status": self.status,
            "state": engine_status["state"] if engine_status else self.status,
            "step_detail": engine_status["step_detail"] if engine_status else "Waiting for an available slot",
            "ad_account_name": engine_status.get("ad_account_name") if engine_status else None,
            "created_account": engine_status.get("created_account") if engine_status else None,
            "error": self.error or (engine_status.get("last_error") if engine_status else None),
        }


class BatchAutomationManager:
    """Queue up to five accounts and execute no more than two concurrently."""

    def __init__(self):
        self.jobs: List[BatchJob] = []
        self.is_running = False
        self.dry_run = False
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._listeners: List[Callable[[dict], None]] = []
        self._profiles_root = Path(__file__).resolve().parent.parent / "data" / "batch-profiles"

    def add_listener(self, listener: Callable[[dict], None]):
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[dict], None]):
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _notify(self):
        status = self.get_status()
        for listener in list(self._listeners):
            try:
                listener(status)
            except Exception:
                pass

    def get_status(self) -> dict:
        counts = {name: 0 for name in ("QUEUED", "RUNNING", "SUCCESS", "FAILED", "CANCELLED")}
        for job in self.jobs:
            counts[job.status] = counts.get(job.status, 0) + 1
        finished = counts["SUCCESS"] + counts["FAILED"] + counts["CANCELLED"]
        return {
            "is_running": self.is_running,
            "dry_run": self.dry_run,
            "max_parallel": MAX_PARALLEL_ACCOUNTS,
            "max_accounts": MAX_BATCH_ACCOUNTS,
            "total": len(self.jobs),
            "finished": finished,
            "counts": counts,
            "jobs": [job.to_dict() for job in self.jobs],
        }

    async def start(self, credentials: List[InstagramCredentials], dry_run: bool = False):
        if self.is_running:
            raise RuntimeError("A batch is already running.")
        if not 1 <= len(credentials) <= MAX_BATCH_ACCOUNTS:
            raise ValueError(f"Enter between 1 and {MAX_BATCH_ACCOUNTS} Instagram accounts.")

        normalized = [item.normalized() for item in credentials]
        usernames = [item.username.lower() for item in normalized]
        if len(set(usernames)) != len(usernames):
            raise ValueError("Each Instagram username can appear only once in a batch.")
        self.jobs = [
            BatchJob(job_id=index, username=item.username, credentials=item)
            for index, item in enumerate(normalized, start=1)
        ]
        self.dry_run = dry_run
        self.is_running = True
        self._stop_event.clear()
        self._notify()
        self._task = asyncio.create_task(self._run_batch())

    async def _run_batch(self):
        try:
            # Process fixed waves of two. The next pair starts only after both
            # accounts in the current pair have finished.
            for start_index in range(0, len(self.jobs), MAX_PARALLEL_ACCOUNTS):
                if self._stop_event.is_set():
                    break
                pair = self.jobs[start_index : start_index + MAX_PARALLEL_ACCOUNTS]
                await asyncio.gather(*(self._run_job(job) for job in pair))
        except asyncio.CancelledError:
            pass
        finally:
            for job in self.jobs:
                if job.status == "QUEUED":
                    job.status = "CANCELLED"
                    job.discard_credentials()
            self.is_running = False
            self._notify()

    async def _run_job(self, job: BatchJob):
        if self._stop_event.is_set():
            job.status = "CANCELLED"
            job.discard_credentials()
            self._notify()
            return

        profile_dir = self._profiles_root / f"account-{job.job_id}"
        job.session = BrowserSession(user_data_dir=profile_dir)
        job.engine = AutomationEngine(
            browser_session_instance=job.session,
            persist_state=False,
        )
        job.state_listener = lambda _status: self._notify()
        job.engine.add_state_listener(job.state_listener)
        job.status = "RUNNING"
        self._notify()
        log_event(
            "info",
            f"Batch account {job.job_id}/{len(self.jobs)} started for @{job.username}.",
            step="BATCH",
        )

        try:
            credentials = job.credentials
            if credentials is None:
                raise RuntimeError("Queued credentials are no longer available.")
            await job.engine.start(dry_run=self.dry_run, credentials=credentials)
            job.discard_credentials()
            await job.engine.wait()
            if job.engine.state == AutomationState.DONE:
                job.status = "SUCCESS"
            else:
                job.status = "FAILED"
                job.error = job.engine.last_error or job.engine.step_detail
        except asyncio.CancelledError:
            job.status = "CANCELLED"
            raise
        except Exception as exc:
            job.status = "FAILED"
            job.error = str(exc)
            log_event("error", f"Batch account @{job.username} failed: {exc}", step="BATCH")
        finally:
            job.discard_credentials()
            if job.engine and job.state_listener:
                job.engine.remove_state_listener(job.state_listener)
            if job.session and job.status in ("SUCCESS", "CANCELLED"):
                await job.session.close()
            elif job.session:
                log_event(
                    "warning",
                    f"Batch account @{job.username} did not reach strict Meta "
                    "success; browser left open for inspection.",
                    step="BATCH",
                )
            self._notify()

    async def stop(self):
        if not self.is_running:
            return
        self._stop_event.set()
        running_engines = [job.engine for job in self.jobs if job.engine and job.engine.is_running]
        if running_engines:
            await asyncio.gather(*(engine.stop() for engine in running_engines), return_exceptions=True)
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.is_running = False
        self._notify()


batch_manager = BatchAutomationManager()
