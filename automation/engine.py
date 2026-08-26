"""Main State Machine Automation Engine."""
import asyncio
import os
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Callable, List
from playwright.async_api import Page

from browser.session import BrowserSession, browser_session
from browser.helpers import check_security_challenge
from automation.states import AutomationState, STATE_DESCRIPTIONS
from automation.instagram import InstagramCredentials, login_instagram, verify_instagram_login
from automation.meta_login import open_meta_business_suite, handle_meta_authentication, handle_account_selection
from automation.business import extract_business_info
from automation.navigation import navigate_to_ad_accounts
from automation.ad_accounts import trigger_create_ad_account_dialog
from automation.form_helpers import fill_ad_account_form, validate_ad_account_form, submit_ad_account_wizard
from automation.verification import verify_ad_account_creation
from automation.recovery import execute_step_with_retry

from database.db import SessionLocal
from database.models import AutomationRunState, AdAccountHistory
from utils.logger import log_event
from utils.screenshots import capture_error_screenshot
from utils.names import build_instagram_ad_account_name


class AutomationEngine:
    """State Machine engine controlling the end-to-end Meta automation workflow."""

    def __init__(
        self,
        browser_session_instance: Optional[BrowserSession] = None,
        persist_state: bool = True,
        stop_on_manual_action: bool = False,
        defer_browser_cleanup: bool = False,
    ):
        self.browser_session = browser_session_instance or browser_session
        self.persist_state = persist_state
        self.stop_on_manual_action = stop_on_manual_action
        self.defer_browser_cleanup = defer_browser_cleanup
        self.state: AutomationState = AutomationState.IDLE
        self.is_running: bool = False
        self.dry_run: bool = os.getenv("DRY_RUN", "false").lower() == "true"
        self.step_detail: str = "Ready to start"
        self.last_error: Optional[str] = None
        self.instagram_username: Optional[str] = None
        self.instagram_logged_in: bool = False
        self.business_name: Optional[str] = None
        self.business_id: Optional[str] = None
        self.ad_account_name: Optional[str] = None
        self.created_account_data: Optional[Dict[str, Any]] = None
        self.ad_account_creation_attempted: bool = False

        self._task: Optional[asyncio.Task] = None
        self._credentials: Optional[InstagramCredentials] = None
        self._stop_event = asyncio.Event()
        self._state_listeners: List[Callable[[dict], None]] = []

        # Load last state from DB
        if self.persist_state:
            self._load_last_state()

    def _load_last_state(self):
        """Restore previous state record from database on startup."""
        db = SessionLocal()
        try:
            record = db.query(AutomationRunState).filter(AutomationRunState.id == 1).first()
            if record:
                self.state = AutomationState(record.current_state) if record.current_state in AutomationState.__members__ else AutomationState.IDLE
                self.step_detail = record.step_detail or "Ready to start"
                self.instagram_username = record.instagram_username
                self.business_name = record.business_name
                self.last_error = record.last_error
        except Exception:
            pass
        finally:
            db.close()

    def _save_state(self):
        """Persist current state to SQLite and notify listeners."""
        if self.persist_state:
            db = SessionLocal()
            try:
                record = db.query(AutomationRunState).filter(AutomationRunState.id == 1).first()
                if not record:
                    record = AutomationRunState(id=1)
                    db.add(record)

                record.current_state = self.state.value
                record.step_detail = self.step_detail
                record.instagram_username = self.instagram_username
                record.business_name = self.business_name
                record.last_error = self.last_error
                record.is_running = self.is_running
                db.commit()
            except Exception as exc:
                db.rollback()
                log_event("error", f"Failed saving state to database: {exc}")
            finally:
                db.close()

        # Broadcast state change to UI
        state_dict = self.get_status()
        for listener in list(self._state_listeners):
            try:
                listener(state_dict)
            except Exception:
                pass

    def add_state_listener(self, listener: Callable[[dict], None]):
        """Register a callback for real-time state broadcasts."""
        if listener not in self._state_listeners:
            self._state_listeners.append(listener)

    def remove_state_listener(self, listener: Callable[[dict], None]):
        if listener in self._state_listeners:
            self._state_listeners.remove(listener)

    def _discard_credentials(self):
        """Drop secret references as soon as login no longer needs them."""
        if self._credentials:
            self._credentials.password = ""
            self._credentials.totp_secret = None
        self._credentials = None

    def set_state(self, new_state: AutomationState, detail: Optional[str] = None):
        """Transition state machine to a new state."""
        self.state = new_state
        self.step_detail = detail or STATE_DESCRIPTIONS.get(new_state, new_state.value)
        log_event("info", f"State transitioned to [{new_state.value}]: {self.step_detail}", step=new_state.value)
        self._save_state()

    def get_status(self) -> Dict[str, Any]:
        """Return serialized state payload for the UI dashboard."""
        return {
            "state": self.state.value,
            "description": STATE_DESCRIPTIONS.get(self.state, self.state.value),
            "step_detail": self.step_detail,
            "is_running": self.is_running,
            "dry_run": self.dry_run,
            "instagram_username": self.instagram_username or "unknown",
            "instagram_logged_in": self.instagram_logged_in,
            "business_name": self.business_name or "Personal / Portfolio",
            "business_id": self.business_id,
            "ad_account_name": self.ad_account_name,
            "last_error": self.last_error,
            "browser_ready": self.browser_session.is_active,
            "created_account": self.created_account_data,
        }

    async def start(
        self,
        dry_run: Optional[bool] = None,
        credentials: Optional[InstagramCredentials] = None,
    ):
        """Start or restart the automated workflow."""
        if self.is_running:
            log_event("warning", "Automation is already running.")
            return

        if dry_run is not None:
            self.dry_run = dry_run

        normalized_credentials = credentials.normalized() if credentials else None
        self.is_running = True
        self.last_error = None
        self.created_account_data = None
        self.ad_account_creation_attempted = False
        self.instagram_logged_in = False
        self._credentials = normalized_credentials
        self._stop_event.clear()
        self._save_state()

        self._task = asyncio.create_task(self._run_loop())

    async def stop(self):
        """Stop the running automation cleanly."""
        if not self.is_running:
            return
        log_event("info", "Stopping automation per user request...", step="ENGINE")
        self.is_running = False
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.set_state(AutomationState.IDLE, "Automation stopped by user.")

    async def retry(
        self,
        dry_run: Optional[bool] = None,
        credentials: Optional[InstagramCredentials] = None,
    ):
        """Retry from the last step or restart the flow."""
        await self.stop()
        await self.start(dry_run=dry_run, credentials=credentials)

    async def wait(self):
        """Wait until the current background run and its cleanup are complete."""
        if self._task:
            await self._task

    async def _handle_security_wait(self, page: Page, challenge_name: str, timeout_seconds: float = 60.0):
        """Pause execution loop when security challenge/2FA is encountered until user resolves it or timeout occurs."""
        self.set_state(
            AutomationState.MANUAL_ACTION_REQUIRED, 
            f"⚠️ Manual Meta verification required in Chrome: {challenge_name}. Please complete it in the opened Chrome window."
        )
        log_event("warning", f"Waiting for manual verification: {challenge_name}", step="MANUAL_ACTION_REQUIRED")

        if self.stop_on_manual_action:
            raise PermissionError(f"Manual Meta verification required: {challenge_name}")

        start_time = asyncio.get_running_loop().time()
        while self.is_running and not self._stop_event.is_set():
            if asyncio.get_running_loop().time() - start_time > timeout_seconds:
                raise TimeoutError(f"Timed out waiting for manual Meta verification ({challenge_name}) after {int(timeout_seconds)}s.")
            await asyncio.sleep(3)
            is_sec, _ = await check_security_challenge(page)
            if not is_sec:
                log_event("info", "Security challenge cleared. Resuming automation automatically!", step="ENGINE")
                break

    async def _run_loop(self):
        """Main State Machine Execution Loop."""
        page: Optional[Page] = None
        try:
            log_event("info", f"Starting Meta Business Automation workflow (Dry Run: {self.dry_run})...", step="ENGINE")
            self.set_state(AutomationState.CHECK_INSTAGRAM)
            
            # Initialize the dedicated automation page, then remove any saved
            # Instagram/Meta login before using this run's account.
            page = await self.browser_session.get_or_create_page()
            page = await self.browser_session.clear_automation_session(page)
            self.instagram_username = None
            self.instagram_logged_in = False

            # STEP 1: Login to Instagram (including local authenticator-code generation).
            if self._credentials:
                is_ig_logged_in, username, login_error = await login_instagram(page, self._credentials)
                if not is_ig_logged_in and login_error and (
                    "CAPTCHA" in login_error or "identity check" in login_error
                ):
                    self.set_state(
                        AutomationState.MANUAL_ACTION_REQUIRED,
                        f"{login_error} Complete it in the automation browser; the app will continue automatically.",
                    )
                    if self.stop_on_manual_action:
                        raise PermissionError(login_error)
                    while self.is_running and not self._stop_event.is_set():
                        await asyncio.sleep(3)
                        is_ig_logged_in, username = await verify_instagram_login(page, wait_seconds=2)
                        if is_ig_logged_in:
                            break
                elif not is_ig_logged_in:
                    raise RuntimeError(login_error or "Instagram login failed.")
            else:
                is_ig_logged_in, username = await verify_instagram_login(page, wait_seconds=2)

            if not is_ig_logged_in:
                self.set_state(
                    AutomationState.MANUAL_ACTION_REQUIRED, 
                    "Enter login details on the dashboard and start again, or log in manually in the automation browser."
                )
                while self.is_running and not self._stop_event.is_set():
                    await asyncio.sleep(3)
                    is_logged, user = await verify_instagram_login(page, wait_seconds=2)
                    if is_logged:
                        self.instagram_username = user
                        self.instagram_logged_in = True
                        break
            else:
                self.instagram_username = username or self.instagram_username
                self.instagram_logged_in = True

            if self.instagram_logged_in:
                self._discard_credentials()

            if self._stop_event.is_set():
                return

            # STEPS 2-4: Meta Login Sequence with Timeout
            meta_login_timeout = float(os.getenv("META_LOGIN_TIMEOUT_SECONDS", "60").strip() or 60)

            async def _run_meta_login_stages():
                # STEP 2: Open Meta Business Suite
                self.set_state(AutomationState.OPEN_META)
                if not await execute_step_with_retry(
                    "OPEN_META",
                    page,
                    lambda: open_meta_business_suite(page),
                    max_retries=2,
                    delay_between_retries=0.5,
                    check_security_before=False,
                ):
                    raise RuntimeError("Could not open Meta Business Suite.")

                # Check for security challenge
                is_sec, chal = await check_security_challenge(page)
                if is_sec:
                    await self._handle_security_wait(page, chal)

                # STEP 3: Handle Meta Login / Continue with Instagram
                self.set_state(AutomationState.META_AUTH)
                auth_ok, chal = await handle_meta_authentication(page, self.instagram_username)
                if chal:
                    await self._handle_security_wait(page, chal)
                elif not auth_ok:
                    raise RuntimeError("Instagram-only Meta login button was not found.")

                # STEP 4: Account Selection
                self.set_state(AutomationState.ACCOUNT_SELECTION)
                if not await handle_account_selection(page, self.instagram_username):
                    raise RuntimeError("Could not confirm the Instagram account login.")

            try:
                await asyncio.wait_for(_run_meta_login_stages(), timeout=meta_login_timeout)
            except asyncio.TimeoutError:
                log_event("error", f"Meta login stuck/timed out after {int(meta_login_timeout)}s.", step="META_AUTH")
                raise TimeoutError(f"Stuck at Meta login: timed out after {int(meta_login_timeout)}s.")

            # STEP 5: Read the active portfolio without clicking generic setup controls.
            self.set_state(AutomationState.BUSINESS_SETUP)
            biz_name, biz_id = await extract_business_info(page)
            if biz_name:
                self.business_name = biz_name
            if biz_id:
                self.business_id = biz_id

            # STEP 6: Meta authentication is complete. Avoid the slower sidebar
            # route and move directly to the canonical Ad Accounts settings URL.
            self.set_state(AutomationState.OPEN_SETTINGS, "Meta login complete; preparing direct Ad Accounts navigation.")

            # STEP 7: Navigate to Ad Accounts
            self.set_state(AutomationState.OPEN_AD_ACCOUNTS)
            if not await execute_step_with_retry("OPEN_AD_ACCOUNTS", page, lambda: navigate_to_ad_accounts(page), max_retries=2, delay_between_retries=0.5):
                raise RuntimeError("Could not open Ad accounts settings.")

            # STEP 8: Trigger Create Ad Account Dialog
            self.ad_account_creation_attempted = True
            self.set_state(AutomationState.START_CREATE)
            if not await execute_step_with_retry("START_CREATE", page, lambda: trigger_create_ad_account_dialog(page), max_retries=2, delay_between_retries=0.5):
                raise RuntimeError("Could not open Create a new ad account.")

            # STEP 9: Use the Instagram username and choose random Meta options.
            self.set_state(AutomationState.FILL_ACCOUNT)
            self.ad_account_name = build_instagram_ad_account_name(self.instagram_username)
            selected_form_values: Dict[str, str] = {}
            log_event("info", f"Using requested ad account name: '{self.ad_account_name}'", step="FILL_ACCOUNT")

            if not await execute_step_with_retry(
                "FILL_ACCOUNT",
                page,
                lambda: fill_ad_account_form(
                    page,
                    ad_account_name=self.ad_account_name,
                    selection_result=selected_form_values,
                ),
                max_retries=2,
                delay_between_retries=0.8,
            ):
                raise RuntimeError("Could not fill the ad account Details step.")

            # STEP 10: Strict Form Validation
            self.set_state(AutomationState.VERIFY_FORM)
            valid, err_msg = await validate_ad_account_form(page, self.ad_account_name)
            if not valid:
                raise ValueError(f"Pre-submit validation failed: {err_msg}")

            # STEP 11: Submit Form (with Dry Run protection)
            self.set_state(AutomationState.SUBMIT)
            if self.dry_run:
                if not await submit_ad_account_wizard(
                    page,
                    click_create=False,
                    expected_name=self.ad_account_name,
                ):
                    raise RuntimeError("Dry run could not complete Meta's Usage and Confirm steps.")
                log_event("info", f"[DRY RUN] Confirm step validated; final Create button was not clicked for '{self.ad_account_name}'.", step="SUBMIT")
                result_data = {
                    "ad_account_name": self.ad_account_name,
                    "ad_account_id": "DRY-RUN-SIMULATED-ID",
                    "currency": selected_form_values.get("currency", "Random Meta option"),
                    "timezone": selected_form_values.get("timezone", "Random Meta option"),
                    "verified": True,
                }
                self.created_account_data = result_data
                self.set_state(AutomationState.DONE, f"Dry Run completed successfully for {self.ad_account_name}!")
                self.is_running = False
                self._save_state()
                return

            if not await submit_ad_account_wizard(
                page,
                expected_name=self.ad_account_name,
            ):
                raise RuntimeError("Could not complete Meta's Usage and Confirm steps.")

            # STEP 12: Success Verification
            self.set_state(AutomationState.VERIFY_SUCCESS)
            verified, result_data = await verify_ad_account_creation(page, self.ad_account_name, wait_seconds=20)
            result_data["currency"] = selected_form_values.get("currency", "Random Meta option")
            result_data["timezone"] = selected_form_values.get("timezone", "Random Meta option")
            
            if not verified:
                raise RuntimeError(
                    f"Meta never displayed the success screen for Ad Account "
                    f"'{self.ad_account_name}'. No success message was sent."
                )

            self.created_account_data = result_data

            # Persist to SQLite History
            db = SessionLocal()
            try:
                history_entry = AdAccountHistory(
                    instagram_username=self.instagram_username or "active_user",
                    business_name=self.business_name or "Personal / Portfolio",
                    business_id=self.business_id,
                    ad_account_name=self.ad_account_name,
                    ad_account_id=result_data.get("ad_account_id"),
                    currency=result_data.get("currency", "Meta default"),
                    timezone=result_data.get("timezone", "Meta default"),
                    status="SUCCESS",
                    created_at=datetime.now(timezone.utc),
                )
                db.add(history_entry)
                db.commit()
                log_event("info", f"Ad Account saved to SQLite history with ID: {history_entry.id}", step="VERIFY_SUCCESS")
            finally:
                db.close()

            # FINISHED
            self.set_state(AutomationState.DONE, f"Ad Account '{self.ad_account_name}' created successfully!")

        except asyncio.CancelledError:
            log_event("info", "Automation run loop was cancelled.")
        except PermissionError as exc:
            self.last_error = str(exc)
            log_event("warning", f"Automation stopped for manual security action: {exc}", step="MANUAL_ACTION_REQUIRED")
            self.set_state(AutomationState.MANUAL_ACTION_REQUIRED, str(exc))
        except Exception as exc:
            self.last_error = str(exc)
            log_event("error", f"Automation failed at step [{self.state.value}]: {exc}", step=self.state.value)
            if self.state not in (AutomationState.CHECK_INSTAGRAM, AutomationState.MANUAL_ACTION_REQUIRED):
                await capture_error_screenshot(page, self.state.value, str(exc))
            self.set_state(AutomationState.FAILED, f"Error: {exc}")
        finally:
            self.is_running = False
            self._discard_credentials()
            try:
                account_was_created = bool(
                    self.created_account_data
                    and self.created_account_data.get("verified")
                    and self.created_account_data.get("ad_account_id") != "DRY-RUN-SIMULATED-ID"
                )
                should_logout = self.state == AutomationState.DONE or account_was_created
                if page is not None and should_logout and self.defer_browser_cleanup:
                    log_event(
                        "info",
                        "Browser cleanup deferred until terminal evidence delivery completes.",
                        step="ENGINE",
                    )
                elif page is not None and (should_logout or not self.defer_browser_cleanup):
                    try:
                        await self.browser_session.clear_automation_session(page, show_login=False)
                    except Exception:
                        pass
                    await self.browser_session.close()
                    self.instagram_logged_in = False
                    if should_logout:
                        self.step_detail = f"{self.step_detail} Automation browser closed and session cleared."
                elif self.instagram_logged_in:
                    log_event(
                        "warning",
                        "Automation stopped before ad-account completion; the logged-in browser session was not cleared by the engine.",
                        step="ENGINE",
                    )
            except Exception as cleanup_exc:
                cleanup_error = f"Could not log out the automation browser: {cleanup_exc}"
                self.last_error = cleanup_error
                log_event("error", cleanup_error, step="SESSION_CLEAR")
                if self.state == AutomationState.DONE:
                    self.state = AutomationState.FAILED
                    self.step_detail = (
                        "The ad account was created, but automatic Instagram logout failed. "
                        "Close the automation browser and retry session cleanup."
                    )
            self._save_state()


# Global automation engine instance
automation_engine = AutomationEngine()
