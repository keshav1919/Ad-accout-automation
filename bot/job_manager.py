"""Asynchronous Job Manager and Worker Pool for Telegram Automation."""
import asyncio
import os
import secrets
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Coroutine, Dict, List, Optional, Set, Tuple, Any

from automation.engine import AutomationEngine
from automation.instagram import InstagramCredentials, generate_totp_code, normalize_totp_secret
from automation.states import AutomationState
from browser.session import BrowserSession
from bot.config import config
from bot.permissions import (
    can_user_queue,
    can_user_run_automation,
    get_user_max_parallel_jobs,
    is_owner,
    is_pro_user,
    is_ultimate_user,
)
from database.user_service import get_existing_ad_account_for_instagram_user
from utils.logger import log_event
from utils.screenshots import capture_billing_details_screenshot


@dataclass
class Job:
    """Represents a single automated ad account creation task."""
    job_id: str
    user_id: int
    chat_id: int
    username: str
    credentials: Optional[InstagramCredentials]
    password_backup: Optional[str] = field(default=None, repr=False)
    totp_secret_backup: Optional[str] = field(default=None, repr=False)
    status: str = "QUEUED"  # QUEUED, RUNNING, SUCCESS, FAILED, CANCELLED, VERIFICATION_REQUIRED
    step_detail: str = "Waiting in queue"
    position: int = 1
    engine: Optional[AutomationEngine] = None
    session: Optional[BrowserSession] = None
    created_account: Optional[Dict[str, Any]] = None
    error_category: Optional[str] = None
    ultimate_evidence: bool = False
    billing_screenshot_attempted: bool = False
    billing_screenshot: Optional[bytes] = field(default=None, repr=False)
    created_at: float = field(default_factory=time.time)
    callback: Optional[Callable[["Job"], Coroutine[Any, Any, None]]] = field(default=None, repr=False)

    def discard_credentials(self):
        """Immediately purge credentials from memory."""
        if self.credentials:
            self.credentials.password = ""
            self.credentials.totp_secret = None
        self.credentials = None
        self.password_backup = None
        self.totp_secret_backup = None


def classify_error(error_msg: str) -> str:
    """Map raw exception text into safe, user-readable failure categories."""
    msg = (error_msg or "").lower()
    if "checkpoint" in msg or "captcha" in msg or "identity check" in msg or "verification required" in msg:
        return "Additional verification required"
    if "timeout" in msg or "timed out" in msg:
        return "Automation timed out"
    if "target closed" in msg or "browser closed" in msg or "crashed" in msg or "disconnected" in msg:
        return "Browser crashed"
    if "2fa" in msg or "authenticator" in msg or "totp" in msg or "wrong code" in msg or "invalid code" in msg:
        return "Invalid 2FA"
    if "incorrect" in msg or "password" in msg or "username" in msg or "credential" in msg:
        return "Invalid credentials"
    if "login" in msg:
        return "Login failed"
    if "meta business suite" in msg or "open meta" in msg:
        return "Meta Business Suite unavailable"
    if (
        "ad account" in msg
        or "details dialog" in msg
        or "usage" in msg
        or "confirm" in msg
        or "terms" in msg
    ):
        return "Ad Account creation failed"
    return "Unknown automation error"


class JobManager:
    """Coordinates global concurrency, user quotas, queueing, and worker tasks."""

    def __init__(self):
        self.active_jobs: Dict[str, Job] = {}  # job_id -> Job
        self.running_usernames: Set[str] = set()  # lowercase usernames currently queued/running
        self.user_active_counts: Dict[int, int] = {}  # user_id -> count of running jobs
        self._queue: Optional[asyncio.Queue[Job]] = None
        self._queued_list: List[Job] = []
        self._workers: List[asyncio.Task] = []
        self._running = False
        self._global_semaphore: Optional[asyncio.Semaphore] = None
        self._lock: Optional[asyncio.Lock] = None
        self._inspection_sessions: Dict[str, Tuple[BrowserSession, Path]] = {}
        self._start_time = time.time()

    def _ensure_primitives(self):
        """Ensure asyncio primitives are created on the active event loop."""
        if self._queue is None:
            self._queue = asyncio.Queue()
        if self._lock is None:
            self._lock = asyncio.Lock()
        if self._global_semaphore is None:
            self._global_semaphore = asyncio.Semaphore(config.GLOBAL_MAX_PARALLEL_JOBS)

    def initialize(self):
        """Initialize worker tasks and semaphores on the active running event loop."""
        if self._running:
            return
        self._running = True
        self._ensure_primitives()
        self._start_time = time.time()
        for i in range(config.GLOBAL_MAX_PARALLEL_JOBS):
            task = asyncio.create_task(self._worker_loop(i + 1), name=f"bot-worker-{i+1}")
            self._workers.append(task)
        log_event("info", f"JobManager initialized with {config.GLOBAL_MAX_PARALLEL_JOBS} workers.")

    async def shutdown(self):
        """Cleanly terminate all workers and running jobs."""
        self._running = False
        for job in list(self.active_jobs.values()):
            if job.engine and job.engine.is_running:
                await job.engine.stop()
            job.discard_credentials()
            if job.session:
                await job.session.close()

        for session, _profile_dir in self._inspection_sessions.values():
            try:
                await session.close()
            except Exception:
                pass
        self._inspection_sessions.clear()

        for worker in self._workers:
            worker.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        log_event("info", "JobManager shut down cleanly.")

    def _generate_job_id(self) -> str:
        """Generate a clean 6-character hex Job ID (e.g. A82F31)."""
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
        callback: Optional[Callable[[Job], Coroutine[Any, Any, None]]] = None,
    ) -> Tuple[Optional[Job], str]:
        """
        Validate, create, and enqueue a new automation job.
        Returns (job, result_code):
          result_code: "STARTED", "QUEUED", "DUPLICATE", "USER_LIMIT", "INVALID_TOTP"
        """
        clean_user = username.strip().lstrip("@").lower()
        allow_queue = can_user_queue(user_id)
        max_user_jobs = get_user_max_parallel_jobs(user_id)

        # Check user eligibility (Plan or Free Trial)
        can_run, reason_code = can_user_run_automation(user_id)
        if not can_run:
            return None, reason_code

        # Validate TOTP format if provided
        clean_totp = normalize_totp_secret(totp_secret) if totp_secret else None
        if clean_totp:
            try:
                generate_totp_code(clean_totp)
            except Exception:
                return None, "INVALID_TOTP"

        # Ordinary users may not process an Instagram account twice. The
        # configured owner/admin can intentionally rerun previously used
        # accounts, while the active-job duplicate guard below still applies.
        if (
            not is_owner(user_id)
            and get_existing_ad_account_for_instagram_user(clean_user)
        ):
            return None, "ALREADY_CREATED"

        self._ensure_primitives()
        async with self._lock:
            # 1. Duplicate check (currently queued or running)
            if clean_user in self.running_usernames:
                return None, "DUPLICATE"

            # 2. Per-user concurrency & queue limits
            current_running_count = self.user_active_counts.get(user_id, 0)
            current_queued_count = sum(1 for j in self._queued_list if j.user_id == user_id)
            total_active_for_user = current_running_count + current_queued_count

            # If user tier does not permit queuing (e.g. Pro tier: 1 task at a time)
            if not allow_queue and total_active_for_user >= max_user_jobs:
                if is_pro_user(user_id):
                    return None, "PRO_NO_QUEUE"
                return None, "USER_LIMIT"

            # 3. Create job
            job_id = self._generate_job_id()
            creds = InstagramCredentials(
                username=clean_user,
                password=password,
                totp_secret=clean_totp,
            )
            job = Job(
                job_id=job_id,
                user_id=user_id,
                chat_id=chat_id,
                username=clean_user,
                credentials=creds,
                password_backup=password if config.RETURN_CREDENTIALS_IN_SUCCESS else None,
                totp_secret_backup=clean_totp if config.RETURN_CREDENTIALS_IN_SUCCESS else None,
                status="QUEUED",
                callback=callback,
                ultimate_evidence=is_ultimate_user(user_id),
            )

            self.active_jobs[job_id] = job
            self.running_usernames.add(clean_user)
            self._queued_list.append(job)
            self._update_queue_positions()
            await self._queue.put(job)

            log_event("info", f"Job #{job_id} for @{clean_user} submitted by user {user_id}. Queue pos: {job.position}")

            # Check if it can run immediately or is queued
            if len(self.active_jobs) <= config.GLOBAL_MAX_PARALLEL_JOBS:
                return job, "STARTED"
            return job, "QUEUED"

    async def cancel_job(self, user_id: int, job_id: Optional[str] = None) -> List[str]:
        """Cancel specific or all active/queued jobs for a user."""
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
            elif job.status == "RUNNING" and job.engine:
                job.status = "CANCELLED"
                await job.engine.stop()
                cancelled_ids.append(job.job_id)

        return cancelled_ids

    def _cleanup_job_tracking(self, job: Job):
        """Remove job from active lists and decrement user count."""
        if job.username in self.running_usernames:
            self.running_usernames.discard(job.username)
        if job.job_id in self.active_jobs:
            del self.active_jobs[job.job_id]
        if job.user_id in self.user_active_counts:
            self.user_active_counts[job.user_id] = max(0, self.user_active_counts[job.user_id] - 1)
            if self.user_active_counts[job.user_id] == 0:
                del self.user_active_counts[job.user_id]

    def get_user_jobs(self, user_id: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Return running and queued jobs for a specific user."""
        running = []
        queued = []
        for job in list(self.active_jobs.values()):
            if job.user_id == user_id:
                info = {
                    "job_id": job.job_id,
                    "username": job.username,
                    "step_detail": job.step_detail,
                    "position": job.position,
                }
                if job.status == "RUNNING":
                    running.append(info)
                elif job.status == "QUEUED":
                    queued.append(info)
        return running, queued

    def get_system_stats(self) -> Dict[str, Any]:
        """Return safe server diagnostics for /server command."""
        import psutil
        process = psutil.Process(os.getpid())
        ram_mb = process.memory_info().rss / (1024 * 1024)
        cpu_percent = psutil.cpu_percent(interval=None)
        uptime_seconds = int(time.time() - self._start_time)
        hours, rem = divmod(uptime_seconds, 3600)
        minutes, seconds = divmod(rem, 60)
        uptime_str = f"{hours}h {minutes}m {seconds}s"

        running_count = sum(1 for j in self.active_jobs.values() if j.status == "RUNNING")
        queued_count = sum(1 for j in self.active_jobs.values() if j.status == "QUEUED")

        return {
            "running_count": running_count,
            "queued_count": queued_count,
            "global_limit": config.GLOBAL_MAX_PARALLEL_JOBS,
            "ram_mb": ram_mb,
            "cpu_percent": cpu_percent,
            "uptime_str": uptime_str,
        }

    async def _worker_loop(self, worker_id: int):
        """Worker task processing jobs from the queue."""
        log_event("info", f"Worker {worker_id} started.")
        while self._running:
            try:
                job = await self._queue.get()
            except asyncio.CancelledError:
                break

            if job.status == "CANCELLED":
                self._queue.task_done()
                continue

            async with self._global_semaphore:
                async with self._lock:
                    if job in self._queued_list:
                        self._queued_list.remove(job)
                    self._update_queue_positions()
                    job.status = "RUNNING"
                    job.step_detail = "Initializing browser..."
                    self.user_active_counts[job.user_id] = self.user_active_counts.get(job.user_id, 0) + 1

                log_event("info", f"Worker {worker_id} running job #{job.job_id} for @{job.username}.")
                await self._execute_job(job)

                async with self._lock:
                    self._cleanup_job_tracking(job)

                self._queue.task_done()

    async def _execute_job(self, job: Job):
        """Execute one isolated automation job with timeout and full cleanup."""
        profile_dir = config.PROFILES_DIR / f"job-{job.job_id}"
        profile_dir.mkdir(parents=True, exist_ok=True)

        job.session = BrowserSession(user_data_dir=profile_dir)
        job.engine = AutomationEngine(
            browser_session_instance=job.session,
            persist_state=False,
            stop_on_manual_action=True,
            defer_browser_cleanup=job.ultimate_evidence,
        )

        def on_engine_state(state_dict: dict):
            job.step_detail = state_dict.get("step_detail") or state_dict.get("description") or "Running"

        job.engine.add_state_listener(on_engine_state)

        try:
            creds = job.credentials
            if not creds:
                raise RuntimeError("Credentials were no longer in memory.")

            # Run with configurable timeout
            await asyncio.wait_for(
                self._run_engine(job.engine, creds),
                timeout=config.JOB_TIMEOUT_SECONDS,
            )

            if job.engine.state == AutomationState.DONE:
                job.status = "SUCCESS"
                job.created_account = job.engine.created_account_data or {}
                log_event("info", f"Job #{job.job_id} for @{job.username} completed successfully.")
            elif job.engine.state == AutomationState.MANUAL_ACTION_REQUIRED:
                job.status = "VERIFICATION_REQUIRED"
                job.error_category = "Additional verification required"
                log_event("warning", f"Job #{job.job_id} requires manual verification.")
            else:
                job.status = "FAILED"
                raw_err = job.engine.last_error or job.engine.step_detail
                job.error_category = classify_error(raw_err)
                log_event("error", f"Job #{job.job_id} failed: {raw_err}")

        except asyncio.TimeoutError:
            job.status = "FAILED"
            job.error_category = "Automation timed out"
            log_event("error", f"Job #{job.job_id} timed out after {config.JOB_TIMEOUT_SECONDS}s.")
        except asyncio.CancelledError:
            job.status = "CANCELLED"
            job.error_category = "Automation cancelled"
            log_event("info", f"Job #{job.job_id} was cancelled.")
        except PermissionError as perm_err:
            job.status = "VERIFICATION_REQUIRED"
            job.error_category = "Additional verification required"
            log_event("warning", f"Job #{job.job_id} security challenge: {perm_err}")
        except Exception as exc:
            job.status = "FAILED"
            job.error_category = classify_error(str(exc))
            log_event("error", f"Job #{job.job_id} unhandled error: {exc}")
        finally:
            if job.engine:
                job.engine.remove_state_listener(on_engine_state)

            creation_result_for_ultimate = bool(
                job.ultimate_evidence
                and job.status in {"SUCCESS", "FAILED"}
                and job.engine
                and getattr(job.engine, "ad_account_creation_attempted", False)
                and not getattr(job.engine, "dry_run", False)
            )
            meta_login_or_earlier_failed = bool(
                job.status in {"FAILED", "VERIFICATION_REQUIRED"}
                and job.engine
                and not getattr(job.engine, "ad_account_creation_attempted", False)
            )
            instagram_login_failed = bool(
                job.status in {"FAILED", "VERIFICATION_REQUIRED"}
                and job.engine
                and not getattr(job.engine, "instagram_logged_in", False)
            )

            # For Ultimate users only, collect billing evidence for either
            # outcome once the run reached the ad-account creation stage.
            if job.session and creation_result_for_ultimate:
                job.billing_screenshot_attempted = True
                try:
                    evidence_page = await job.session.get_or_create_page()
                    job.billing_screenshot = await capture_billing_details_screenshot(evidence_page)
                except Exception as evidence_exc:
                    log_event(
                        "error",
                        f"Job #{job.job_id} billing evidence failed: {evidence_exc}",
                        step="BILLING_EVIDENCE",
                    )

            # A run that never completed Instagram login or failed/stuck at Meta login
            # has no useful browser state to inspect. Close it immediately so it cannot remain open
            # while the terminal notification is being sent.
            browser_closed = False
            if job.session and (instagram_login_failed or meta_login_or_earlier_failed):
                try:
                    await job.session.close()
                    browser_closed = True
                    log_event(
                        "info",
                        f"Job #{job.job_id} browser closed after unsuccessful login/setup.",
                        step="CHECK_INSTAGRAM",
                    )
                except Exception as cleanup_exc:
                    log_event(
                        "error",
                        f"Job #{job.job_id} login-failure browser close failed: {cleanup_exc}",
                        step="CHECK_INSTAGRAM",
                    )

            # Notify Telegram while the browser is still available. The
            # Ultimate screenshot is delivered by this callback before close.
            if job.callback:
                try:
                    await job.callback(job)
                except Exception as cb_err:
                    log_event("error", f"Callback error for job #{job.job_id}: {cb_err}")

            # A successful run closes after its notification. Ultimate creation
            # failures close after evidence delivery. Instagram-login and Meta-login failures
            # have already closed immediately above. Other earlier failures
            # retain the existing inspection behavior.
            clean_terminal_status = job.status in {"SUCCESS", "CANCELLED"}
            should_close = (
                clean_terminal_status
                or creation_result_for_ultimate
                or meta_login_or_earlier_failed
                or instagram_login_failed
            )
            if job.session and should_close:
                if not browser_closed:
                    try:
                        if creation_result_for_ultimate:
                            evidence_page = await job.session.get_or_create_page()
                            await job.session.clear_automation_session(evidence_page, show_login=False)
                        await job.session.close()
                    except Exception as cleanup_exc:
                        log_event(
                            "error",
                            f"Job #{job.job_id} browser cleanup failed: {cleanup_exc}",
                            step="SESSION_CLEAR",
                        )
            elif job.session:
                self._inspection_sessions[job.job_id] = (job.session, profile_dir)
                log_event(
                    "warning",
                    f"Job #{job.job_id} did not reach strict Meta success; "
                    "the automation browser was left open for inspection.",
                )

            # Delete the isolated temporary profile only after a clean finish.
            if should_close:
                try:
                    if profile_dir.exists():
                        shutil.rmtree(profile_dir, ignore_errors=True)
                except Exception:
                    pass

            # Release the in-memory JPEG immediately after Telegram delivery.
            job.billing_screenshot = None

            # Discard credentials
            job.discard_credentials()

    async def _run_engine(self, engine: AutomationEngine, creds: InstagramCredentials):
        """Helper to start engine and await completion."""
        await engine.start(dry_run=config.DRY_RUN, credentials=creds)
        await engine.wait()


job_manager = JobManager()
