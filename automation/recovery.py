"""Error recovery, smart retries, and transient state resolution."""
import asyncio
from typing import Callable, Any, Optional
from playwright.async_api import Page
from browser.helpers import dismiss_overlays, check_security_challenge
from utils.logger import log_event


async def execute_step_with_retry(
    step_name: str,
    page: Page,
    step_func: Callable[[], Any],
    max_retries: int = 3,
    delay_between_retries: float = 2.0,
    check_security_before: bool = True,
) -> Any:
    """
    Execute an automation step with up to max_retries attempts.
    Performs DOM cleanup, overlay dismissal, and security checks between retries.
    """
    last_error: Optional[Exception] = None

    for attempt in range(1, max_retries + 1):
        try:
            # 1. Check for blocking security challenges
            if check_security_before:
                is_sec, challenge = await check_security_challenge(page)
                if is_sec:
                    log_event("warning", f"Security Challenge detected ({challenge}). Halting retry for manual completion.", step=step_name)
                    raise PermissionError(f"Manual Meta verification required: {challenge}")

            # 2. Dismiss any blocking dialogs or banners
            await dismiss_overlays(page)

            # 3. Execute step
            result = await step_func()
            if result is not False and result is not None:
                return result

            # If result is False, consider it a step failure to retry
            log_event("warning", f"Step '{step_name}' returned failure on attempt {attempt}/{max_retries}.", step=step_name)

        except PermissionError:
            raise
        except Exception as exc:
            last_error = exc
            log_event("warning", f"Step '{step_name}' encountered error on attempt {attempt}/{max_retries}: {exc}", step=step_name)

        if attempt < max_retries:
            log_event("info", f"Retrying step '{step_name}' in {delay_between_retries}s... (attempt {attempt+1}/{max_retries})", step=step_name)
            await asyncio.sleep(delay_between_retries)
            try:
                await dismiss_overlays(page)
                # Ensure page is responsive
                await page.evaluate("() => document.readyState")
            except Exception:
                pass

    if last_error:
        raise last_error
    return False
