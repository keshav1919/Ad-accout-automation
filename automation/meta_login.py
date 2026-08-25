"""Instagram-only authentication for Meta Business Suite."""
import asyncio
import re
from typing import Optional, Tuple

from playwright.async_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from browser.helpers import check_security_challenge, decline_cookie_prompt
from utils.logger import log_event


META_HOME_URL = "https://business.facebook.com/latest/home"


async def _visible_login_as_control(
    candidate_page: Page,
    target_username: Optional[str] = None,
) -> Optional[Locator]:
    """Find the account-confirmation control without failing if a popup closes."""
    try:
        if candidate_page.is_closed():
            return None
        patterns = []
        if target_username:
            patterns.append(
                re.compile(
                    rf"^\s*log\s*in\s+as\s+@?{re.escape(target_username)}\s*$",
                    re.IGNORECASE,
                )
            )
        patterns.append(re.compile(r"^\s*log\s*in\s+as\s+", re.IGNORECASE))

        for pattern in patterns:
            role_control = candidate_page.get_by_role("button", name=pattern)
            for index in range(await role_control.count()):
                control = role_control.nth(index)
                if await control.is_visible():
                    return control

            div_control = candidate_page.locator("div[role='button']").filter(has_text=pattern)
            for index in range(await div_control.count()):
                control = div_control.nth(index)
                if await control.is_visible():
                    return control
    except Exception as exc:
        # OAuth popups may close between pages enumeration and locator access.
        log_event("debug", f"Authorization popup changed while scanning: {exc}", step="ACCOUNT_SELECTION")
    return None


async def _open_meta_home_if_authorized(page: Page) -> bool:
    """Open Business Suite and confirm the Instagram authorization already completed."""
    try:
        if page.is_closed():
            return False
        if "/latest/" not in page.url or "/login" in page.url:
            await page.goto(META_HOME_URL, wait_until="domcontentloaded", timeout=30000)
            await decline_cookie_prompt(page, step_name="ACCOUNT_SELECTION")
        return (
            "business.facebook.com" in page.url
            and "/latest/" in page.url
            and "/login" not in page.url
        )
    except Exception as exc:
        log_event("debug", f"Meta authorization check did not complete: {exc}", step="ACCOUNT_SELECTION")
        return False


async def open_meta_business_suite(page: Page) -> bool:
    """Open Business Suite home; unauthenticated sessions redirect to its login page."""
    log_event("info", "Opening Meta Business Suite home...", step="OPEN_META")
    try:
        await page.goto(META_HOME_URL, wait_until="domcontentloaded", timeout=30000)
        await decline_cookie_prompt(page, step_name="OPEN_META")
        log_event("debug", f"Meta opened at: {page.url}", step="OPEN_META")
        return True
    except Exception as exc:
        log_event("error", f"Failed to open Meta Business Suite: {exc}", step="OPEN_META")
        return False


async def handle_meta_authentication(
    page: Page,
    instagram_username: Optional[str] = None,
) -> Tuple[bool, Optional[str]]:
    """Click only an Instagram login control; never choose Facebook login."""
    log_event("info", "Looking for Instagram-only Meta login...", step="META_AUTH")

    await decline_cookie_prompt(page, step_name="META_AUTH")

    is_sec, challenge_type = await check_security_challenge(page)
    if is_sec:
        return False, challenge_type

    if "/latest/" in page.url and "/login" not in page.url:
        log_event("info", "Meta Business Suite is already authenticated.", step="META_AUTH")
        return True, None

    instagram_login = page.get_by_role(
        "button",
        name=re.compile(r"(?:continue|log\s*in)\s+(?:with|using)\s+instagram", re.IGNORECASE),
    )
    instagram_link = page.get_by_role(
        "link",
        name=re.compile(r"(?:continue|log\s*in)\s+(?:with|using)\s+instagram", re.IGNORECASE),
    )

    for control in (instagram_login, instagram_link):
        try:
            await control.first.wait_for(state="visible", timeout=6000)
            await control.first.click(timeout=5000)
            log_event("info", "Clicked Continue with Instagram.", step="META_AUTH")
            return True, None
        except PlaywrightTimeoutError:
            continue
        except Exception as exc:
            log_event("debug", f"Instagram login control was not clickable: {exc}", step="META_AUTH")

    # The account-confirmation screen can already be visible after a redirect.
    login_as = page.get_by_role("button", name=re.compile(r"^log\s*in\s+as\s+", re.IGNORECASE))
    if await login_as.count() > 0 and await login_as.first.is_visible():
        return True, None

    log_event("error", "Instagram login button was not found. Facebook login was intentionally not used.", step="META_AUTH")
    return False, None


async def handle_account_selection(page: Page, target_username: Optional[str] = None) -> bool:
    """Confirm the Instagram account in either the current page or OAuth popup."""
    log_event("info", "Confirming the Instagram account...", step="ACCOUNT_SELECTION")

    if "/latest/" in page.url and "/login" not in page.url:
        return True

    # Continue with Instagram commonly opens a separate OAuth popup. Scan all
    # context pages until the popup and its button have rendered.
    auth_page: Optional[Page] = None
    login_control: Optional[Locator] = None
    deadline = asyncio.get_running_loop().time() + 20
    while asyncio.get_running_loop().time() < deadline:
        if "/latest/" in page.url and "/login" not in page.url:
            log_event("info", "Meta authorization completed without an account-selection popup.", step="ACCOUNT_SELECTION")
            return True

        # Copy the list because OAuth may add or remove a popup during iteration.
        for candidate_page in reversed(list(page.context.pages)):
            try:
                if not candidate_page.is_closed():
                    # Handle cookie prompt in popup or auth page
                    if await decline_cookie_prompt(candidate_page, step_name="ACCOUNT_SELECTION"):
                        log_event("info", "Declined cookie prompt in authorization page/popup.", step="ACCOUNT_SELECTION")
            except Exception:
                pass
            control = await _visible_login_as_control(candidate_page, target_username)
            if control is not None:
                auth_page = candidate_page
                login_control = control
                break
        if login_control is not None:
            break
        await asyncio.sleep(0.25)

    if auth_page is None or login_control is None:
        # This authorization prompt is often one-time-only. If it was skipped
        # or closed automatically, continue when Business Suite accepts the session.
        if await _open_meta_home_if_authorized(page):
            log_event(
                "info",
                "No Log in as popup was required; the authorized Meta session is ready.",
                step="ACCOUNT_SELECTION",
            )
            return True
        urls = []
        for candidate in list(page.context.pages):
            try:
                if not candidate.is_closed():
                    urls.append(candidate.url)
            except Exception:
                continue
        log_event("error", f"Instagram authorization was not completed. Open pages: {urls}", step="ACCOUNT_SELECTION")
        return False

    try:
        await login_control.click(timeout=10000)
    except Exception as exc:
        # The popup can close because authorization completed just before click.
        log_event("debug", f"Log in as popup closed before click completed: {exc}", step="ACCOUNT_SELECTION")
        if await _open_meta_home_if_authorized(page):
            log_event("info", "Popup closed automatically; Meta session is authorized.", step="ACCOUNT_SELECTION")
            return True
        return False
    log_event(
        "info",
        f"Clicked Log in as {target_username or 'the available Instagram account'} in the authorization popup.",
        step="ACCOUNT_SELECTION",
    )

    # Wait for the popup callback or original Meta page redirect. Afterwards,
    # explicitly open home in the original page using the newly authorized session.
    callback_deadline = asyncio.get_running_loop().time() + 25
    while asyncio.get_running_loop().time() < callback_deadline:
        for candidate in list(page.context.pages):
            try:
                if not candidate.is_closed():
                    await decline_cookie_prompt(candidate, step_name="ACCOUNT_SELECTION")
            except Exception:
                pass
        if "/latest/" in page.url and "/login" not in page.url:
            break
        if auth_page.is_closed():
            await asyncio.sleep(1)
            break
        if "business.facebook.com/latest/" in auth_page.url:
            break
        await asyncio.sleep(0.5)

    if not await _open_meta_home_if_authorized(page):
        log_event(
            "error",
            f"Instagram confirmation did not reach Business Suite (current URL: {page.url}).",
            step="ACCOUNT_SELECTION",
        )
        return False

    if "/latest/home" not in page.url:
        await page.goto(META_HOME_URL, wait_until="domcontentloaded", timeout=30000)
        await decline_cookie_prompt(page, step_name="ACCOUNT_SELECTION")

    log_event("info", "Instagram login completed; Business Suite home reached.", step="ACCOUNT_SELECTION")
    return True
