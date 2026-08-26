"""FB Add Asynchronous Job Manager and Serial Worker Pool."""
import asyncio
import secrets
import time
from dataclasses import dataclass, field
from typing import Callable, Coroutine, Dict, List, Optional, Set, Tuple, Any

from automation.fb_add import FBAddResult, execute_fb_add, fb_add_browser_session
from automation.instagram import generate_totp_code, normalize_totp_secret
from bot.config import config
from bot.permissions import is_ultimate_user
from utils.logger import log_event


@dataclass
class FBAddJob:
    """Represents a single FB Add task."""
    job_id: str
    user_id: int
    chat_id: int
    username: str
    password: Optional[str] = field(default=None, repr=False)
    totp_secret: Optional[str] = field(default=None, repr=False)
    status: str = "QUEUED"  # QUEUED, RUNNING, SUCCESS, FAILED, MISSING_POPUP, CANCELLED
    step_detail: str = "Waiting in queue"
    position: int = 1
    result: Optional[FBAddResult] = None
    screenshot: Optional[bytes] = field(default=None, repr=False)
    created_at: float = field(default_factory=time.time)
    callback: Optional[Callable[["FBAddJob"], Coroutine[Any, Any, None]]] = field(default=None, repr=False)

    def discard_credentials(self):
        """Immediately purge credentials from memory."""
        self.password = None
        self.totp_secret = None


class FBAddJobManager:
    """
    Coordinates serial execution for FB Add tasks.
    Uses exactly 1 worker, 1 serial queue, and an independent lock.
    """

    def __init__(self):
        self.active_jobs: Dict[str, FBAddJob] = {}  # job_id -> FBAddJob
        self.running_usernames: Set[str] = set()  # lowercase usernames in queue/running
        self._queue: Optional[asyncio.Queue[FBAddJob]] = None
        self._queued_list: List[FBAddJob] = []
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._lock: Optional[asyncio.Lock] = None
        self._semaphore: Optional[asyncio.Semaphore] = None

    def _ensure_primitives(self):
        """Ensure asyncio primitives are created on active event loop."""
        if self._queue is None:
            self._queue = asyncio.Queue()
        if self._lock is None:
            self._lock = asyncio.Lock()
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(1)

    def initialize(self):
        """Initialize FB Add worker on the active running event loop."""
        if self._running:
            return
        self._running = True
        self._ensure_primitives()
        self._worker_task = asyncio.create_task(self._worker_loop(), name="fb-add-serial-worker")
        log_event("info", "FBAddJobManager initialized with 1 serial worker.")

    async def shutdown(self):
        """Cleanly terminate FB Add worker and browser."""
        self._running = False
        for job in list(self.active_jobs.values()):
            job.discard_credentials()

        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except (asyncio.CancelledError, Exception):
                pass
            self._worker_task = None

        await fb_add_browser_session.close()
        log_event("info", "FBAddJobManager shut down cleanly.")

    def _generate_job_id(self) -> str:
        """Generate a clean 6-character hex Job ID (e.g. F82A1B)."""
        return secrets.token_hex(3).upper()

    def _update_queue_positions(self):
        """Update 1-based queue positions for queued jobs."""
        for index, job in enumerate(self._queued_list, start=1):
            job.position = index

    async def submit_job(
        self,
        user_id: int,
        chat_id: int,
        username: str,
        password: str,
        totp_secret: Optional[str] = None,
        callback: Optional[Callable[[FBAddJob], Coroutine[Any, Any, None]]] = None,
    ) -> Tuple[Optional[FBAddJob], str]:
        """
        Validate, create, and enqueue a new FB Add job.
        Returns (job, result_code):
          result_code: "STARTED", "QUEUED", "DUPLICATE", "INVALID_TOTP", "UNAUTHORIZED"
        """
        # Role check: Ultimate or Admin only
        if not is_ultimate_user(user_id):
            return None, "UNAUTHORIZED"

        clean_user = username.strip().lstrip("@").lower()

        # Validate TOTP format if provided
        clean_totp = normalize_totp_secret(totp_secret) if totp_secret else None
        if clean_totp:
            try:
                generate_totp_code(clean_totp)
            except Exception:
                return None, "INVALID_TOTP"

        self._ensure_primitives()
        async with self._lock:
            if clean_user in self.running_usernames:
                return None, "DUPLICATE"

            job_id = self._generate_job_id()
            job = FBAddJob(
                job_id=job_id,
                user_id=user_id,
                chat_id=chat_id,
                username=clean_user,
                password=password,
                totp_secret=clean_totp,
                status="QUEUED",
                callback=callback,
            )

            self.active_jobs[job_id] = job
            self.running_usernames.add(clean_user)
            self._queued_list.append(job)
            self._update_queue_positions()
            await self._queue.put(job)

            log_event("info", f"FB Add Job #{job_id} for @{clean_user} submitted. Queue pos: {job.position}")

            if len(self.active_jobs) <= 1:
                return job, "STARTED"
            return job, "QUEUED"

    async def cancel_job(self, user_id: int, job_id: Optional[str] = None) -> List[str]:
        """Cancel active/queued FB Add jobs for a user."""
        cancelled_ids: List[str] = []
        self._ensure_primitives()
        async with self._lock:
            target_jobs = [
                j for j in self.active_jobs.values()
                if j.user_id == user_id and (job_id is None or j.job_id.upper() == job_id.upper())
            ]

        for job in target_jobs:
            if job.status == "QUEUED":
                job.status = "CANCELLED"
                job.discard_credentials()
                if job in self._queued_list:
                    self._queued_list.remove(job)
                self._update_queue_positions()
                self._cleanup_job_tracking(job)
                cancelled_ids.append(job.job_id)
                if job.callback:
                    try:
                        await job.callback(job)
                    except Exception:
                        pass
            elif job.status == "RUNNING":
                job.status = "CANCELLED"
                cancelled_ids.append(job.job_id)

        return cancelled_ids

    def _cleanup_job_tracking(self, job: FBAddJob):
        """Remove job from active lists."""
        if job.username in self.running_usernames:
            self.running_usernames.discard(job.username)
        if job.job_id in self.active_jobs:
            del self.active_jobs[job.job_id]

    async def _worker_loop(self):
        """Serial worker processing 1 FB Add job at a time."""
        log_event("info", "FB Add serial worker loop started.")
        while self._running:
            try:
                job = await self._queue.get()
            except asyncio.CancelledError:
                break

            if job.status == "CANCELLED":
                self._queue.task_done()
                continue

            async with self._semaphore:
                async with self._lock:
                    if job in self._queued_list:
                        self._queued_list.remove(job)
                    self._update_queue_positions()
                    job.status = "RUNNING"
                    job.step_detail = "Executing FB Add automation..."

                log_event("info", f"FB Add worker processing job #{job.job_id} for @{job.username}.")
                await self._execute_job(job)

                async with self._lock:
                    self._cleanup_job_tracking(job)

                self._queue.task_done()

    async def _execute_job(self, job: FBAddJob):
        """Execute FB Add task with credential cleanup and callback."""
        try:
            if not job.password:
                raise RuntimeError("Credentials were no longer in memory.")

            result = await execute_fb_add(
                job_id=job.job_id,
                username=job.username,
                password=job.password,
                totp_secret=job.totp_secret,
            )
            job.result = result
            job.status = result.status
            job.screenshot = result.screenshot

        except asyncio.CancelledError:
            job.status = "CANCELLED"
            log_event("info", f"FB Add job #{job.job_id} was cancelled.")
        except Exception as exc:
            job.status = "FAILED"
            job.result = FBAddResult(
                success=False,
                status="FAILED",
                reason=str(exc),
                username=job.username,
                job_id=job.job_id,
            )
            log_event("error", f"FB Add job #{job.job_id} error: {exc}")
        finally:
            # Deliver result to Telegram
            if job.callback:
                try:
                    await job.callback(job)
                except Exception as cb_err:
                    log_event("error", f"FB Add callback error for job #{job.job_id}: {cb_err}")

            # Discard credentials and screenshot
            job.discard_credentials()
            job.screenshot = None


# Global singleton instance
fb_add_manager = FBAddJobManager()
