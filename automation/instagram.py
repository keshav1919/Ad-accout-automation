"""Instagram login, 2FA, and session verification helpers."""
import asyncio
import base64
import hashlib
import hmac
import re
import struct
import time
from dataclasses import dataclass
from typing import Optional, Tuple, List, Dict, Any, Set

from playwright.async_api import Page

from automation.selectors import (
    INSTAGRAM_2FA_INPUT,
    INSTAGRAM_PASSWORD_INPUT,
    INSTAGRAM_USERNAME_INPUT,
)
from browser.helpers import decline_cookie_prompt, dismiss_overlays
from utils.logger import log_event


INSTAGRAM_REJECTION_MARKERS = (
    "incorrect",
    "invalid code",
    "isn't valid",
    "is not valid",
    "wrong code",
    "code has expired",
    "code doesn't match",
    "code does not match",
    "couldn't log",
    "could not log",
    "problem with your request",
    "try again later",
    "wait a few minutes",
)


@dataclass(repr=False)
class InstagramCredentials:
    """Ephemeral credentials supplied by the local dashboard for one run."""

    username: str
    password: str
    totp_secret: Optional[str] = None

    def normalized(self) -> "InstagramCredentials":
        username = self.username.strip().lstrip("@")
        password = self.password
        secret = normalize_totp_secret(self.totp_secret) if self.totp_secret else None
        if not username or not password:
            raise ValueError("Instagram username and password are required.")
        if self.totp_secret and not secret:
            raise ValueError("The 2FA secret is empty or invalid.")
        if secret:
            generate_totp_code(secret)  # Validate Base32 before starting the browser task.
        return InstagramCredentials(username=username, password=password, totp_secret=secret)


def normalize_totp_secret(secret: str) -> str:
    """Normalize a Base32 authenticator secret without exposing it externally."""
    return "".join(character for character in secret.upper() if character not in " -\t\r\n")


def generate_totp_code(secret: str, timestamp: Optional[float] = None) -> str:
    """Generate the same six-digit RFC 6238 code as an authenticator app."""
    normalized = normalize_totp_secret(secret)
    if not normalized:
        raise ValueError("A 2FA secret is required to generate a code.")

    padded = normalized + ("=" * ((8 - len(normalized) % 8) % 8))
    try:
        key = base64.b32decode(padded, casefold=True)
    except Exception as exc:
        raise ValueError("The 2FA secret must be a valid Base32 authenticator key.") from exc

    counter = int((timestamp if timestamp is not None else time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def _split_delimited_line(line: str) -> Optional[Tuple[str, str, Optional[str]]]:
    """Try splitting a single line by standard delimiters (: | \t ,)."""
    for delim in (":", "|", "\t", ","):
        if delim in line:
            parts = [p.strip() for p in line.split(delim)]
            if len(parts) >= 3:
                return parts[0], parts[1], parts[2]
            elif len(parts) == 2:
                return parts[0], parts[1], None
    return None


def parse_multi_account_credentials(text: str) -> Tuple[List[InstagramCredentials], List[str]]:
    """
    Parse multiple Instagram account credentials from multi-line text input.

    Supported input patterns:
    1. 3-line blocks separated by blank lines:
       user1
       pass1
       2fa1

       user2
       pass2
       2fa2
    2. Continuous non-empty lines in multiples of 3 (e.g. 6, 9, 12 lines):
       user1
       pass1
       2fa1
       user2
       pass2
       2fa2
    3. One account per line using delimiters (':', '|', ',', '\t'):
       user1:pass1:2fa1
       user2|pass2|2fa2

    Returns:
      (valid_credentials_list, errors_or_warnings_list)
    """
    raw_text = (text or "").strip()
    if not raw_text:
        return [], ["No credentials provided."]

    raw_candidates: List[Tuple[str, str, Optional[str]]] = []
    errors: List[str] = []

    # 1. Check if text has blocks separated by blank lines
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_text) if b.strip()]

    if len(blocks) > 1:
        for idx, block in enumerate(blocks, start=1):
            block_lines = [l.strip() for l in block.splitlines() if l.strip()]
            if len(block_lines) == 3:
                raw_candidates.append((block_lines[0], block_lines[1], block_lines[2]))
            elif len(block_lines) == 2:
                raw_candidates.append((block_lines[0], block_lines[1], None))
            elif len(block_lines) == 1:
                delim_res = _split_delimited_line(block_lines[0])
                if delim_res:
                    raw_candidates.append(delim_res)
                else:
                    errors.append(f"Block #{idx} has invalid format: '{block_lines[0]}'.")
            elif len(block_lines) > 3 and len(block_lines) % 3 == 0:
                for i in range(0, len(block_lines), 3):
                    raw_candidates.append((block_lines[i], block_lines[i + 1], block_lines[i + 2]))
            else:
                errors.append(
                    f"Block #{idx} has {len(block_lines)} lines (expected 3 lines: username, password, 2fa_key)."
                )
    else:
        # Single block of text
        all_lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

        # Check if lines are delimited individually (e.g. user:pass:2fa)
        delim_matches = [_split_delimited_line(l) for l in all_lines]
        if all(m is not None for m in delim_matches) and len(all_lines) > 0:
            raw_candidates.extend(delim_matches)  # type: ignore
        elif len(all_lines) % 3 == 0:
            for i in range(0, len(all_lines), 3):
                raw_candidates.append((all_lines[i], all_lines[i + 1], all_lines[i + 2]))
        elif len(all_lines) == 2:
            raw_candidates.append((all_lines[0], all_lines[1], None))
        else:
            # Try parsing line-by-line with delimiters
            matched_any = False
            for line_idx, line in enumerate(all_lines, start=1):
                res = _split_delimited_line(line)
                if res:
                    raw_candidates.append(res)
                    matched_any = True
                else:
                    errors.append(f"Line {line_idx} has invalid format: '{line}'.")
            if not matched_any and not raw_candidates:
                errors.append(
                    f"Received {len(all_lines)} lines. Expected 3 lines per account (username, password, 2fa_key)."
                )

    # 2. Validate and normalize each candidate
    valid_creds: List[InstagramCredentials] = []
    seen_usernames: Set[str] = set()

    for u_raw, p_raw, t_raw in raw_candidates:
        u_clean = u_raw.strip().lstrip("@")
        p_clean = p_raw.strip() if p_raw else ""
        t_clean = normalize_totp_secret(t_raw.strip()) if t_raw and t_raw.strip() else None

        if not u_clean:
            errors.append("Encountered entry with missing username.")
            continue
        if not p_clean:
            errors.append(f"Missing password for @{u_clean}.")
            continue

        if t_clean:
            try:
                generate_totp_code(t_clean)
            except Exception:
                errors.append(f"Invalid 2FA authenticator key for @{u_clean}.")
                continue

        u_lower = u_clean.lower()
        if u_lower in seen_usernames:
            errors.append(f"Duplicate username @{u_clean} in submitted batch was skipped.")
            continue

        seen_usernames.add(u_lower)
        valid_creds.append(InstagramCredentials(username=u_clean, password=p_clean, totp_secret=t_clean))

    return valid_creds, errors


def is_instagram_rejection_message(message: str) -> bool:
    """Separate actual login failures from status alerts such as 'being validated'."""
    normalized = " ".join(message.lower().split())
    if not normalized or "being validated" in normalized or "validating" in normalized:
        return False
    return any(marker in normalized for marker in INSTAGRAM_REJECTION_MARKERS)


async def extract_instagram_username(page: Page) -> Optional[str]:
    """Read the profile handle from Instagram's navigation when available."""
    try:
        profile = page.get_by_role("link", name="Profile", exact=True)
        if await profile.count() > 0:
            href = await profile.first.get_attribute("href")
            if href:
                parts = [part for part in href.split("/") if part]
                if len(parts) == 1:
                    return parts[0]

        edit_link = page.locator("a[href*='/accounts/edit/']")
        if await edit_link.count() > 0:
            profile_links = page.locator("a[href^='/']")
            reserved = {"explore", "reels", "direct", "stories", "accounts"}
            for index in range(await profile_links.count()):
                href = await profile_links.nth(index).get_attribute("href") or ""
                parts = [part for part in href.split("/") if part]
                if len(parts) == 1 and parts[0].lower() not in reserved:
                    return parts[0]
    except Exception as exc:
        log_event("debug", f"Could not read Instagram username: {exc}")
    return None


async def verify_instagram_login(page: Page, wait_seconds: int = 5) -> Tuple[bool, Optional[str]]:
    """Verify an Instagram session using auth cookies and visible UI."""
    log_event("info", "Checking the Instagram session...", step="CHECK_INSTAGRAM")

    cookies = await page.context.cookies("https://www.instagram.com")
    cookie_names = {cookie.get("name") for cookie in cookies}
    if "sessionid" in cookie_names:
        username = await extract_instagram_username(page) if "instagram.com" in page.url else None
        log_event(
            "info",
            f"Instagram session is active{f' for @{username}' if username else ''}.",
            step="CHECK_INSTAGRAM",
        )
        return True, username

    if "instagram.com" not in page.url:
        await page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=30000)

    await decline_cookie_prompt(page, step_name="CHECK_INSTAGRAM")

    for _ in range(max(1, wait_seconds * 2)):
        await decline_cookie_prompt(page, step_name="CHECK_INSTAGRAM")
        profile = page.get_by_role("link", name="Profile", exact=True)
        if await profile.count() > 0 and await profile.first.is_visible():
            username = await extract_instagram_username(page)
            return True, username

        login_form = page.locator(f"{INSTAGRAM_USERNAME_INPUT}, {INSTAGRAM_PASSWORD_INPUT}")
        if await login_form.count() > 0 and await login_form.first.is_visible():
            break
        await asyncio.sleep(0.5)

    return False, None


async def _session_username_from_cookies(page: Page, fallback: str) -> Optional[str]:
    cookies = await page.context.cookies("https://www.instagram.com")
    cookie_names = {cookie.get("name") for cookie in cookies}
    return fallback if "sessionid" in cookie_names else None


async def login_instagram(
    page: Page,
    credentials: InstagramCredentials,
    timeout_seconds: int = 60,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """Log in to Instagram and complete authenticator-app 2FA when requested."""
    credentials = credentials.normalized()
    log_event("info", f"Logging in to Instagram as @{credentials.username}...", step="CHECK_INSTAGRAM")

    await page.goto(
        "https://www.instagram.com/accounts/login/",
        wait_until="domcontentloaded",
        timeout=45000,
    )

    # Check for cookie prompt before filling credentials
    await decline_cookie_prompt(page, step_name="CHECK_INSTAGRAM")

    username_input = page.locator(INSTAGRAM_USERNAME_INPUT).first
    password_input = page.locator(INSTAGRAM_PASSWORD_INPUT).first
    try:
        await username_input.wait_for(state="visible", timeout=30000)
        await password_input.wait_for(state="visible", timeout=10000)
        await username_input.fill(credentials.username)
        await password_input.fill(credentials.password)

        login_button = page.get_by_role("button", name="Log in", exact=True)
        if await login_button.count() > 0 and await login_button.first.is_visible():
            await login_button.first.click()
        else:
            submit_button = page.locator("button[type='submit'], input[type='submit']").first
            if await submit_button.count() > 0 and await submit_button.is_visible():
                await submit_button.click()
            else:
                await password_input.press("Enter")
    except Exception as exc:
        return False, None, f"Instagram login form could not be completed: {exc}"

    deadline = time.monotonic() + timeout_seconds
    two_factor_submitted = False

    while time.monotonic() < deadline:
        # Check and decline cookie prompt if presented after credential submission
        if await decline_cookie_prompt(page, step_name="CHECK_INSTAGRAM"):
            log_event("info", "Declined Instagram cookie prompt after login submission.", step="CHECK_INSTAGRAM")

        # Dismiss post-login interstitial prompts ("Save info", "Turn on notifications")
        for dismiss_pat in ("not now", "cancel"):
            try:
                dismiss_btn = page.get_by_role("button", name=re.compile(rf"^\s*{dismiss_pat}\s*$", re.IGNORECASE))
                if await dismiss_btn.count() > 0 and await dismiss_btn.first.is_visible():
                    await dismiss_btn.first.click(timeout=2000)
                    log_event("debug", f"Dismissed Instagram post-login prompt: '{dismiss_pat}'", step="CHECK_INSTAGRAM")
                    break
            except Exception:
                pass

        username = await _session_username_from_cookies(page, credentials.username)
        if username:
            log_event("info", f"Instagram login succeeded for @{username}.", step="CHECK_INSTAGRAM")
            return True, username, None

        error = page.locator("#slfErrorAlert, [role='alert']")
        if await error.count() > 0:
            for index in range(await error.count()):
                candidate = error.nth(index)
                if await candidate.is_visible():
                    message = (await candidate.inner_text()).strip()
                    if is_instagram_rejection_message(message):
                        return False, None, f"Instagram rejected the login: {message}"

        code_input = page.get_by_role("textbox", name="Code", exact=True).first
        if await code_input.count() == 0 or not await code_input.is_visible():
            code_input = page.locator(INSTAGRAM_2FA_INPUT).first
        if not two_factor_submitted and await code_input.count() > 0 and await code_input.is_visible():
            if not credentials.totp_secret:
                return False, None, "Instagram requested 2FA, but no authenticator key was provided."

            remaining = 30 - (int(time.time()) % 30)
            if remaining <= 4:
                await asyncio.sleep(remaining + 1)
            try:
                code = generate_totp_code(credentials.totp_secret)
            except ValueError as exc:
                return False, None, str(exc)

            log_event("info", "Authenticator code generated locally; submitting 2FA.", step="CHECK_INSTAGRAM")
            await code_input.fill(code)
            button = page.get_by_role("button", name="Continue", exact=True)
            if await button.count() == 0 or not await button.first.is_visible():
                button = page.locator("button[type='submit']")
            if await button.count() == 0 or not await button.first.is_visible():
                button = page.get_by_role("button", name="Confirm", exact=False)
            if await button.count() == 0 or not await button.first.is_visible():
                button = page.get_by_role("button", name="Next", exact=False)
            if await button.count() > 0 and await button.first.is_visible():
                await button.first.click()
            else:
                await code_input.press("Enter")
            two_factor_submitted = True

        if "/challenge/" in page.url or "/checkpoint/" in page.url:
            return False, None, "Instagram requires a CAPTCHA or identity check in the automation browser."

        await asyncio.sleep(0.75)

    return False, None, "Instagram login timed out before a signed-in session was detected."
