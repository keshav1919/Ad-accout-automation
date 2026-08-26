"""FB Add Automation Engine.

Automates connecting a Facebook Ad Account to Instagram via the Instagram
web interface (Profile -> Post -> Boost Post -> Use FB Ad Account popup ->
Continue as Facebook User).

Maintains a persistent Facebook session across tasks and performs strict
Instagram-only cookie and storage cleanup after each execution.
"""
import asyncio
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple, Dict, Any, List
from playwright.async_api import BrowserContext, Locator, Page, Playwright, TimeoutError as PlaywrightTimeoutError

from automation.instagram import (
    InstagramCredentials,
    generate_totp_code,
    login_instagram,
    normalize_totp_secret,
)
from automation.selectors import COOKIE_DECLINE_PATTERNS
from browser.chrome import launch_chrome_context, close_chrome_context
from browser.helpers import decline_cookie_prompt
from bot.config import config
from utils.logger import log_event


# Regex pattern strictly matching Instagram domains only
INSTAGRAM_COOKIE_DOMAIN_REGEX = re.compile(r"(^|\.)instagram\.com$", re.IGNORECASE)

# Post URL path variants
INSTAGRAM_POST_PATTERNS = ["/p/", "/reel/", "/tv/"]

# Linking error markers
FB_ADD_ERROR_MARKERS = [
    "something went wrong",
    "couldn't connect",
    "could not connect",
    "unable to connect",
    "failed to connect",
]


@dataclass
class FBAddResult:
    """Result of an FB Add automation run."""
    success: bool
    status: str  # "SUCCESS", "MISSING_POPUP", "FAILED"
    reason: Optional[str] = None
    screenshot: Optional[bytes] = field(default=None, repr=False)
    username: str = ""
    job_id: str = ""


class FBAddBrowserSession:
    """Manages the single dedicated persistent browser context for FB Add."""

    def __init__(self, profile_dir: Optional[Path] = None):
        self.profile_dir = profile_dir or config.FB_ADD_PROFILE_DIR
        self._pw: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._context_closed: bool = False
        self._lock = asyncio.Lock()

    def _mark_context_closed(self, closed_context: BrowserContext):
        if self._context is closed_context:
            self._context_closed = True
            self._page = None

    @property
    def is_active(self) -> bool:
        if not self._context or self._context_closed:
            return False
        try:
            _ = self._context.pages
            return True
        except Exception:
            return False

    async def get_or_create_context(self) -> BrowserContext:
        async with self._lock:
            if self._context is None or self._context_closed:
                old_pw, old_context = self._pw, self._context
                self._pw = None
                self._context = None
                self._page = None
                self._context_closed = False
                if old_pw or old_context:
                    await close_chrome_context(old_pw, old_context)

                self.profile_dir.mkdir(parents=True, exist_ok=True)
                self._pw, self._context = await launch_chrome_context(user_data_dir=self.profile_dir)
                launched = self._context
                launched.on("close", lambda *_: self._mark_context_closed(launched))
            return self._context

    async def get_or_create_page(self) -> Page:
        for attempt in range(2):
            context = await self.get_or_create_context()
            if self._page is not None:
                try:
                    if not self._page.is_closed():
                        await self._page.title()
                        return self._page
                except Exception:
                    self._page = None

            try:
                open_pages = [p for p in context.pages if not p.is_closed()]
                if open_pages:
                    self._page = open_pages[0]
                    await self._page.title()
                    return self._page

                self._page = await context.new_page()
                return self._page
            except Exception as exc:
                if attempt == 1:
                    raise
                log_event("warning", f"FB Add browser page reset required: {exc}", step="FB_ADD_BROWSER")
                await self.close()

        raise RuntimeError("Could not obtain an FB Add browser page.")

    async def close(self):
        async with self._lock:
            pw, context = self._pw, self._context
            self._page = None
            self._context = None
            self._pw = None
            self._context_closed = False
            if pw or context:
                await close_chrome_context(pw, context)


# Global singleton instance for FB Add browser
fb_add_browser_session = FBAddBrowserSession()


def is_instagram_cookie_domain(domain: str) -> bool:
    """Check if a cookie domain strictly belongs to Instagram."""
    if not domain:
        return False
    return bool(INSTAGRAM_COOKIE_DOMAIN_REGEX.search(domain.strip()))


async def cleanup_instagram_session(context: BrowserContext, page: Page) -> None:
    r"""
    Perform Instagram-only cleanup:
    1. Log Instagram out if logged in.
    2. Clear ONLY cookies matching (^|\.)instagram\.com$.
    3. Clear CDP storage only for https://www.instagram.com and https://instagram.com.
    4. Close extra pages/popups.
    5. Navigate primary page to https://www.instagram.com/accounts/login/.
    Never touch Facebook cookies, Facebook storage, or global permissions.
    """
    log_event("info", "Performing Instagram-only session cleanup...", step="INSTAGRAM_CLEANUP")

    # 1. Attempt Instagram logout if page is available
    try:
        if not page.is_closed() and "instagram.com" in page.url:
            # Try finding log out link or button
            logout_btn = page.get_by_role("button", name=re.compile(r"log\s*out", re.IGNORECASE))
            if await logout_btn.count() > 0 and await logout_btn.first.is_visible():
                await logout_btn.first.click(timeout=2000)
    except Exception as exc:
        log_event("debug", f"Instagram logout attempt note: {exc}", step="INSTAGRAM_CLEANUP")

    # 2. Delete only Instagram cookies using domain filter
    try:
        await context.clear_cookies(domain=INSTAGRAM_COOKIE_DOMAIN_REGEX)
        log_event("info", "Deleted Instagram cookies; Facebook cookies preserved.", step="INSTAGRAM_CLEANUP")
    except Exception as exc:
        log_event("warning", f"Could not domain-clear Instagram cookies via Playwright: {exc}", step="INSTAGRAM_CLEANUP")

    # 3. Clear CDP storage for Instagram origins only
    for origin in ("https://www.instagram.com", "https://instagram.com"):
        try:
            if not page.is_closed():
                cdp = await context.new_cdp_session(page)
                await cdp.send("Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "all"})
                await cdp.detach()
        except Exception as exc:
            log_event("debug", f"Could not clear CDP storage for {origin}: {exc}", step="INSTAGRAM_CLEANUP")

    # 4. Close extra popup pages
    pages = list(context.pages)
    for extra_page in pages:
        if extra_page is not page and not extra_page.is_closed():
            try:
                await extra_page.close()
            except Exception:
                pass

    # 5. Navigate to Instagram login page (never about:blank and never Facebook)
    try:
        if not page.is_closed():
            await page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=30000)
    except Exception as exc:
        log_event("debug", f"Post-cleanup navigation note: {exc}", step="INSTAGRAM_CLEANUP")


async def has_facebook_session(context: BrowserContext) -> bool:
    """Check if a valid Facebook c_user cookie exists in the persistent context."""
    try:
        cookies = await context.cookies()
        for cookie in cookies:
            name = cookie.get("name", "")
            domain = cookie.get("domain", "").lower()
            val = cookie.get("value", "")
            if name == "c_user" and ("facebook.com" in domain or "fb.com" in domain) and val:
                return True
    except Exception as exc:
        log_event("debug", f"Error checking Facebook cookies: {exc}", step="FB_SESSION_CHECK")
    return False


async def ensure_facebook_session(context: BrowserContext, page: Page) -> Tuple[bool, Optional[str]]:
    """
    Ensure an active Facebook session is present.
    If c_user cookie is present: reuse immediately without visiting Facebook.
    If absent (first run only): log into Facebook with .env credentials and save session.
    """
    if await has_facebook_session(context):
        log_event("info", "Existing Facebook c_user cookie detected; reusing saved session.", step="FB_SESSION")
        return True, None

    log_event("info", "No Facebook session found; initiating first-run Facebook login...", step="FB_LOGIN")

    username = config.FB_ADD_FACEBOOK_USERNAME
    password = config.FB_ADD_FACEBOOK_PASSWORD
    two_fa_key = config.FB_ADD_FACEBOOK_2FA_KEY

    if not username or not password:
        err = "FB_ADD_FACEBOOK_USERNAME and FB_ADD_FACEBOOK_PASSWORD must be configured in .env."
        log_event("error", err, step="FB_LOGIN")
        return False, err

    try:
        await page.goto("https://www.facebook.com/login/", wait_until="domcontentloaded", timeout=45000)
        await decline_cookie_prompt(page, step_name="FB_LOGIN")

        email_input = page.locator("input#email, input[name='email']").first
        pass_input = page.locator("input#pass, input[name='pass']").first

        await email_input.wait_for(state="visible", timeout=20000)
        await pass_input.wait_for(state="visible", timeout=10000)

        await email_input.fill(username)
        await pass_input.fill(password)

        login_btn = page.locator("button#loginbutton, button[name='login'], button[type='submit']").first
        if await login_btn.count() > 0 and await login_btn.is_visible():
            await login_btn.click()
        else:
            await pass_input.press("Enter")

        # Wait for redirect or 2FA prompt
        deadline = time.monotonic() + 45
        totp_submitted = False

        while time.monotonic() < deadline:
            if await has_facebook_session(context):
                log_event("info", "Facebook login successful; session saved to persistent profile.", step="FB_LOGIN")
                return True, None

            # Check 2FA input
            approvals_code = page.locator(
                "input#approvals_code, input[name='approvals_code'], input[type='text'][name*='code'], input[type='number'][name*='code']"
            ).first
            if not totp_submitted and await approvals_code.count() > 0 and await approvals_code.is_visible():
                if not two_fa_key:
                    return False, "Facebook requested 2FA, but FB_ADD_FACEBOOK_2FA_KEY is not configured in .env."

                clean_secret = normalize_totp_secret(two_fa_key)
                code = generate_totp_code(clean_secret)
                log_event("info", "Facebook TOTP code generated; submitting 2FA...", step="FB_LOGIN")
                await approvals_code.fill(code)

                submit_2fa = page.locator("button#checkpointSubmitButton, button[type='submit']").first
                if await submit_2fa.count() > 0 and await submit_2fa.is_visible():
                    await submit_2fa.click()
                else:
                    await approvals_code.press("Enter")
                totp_submitted = True

            # Dismiss "Save browser" or checkpoint prompts
            save_btn = page.locator("button#checkpointSubmitButton").first
            if await save_btn.count() > 0 and await save_btn.is_visible():
                try:
                    await save_btn.click(timeout=3000)
                except Exception:
                    pass

            await asyncio.sleep(1)

        if await has_facebook_session(context):
            log_event("info", "Facebook login completed successfully.", step="FB_LOGIN")
            return True, None

        return False, "Facebook login timed out before valid c_user session cookie was established."

    except Exception as exc:
        err = f"Facebook login failed: {exc}"
        log_event("error", err, step="FB_LOGIN")
        return False, err


async def find_instagram_post_url(page: Page, username: str, max_wait_seconds: int = 35) -> Tuple[Optional[str], Optional[str]]:
    """
    Navigate to user profile and discover a post URL (/p/, /reel/, /tv/).
    Waits up to max_wait_seconds with 1 reload attempt if grid does not hydrate.
    """
    clean_user = username.strip().lstrip("@")
    profile_url = f"https://www.instagram.com/{clean_user}/"

    log_event("info", f"Navigating to Instagram profile: {profile_url}", step="PROFILE_NAV")
    await page.goto(profile_url, wait_until="domcontentloaded", timeout=45000)
    await decline_cookie_prompt(page, step_name="PROFILE_NAV")

    # Selector for post links without requiring <main> wrapper
    post_selector = "a[href*='/p/'], a[href*='/reel/'], a[href*='/tv/']"

    for attempt in range(2):
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            # Check "No posts yet"
            no_posts_loc = page.locator("text='No posts yet', text='No Posts Yet', text='No posts'")
            if await no_posts_loc.count() > 0 and await no_posts_loc.first.is_visible():
                log_event("warning", f"Instagram reports no posts for @{clean_user}.", step="PROFILE_NAV")
                return None, f"The Instagram account @{clean_user} has no posts available."

            posts = page.locator(post_selector)
            count = await posts.count()
            if count > 0:
                for i in range(count):
                    candidate = posts.nth(i)
                    if await candidate.is_visible():
                        href = await candidate.get_attribute("href")
                        if href:
                            full_url = href if href.startswith("http") else f"https://www.instagram.com{href}"
                            log_event("info", f"Discovered Instagram post URL: {full_url}", step="PROFILE_NAV")
                            return full_url, None

            await asyncio.sleep(1)

        # Retry with 1 reload if not found on first attempt
        if attempt == 0:
            log_event("info", "Profile grid not hydrated; reloading profile once...", step="PROFILE_NAV")
            try:
                await page.reload(wait_until="domcontentloaded", timeout=30000)
                await decline_cookie_prompt(page, step_name="PROFILE_NAV")
            except Exception as reload_exc:
                log_event("warning", f"Profile reload note: {reload_exc}", step="PROFILE_NAV")

    return None, f"No post link (/p/, /reel/, /tv/) found on @{clean_user} after waiting."


async def find_and_click_boost_post(page: Page, wait_seconds: int = 30) -> Tuple[bool, Optional[str]]:
    """
    Search for and click the Boost Post control on an Instagram post page.
    Supports multiple UI variants:
    - Button role with exact text "Boost Post"
    - Link role with exact text "Boost Post"
    - button:has-text('Boost Post')
    - div[role='button']:has-text('Boost Post')
    """
    log_event("info", "Waiting for Boost Post button on post page...", step="BOOST_POST")

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        # Variant 1: Role Button
        role_btn = page.get_by_role("button", name=re.compile(r"^\s*Boost\s+Post\s*$", re.IGNORECASE))
        if await role_btn.count() > 0 and await role_btn.first.is_visible():
            try:
                await role_btn.first.click(timeout=5000)
                log_event("info", "Clicked Boost Post (role button).", step="BOOST_POST")
                return True, None
            except Exception as exc:
                return False, f"Failed clicking Boost Post button: {exc}"

        # Variant 2: Role Link
        role_link = page.get_by_role("link", name=re.compile(r"^\s*Boost\s+Post\s*$", re.IGNORECASE))
        if await role_link.count() > 0 and await role_link.first.is_visible():
            try:
                await role_link.first.click(timeout=5000)
                log_event("info", "Clicked Boost Post (role link).", step="BOOST_POST")
                return True, None
            except Exception as exc:
                return False, f"Failed clicking Boost Post link: {exc}"

        # Variant 3: button:has-text('Boost Post')
        css_btn = page.locator("button:has-text('Boost Post')")
        if await css_btn.count() > 0 and await css_btn.first.is_visible():
            try:
                await css_btn.first.click(timeout=5000)
                log_event("info", "Clicked Boost Post (css button).", step="BOOST_POST")
                return True, None
            except Exception as exc:
                return False, f"Failed clicking Boost Post button: {exc}"

        # Variant 4: div[role='button']:has-text('Boost Post')
        div_btn = page.locator("div[role='button']:has-text('Boost Post')")
        if await div_btn.count() > 0 and await div_btn.first.is_visible():
            try:
                await div_btn.first.click(timeout=5000)
                log_event("info", "Clicked Boost Post (div button).", step="BOOST_POST")
                return True, None
            except Exception as exc:
                return False, f"Failed clicking Boost Post div button: {exc}"

        await asyncio.sleep(0.5)

    return False, "The selected Instagram post does not have a Boost Post button."


async def wait_for_and_handle_fb_dialog(
    page: Page,
    timeout_seconds: int = 20,
) -> Tuple[bool, Optional[str]]:
    """
    Wait for dialog containing "Use a Facebook ad account for Instagram ads".
    If found, clicks the exact "Continue" button.
    If not found, returns False so a screenshot and MISSING_POPUP failure can be generated.
    """
    log_event("info", "Waiting for 'Use a Facebook ad account for Instagram ads' dialog...", step="BOOST_POPUP")

    popup_text = "Use a Facebook ad account for Instagram ads"
    deadline = time.monotonic() + timeout_seconds

    while time.monotonic() < deadline:
        dialog = page.locator(f"div[role='dialog'], div[role='alertdialog']").filter(has_text=popup_text)
        if await dialog.count() == 0:
            dialog = page.locator(f"text='{popup_text}'")

        if await dialog.count() > 0 and await dialog.first.is_visible():
            log_event("info", "Found FB Ad Account popup dialog. Clicking Continue...", step="BOOST_POPUP")
            
            # Click Continue button
            continue_btn = page.get_by_role("button", name=re.compile(r"^\s*Continue\s*$", re.IGNORECASE))
            if await continue_btn.count() == 0 or not await continue_btn.first.is_visible():
                continue_btn = page.locator("button:has-text('Continue'), div[role='button']:has-text('Continue')")

            if await continue_btn.count() > 0 and await continue_btn.first.is_visible():
                try:
                    await continue_btn.first.click(timeout=5000)
                    log_event("info", "Clicked Continue in FB Ad Account popup.", step="BOOST_POPUP")
                    return True, None
                except Exception as exc:
                    return False, f"Failed to click Continue in FB Ad Account popup: {exc}"

        await asyncio.sleep(0.5)

    return False, "Boost Post did not open the required popup."


async def handle_facebook_authorization(context: BrowserContext, timeout_seconds: int = 30) -> Tuple[bool, Optional[str]]:
    """
    Search all context pages/popups for "Continue as" Facebook authorization button.
    Clicks "Continue as {Facebook name}" and waits for authorization window to finish/close.
    """
    log_event("info", "Searching for Facebook 'Continue as' authorization control...", step="FB_AUTH")

    pattern = re.compile(r"^\s*Continue\s+as\s+", re.IGNORECASE)
    deadline = time.monotonic() + timeout_seconds

    auth_page: Optional[Page] = None
    continue_control: Optional[Locator] = None

    while time.monotonic() < deadline:
        for candidate_page in list(context.pages):
            if candidate_page.is_closed():
                continue

            # Check role button
            role_btn = candidate_page.get_by_role("button", name=pattern)
            if await role_btn.count() > 0 and await role_btn.first.is_visible():
                auth_page = candidate_page
                continue_control = role_btn.first
                break

            # Check role link
            role_link = candidate_page.get_by_role("link", name=pattern)
            if await role_link.count() > 0 and await role_link.first.is_visible():
                auth_page = candidate_page
                continue_control = role_link.first
                break

            # Check div button
            div_btn = candidate_page.locator("div[role='button']").filter(has_text=pattern)
            if await div_btn.count() > 0 and await div_btn.first.is_visible():
                auth_page = candidate_page
                continue_control = div_btn.first
                break

        if continue_control is not None and auth_page is not None:
            break

        await asyncio.sleep(0.5)

    if continue_control is None:
        log_event("warning", "No 'Continue as' button found; authorization may have auto-completed.", step="FB_AUTH")
        return True, None

    try:
        await continue_control.click(timeout=10000)
        log_event("info", "Clicked 'Continue as' authorization button.", step="FB_AUTH")
    except Exception as exc:
        log_event("debug", f"Note clicking Continue as button: {exc}", step="FB_AUTH")

    # Wait for auth page/popup to close or settle
    wait_deadline = time.monotonic() + 15
    while time.monotonic() < wait_deadline:
        if auth_page and auth_page.is_closed():
            break
        await asyncio.sleep(0.5)

    return True, None


async def wait_for_process_completion(
    page: Page,
    timeout_seconds: int = 120,
) -> Tuple[bool, Optional[str]]:
    """
    Wait for FB Add process to complete on the Instagram page.
    Waits until the "Use a Facebook ad account for Instagram ads" dialog disappears,
    then checks visible alerts for linking error phrases.
    """
    log_event("info", "Waiting for FB Add process to complete...", step="FB_ADD_PROCESS")

    popup_text = "Use a Facebook ad account for Instagram ads"
    deadline = time.monotonic() + timeout_seconds

    # 1. Wait for the popup dialog to disappear
    while time.monotonic() < deadline:
        dialog = page.locator(f"div[role='dialog'], div[role='alertdialog']").filter(has_text=popup_text)
        if await dialog.count() == 0 or not await dialog.first.is_visible():
            log_event("info", "FB Ad Account dialog has disappeared.", step="FB_ADD_PROCESS")
            break
        await asyncio.sleep(1)

    # 2. Wait ~2 seconds for SPA page update
    await asyncio.sleep(2)

    # 3. Check visible alerts for errors
    try:
        alerts = page.locator("[role='alert'], [role='dialog'], .alert, #slfErrorAlert")
        alert_count = await alerts.count()
        for i in range(alert_count):
            alert = alerts.nth(i)
            if await alert.is_visible():
                text = (await alert.inner_text()).lower()
                for err_marker in FB_ADD_ERROR_MARKERS:
                    if err_marker in text:
                        return False, f"Linking error detected: {err_marker.capitalize()}"
    except Exception as exc:
        log_event("debug", f"Alert check note: {exc}", step="FB_ADD_PROCESS")

    return True, None


async def capture_safe_screenshot(page: Page) -> Optional[bytes]:
    """Capture a safe viewport JPEG screenshot without password inputs or 2FA codes."""
    try:
        if page.is_closed():
            return None

        # Ensure no sensitive password/2FA inputs are visible
        sensitive = page.locator("input[type='password'], input[name='password'], input[name*='2fa'], input[name*='code']")
        if await sensitive.count() > 0:
            for i in range(await sensitive.count()):
                if await sensitive.nth(i).is_visible():
                    log_event("debug", "Skipping screenshot due to visible sensitive inputs.", step="SCREENSHOT")
                    return None

        screenshot_bytes = await page.screenshot(
            type="jpeg",
            quality=65,
            full_page=False,
            animations="disabled",
            caret="hide",
        )
        return screenshot_bytes
    except Exception as exc:
        log_event("warning", f"Screenshot capture note: {exc}", step="SCREENSHOT")
        return None


async def execute_fb_add(
    job_id: str,
    username: str,
    password: str,
    totp_secret: Optional[str] = None,
) -> FBAddResult:
    """
    Execute the end-to-end FB Add workflow for one Instagram account.
    Runs with exact session handling, error checking, and cleanup.
    """
    clean_user = username.strip().lstrip("@").lower()
    creds = InstagramCredentials(username=clean_user, password=password, totp_secret=totp_secret)

    log_event("info", f"Starting FB Add job #{job_id} for @{clean_user}...", step="FB_ADD_START")

    context = await fb_add_browser_session.get_or_create_context()
    page = await fb_add_browser_session.get_or_create_page()

    screenshot: Optional[bytes] = None

    try:
        # Step 1: Ensure Facebook session is logged in and preserved in persistent context
        fb_ok, fb_err = await ensure_facebook_session(context, page)
        if not fb_ok:
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=fb_err or "Facebook session initialization failed.",
                username=clean_user,
                job_id=job_id,
            )

        # Step 2: Clean up previous Instagram session (keep Facebook untouched)
        await cleanup_instagram_session(context, page)

        # Step 3: Log in to Instagram with supplied credentials
        ig_ok, ig_user, ig_err = await login_instagram(page, creds, timeout_seconds=60)
        if not ig_ok:
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=ig_err or "Instagram login failed.",
                username=clean_user,
                job_id=job_id,
            )

        # Step 4: Navigate to profile and find post URL
        post_url, post_err = await find_instagram_post_url(page, clean_user, max_wait_seconds=35)
        if not post_url or post_err:
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=post_err or "No post available on Instagram profile.",
                username=clean_user,
                job_id=job_id,
            )

        # Step 5: Open post URL directly and click Boost Post
        log_event("info", f"Navigating directly to post URL: {post_url}", step="POST_NAV")
        await page.goto(post_url, wait_until="domcontentloaded", timeout=45000)
        await decline_cookie_prompt(page, step_name="POST_NAV")

        boost_ok, boost_err = await find_and_click_boost_post(page, wait_seconds=30)
        if not boost_ok:
            screenshot = await capture_safe_screenshot(page)
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=boost_err or "Boost Post control not found.",
                screenshot=screenshot,
                username=clean_user,
                job_id=job_id,
            )

        # Step 6: Wait for First Boost Popup ("Use a Facebook ad account for Instagram ads")
        dialog_ok, dialog_err = await wait_for_and_handle_fb_dialog(
            page, timeout_seconds=config.FB_ADD_POPUP_TIMEOUT_SECONDS
        )
        if not dialog_ok:
            log_event("warning", f"Required FB dialog did not appear for #{job_id}.", step="BOOST_POPUP")
            screenshot = await capture_safe_screenshot(page)
            return FBAddResult(
                success=False,
                status="MISSING_POPUP",
                reason="Boost Post did not open the required popup.",
                screenshot=screenshot,
                username=clean_user,
                job_id=job_id,
            )

        # Step 7: Facebook Authorization Window ("Continue as...")
        auth_ok, auth_err = await handle_facebook_authorization(context, timeout_seconds=30)
        if not auth_ok:
            screenshot = await capture_safe_screenshot(page)
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=auth_err or "Facebook authorization failed.",
                screenshot=screenshot,
                username=clean_user,
                job_id=job_id,
            )

        # Step 8: Processing and completion verification
        proc_ok, proc_err = await wait_for_process_completion(
            page, timeout_seconds=config.FB_ADD_PROCESS_TIMEOUT_SECONDS
        )
        if not proc_ok:
            screenshot = await capture_safe_screenshot(page)
            return FBAddResult(
                success=False,
                status="FAILED",
                reason=proc_err or "FB Add linking process failed.",
                screenshot=screenshot,
                username=clean_user,
                job_id=job_id,
            )

        # Step 9: Final success screenshot
        screenshot = await capture_safe_screenshot(page)
        log_event("info", f"FB Add job #{job_id} for @{clean_user} completed successfully!", step="FB_ADD_SUCCESS")

        return FBAddResult(
            success=True,
            status="SUCCESS",
            reason=None,
            screenshot=screenshot,
            username=clean_user,
            job_id=job_id,
        )

    except Exception as exc:
        log_event("error", f"Unhandled error in FB Add job #{job_id}: {exc}", step="FB_ADD_ERROR")
        screenshot = await capture_safe_screenshot(page)
        return FBAddResult(
            success=False,
            status="FAILED",
            reason=str(exc),
            screenshot=screenshot,
            username=clean_user,
            job_id=job_id,
        )

    finally:
        # Step 10: Instagram-only cleanup after every run
        try:
            await cleanup_instagram_session(context, page)
        except Exception as cleanup_exc:
            log_event("error", f"Post-job Instagram cleanup note: {cleanup_exc}", step="INSTAGRAM_CLEANUP")
