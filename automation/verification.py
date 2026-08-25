"""Verify Meta creation success, capture the ID, and close the success dialog."""
import asyncio
import re
from typing import Any, Dict, Optional, Tuple

from playwright.async_api import Locator, Page

from automation.navigation import AD_ACCOUNTS_URL
from automation.selectors import AD_ACCOUNT_ID_PATTERNS
from utils.logger import log_event


def is_strict_creation_success_text(text: str, expected_name: str) -> bool:
    """Accept only Meta's completed-creation wording, never Confirm-step copy."""
    normalized = " ".join((text or "").split()).casefold()
    expected = " ".join((expected_name or "").split()).casefold()
    if "ad account created successfully" in normalized:
        return True
    return bool(
        expected
        and expected in normalized
        and "has been created and added to" in normalized
    )


async def find_creation_success_dialog(
    page: Page,
    expected_name: str,
) -> Optional[Locator]:
    """Return the visible success dialog only after creation has completed."""
    dialogs = page.locator(
        "div[role='dialog'], [role='dialog'], div[aria-modal='true'], "
        "div[data-testid*='modal']"
    )
    for index in range(await dialogs.count()):
        dialog = dialogs.nth(index)
        try:
            if not await dialog.is_visible():
                continue
            if is_strict_creation_success_text(await dialog.inner_text(), expected_name):
                return dialog
        except Exception:
            continue
    return None


async def wait_for_creation_success_dialog(
    page: Page,
    expected_name: str,
    wait_seconds: int = 60,
) -> Optional[Locator]:
    """Wait through Meta's loading phase for a strict success dialog."""
    for _ in range(wait_seconds * 2):
        dialog = await find_creation_success_dialog(page, expected_name)
        if dialog is not None:
            return dialog

        # Fail promptly on an explicit creation error, but ignore ordinary
        # Confirm-step text while the request is loading.
        try:
            visible_dialogs = page.locator(
                "div[role='dialog'], [role='dialog'], div[aria-modal='true']"
            )
            for index in range(await visible_dialogs.count()):
                candidate = visible_dialogs.nth(index)
                if not await candidate.is_visible():
                    continue
                text = " ".join((await candidate.inner_text()).split()).casefold()
                if any(
                    marker in text
                    for marker in (
                        "couldn't create",
                        "could not create",
                        "unable to create",
                        "something went wrong",
                        "please try again",
                    )
                ):
                    log_event(
                        "error",
                        f"Meta reported an ad-account creation error: {text[:240]}",
                        step="VERIFY_SUCCESS",
                    )
                    return None
        except Exception:
            pass

        await asyncio.sleep(0.5)
    return None


async def extract_ad_account_id(page: Page, scope: Optional[Locator] = None) -> Optional[str]:
    """Extract an ID only from a confirmed success dialog or matching account row or URL."""
    try:
        # Check URL query params first if url is a string
        url = getattr(page, "url", None)
        if isinstance(url, str):
            url_match = re.search(r'(?:ad_account_id|account_id|act)=(\d{8,25})', url)
            if url_match:
                account_id = url_match.group(1)
                log_event("info", f"Captured Ad Account ID from URL: {account_id}", step="VERIFY_SUCCESS")
                return account_id

        text = await scope.inner_text() if scope is not None else await page.locator("body").inner_text()
        for pattern in AD_ACCOUNT_ID_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                account_id = match.group(1)
                log_event("info", f"Captured Ad Account ID: {account_id}", step="VERIFY_SUCCESS")
                return account_id
    except Exception as exc:
        log_event("debug", f"Could not extract ad account ID: {exc}")
    return None


def _result(expected_name: str, account_id: Optional[str], verified: bool) -> Dict[str, Any]:
    return {
        "ad_account_name": expected_name,
        "ad_account_id": account_id or "Verified in Business Suite",
        "currency": "Meta default",
        "timezone": "Meta default",
        "verified": verified,
    }


async def verify_ad_account_creation(
    page: Page,
    expected_name: str,
    wait_seconds: int = 18,
) -> Tuple[bool, Dict[str, Any]]:
    """Require Meta's actual success dialog, then click Done."""
    log_event("info", f"Waiting for Meta to confirm '{expected_name}'...", step="VERIFY_SUCCESS")
    dialog = await wait_for_creation_success_dialog(page, expected_name, wait_seconds)
    if dialog is not None:
        account_id = await extract_ad_account_id(page, dialog)
        done_btn = dialog.get_by_role(
            "button", name=re.compile(r"^\s*done\s*$", re.IGNORECASE)
        )
        if await done_btn.count() == 0:
            done_btn = dialog.locator(
                "button:has-text('Done'), div[role='button']:has-text('Done')"
            )
        if await done_btn.count() > 0 and await done_btn.first.is_visible():
            try:
                await done_btn.first.click(timeout=4000)
            except Exception:
                await done_btn.first.click(force=True, timeout=2000)
            log_event("info", "Clicked Done on Meta's success dialog.", step="VERIFY_SUCCESS")
        result = _result(expected_name, account_id, True)
        log_event("info", f"AD ACCOUNT CREATED SUCCESSFULLY: {expected_name}", step="VERIFY_SUCCESS")
        return True, result

    log_event(
        "warning",
        "Meta did not show the 'Ad account created successfully' dialog in time.",
        step="VERIFY_SUCCESS",
    )
    return False, _result(expected_name, None, False)


async def verify_account_exists_after_timeout(page: Page, target_name: str) -> Tuple[bool, Optional[str]]:
    """Reopen Ad accounts and look for an exact matching row before allowing a retry."""
    log_event("info", f"Checking the account list for '{target_name}'...", step="RECOVERY")
    try:
        await page.goto(AD_ACCOUNTS_URL, wait_until="domcontentloaded", timeout=30000)
        rows = page.locator("table tr, div[role='row']").filter(
            has_text=re.compile(rf"\b{re.escape(target_name)}\b", re.IGNORECASE)
        )
        await rows.first.wait_for(state="visible", timeout=10000)
        account_id = await extract_ad_account_id(page, rows.first)
        log_event("info", f"Confirmed '{target_name}' in the Ad accounts list.", step="RECOVERY")
        return True, account_id
    except Exception as exc:
        log_event("warning", f"Account was not confirmed in the list: {exc}", step="RECOVERY")
        return False, None
