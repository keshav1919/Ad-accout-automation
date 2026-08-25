import asyncio
import re
from playwright.async_api import Page

from utils.logger import log_event


BUSINESS_USERS_URL = "https://business.facebook.com/latest/settings/business_users/"
AD_ACCOUNTS_URL = "https://business.facebook.com/latest/settings/ad_accounts"


def _extract_biz_id(url: str) -> str:
    match = re.search(r'business_id=(\d+)', url) or re.search(r'asset_id=(\d+)', url)
    return match.group(1) if match else ""


async def _goto_latest_settings(page: Page, url: str, step: str) -> bool:
    try:
        biz_id = _extract_biz_id(page.url)
        target_url = f"{url}?business_id={biz_id}" if biz_id and "?" not in url else url

        if not page.url.startswith(url.rstrip("/")):
            log_event("info", f"Opening {target_url}", step=step)
            await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)

        # Wait on visible UI instead of fixed multi-second sleeps.
        await page.locator("body").wait_for(state="visible", timeout=5000)
        from browser.helpers import decline_cookie_prompt, dismiss_overlays
        await decline_cookie_prompt(page, step_name=step)
        await dismiss_overlays(page)

        curr_url = page.url.lower()
        return (
            "business.facebook.com" in curr_url
            and ("setting" in curr_url or "ad_account" in curr_url or "ad-account" in curr_url or "business_users" in curr_url)
        )
    except Exception as exc:
        log_event("error", f"Direct Meta settings navigation failed: {exc}", step=step)
        return False


async def is_on_ad_accounts_page(page: Page) -> bool:
    """Check both the canonical URL and current page heading or UI controls."""
    url = page.url.lower()
    if "ad_account" in url or "ad-account" in url or "adaccount" in url:
        return True

    headings = page.get_by_role("heading", name=re.compile(r"ad\s*accounts?", re.IGNORECASE))
    if await headings.count() > 0 and await headings.first.is_visible():
        return True

    triggers = page.locator("button:has-text('Add'), div[role='button']:has-text('Add'), button:has-text('Create')")
    return await triggers.count() > 0 and await triggers.first.is_visible()


async def navigate_to_settings(page: Page) -> bool:
    """Open Business users first, exactly as required by the workflow."""
    log_event("info", "Opening Business users settings directly...", step="OPEN_SETTINGS")
    opened = await _goto_latest_settings(page, BUSINESS_USERS_URL, "OPEN_SETTINGS")
    if not opened:
        # Fallback: Click settings icon or link in sidebar
        settings_links = [
            page.get_by_role("link", name=re.compile(r"settings|business settings", re.IGNORECASE)),
            page.get_by_role("button", name=re.compile(r"settings|business settings", re.IGNORECASE)),
            page.locator("a[href*='/settings'], a[aria-label*='Settings' i]"),
        ]
        for link in settings_links:
            try:
                if await link.count() > 0 and await link.first.is_visible():
                    await link.first.click(timeout=5000)
                    log_event("info", "Clicked Settings link in sidebar.", step="OPEN_SETTINGS")
                    await asyncio.sleep(1.0)
                    return True
            except Exception:
                continue
    return opened


async def navigate_to_ad_accounts(page: Page) -> bool:
    """Open the current Ad accounts route directly."""
    log_event("info", "Opening Ad accounts settings directly...", step="OPEN_AD_ACCOUNTS")
    opened = await _goto_latest_settings(page, AD_ACCOUNTS_URL, "OPEN_AD_ACCOUNTS")
    if not opened or not await is_on_ad_accounts_page(page):
        # Fallback: Click Ad accounts in sidebar menu
        ad_account_nav_items = [
            page.get_by_role("link", name=re.compile(r"^\s*ad\s*accounts?\s*$", re.IGNORECASE)),
            page.get_by_role("treeitem", name=re.compile(r"^\s*ad\s*accounts?\s*$", re.IGNORECASE)),
            page.locator("a[href*='/ad_accounts'], a[href*='/ad-accounts']"),
            page.locator("span, div").filter(has_text=re.compile(r"^\s*ad\s*accounts?\s*$", re.IGNORECASE)),
        ]
        for item in ad_account_nav_items:
            try:
                if await item.count() > 0 and await item.first.is_visible():
                    await item.first.click(timeout=5000)
                    log_event("info", "Clicked Ad accounts in navigation menu.", step="OPEN_AD_ACCOUNTS")
                    await asyncio.sleep(1.5)
                    break
            except Exception:
                continue

    from browser.helpers import dismiss_overlays
    await dismiss_overlays(page)

    try:
        add_button_locators = [
            page.get_by_role("button", name=re.compile(r"^\s*(?:\+\s*)?(?:add|create)(?:\s+(?:a\s+new\s+|an?\s+)?ad\s*accounts?)?\s*$", re.IGNORECASE)),
            page.locator("button[aria-haspopup='menu'], div[role='button'][aria-haspopup='menu']"),
            page.locator("button:has-text('Create ad account'), div[role='button']:has-text('Create ad account')"),
            page.locator("button:has-text('Add an ad account'), div[role='button']:has-text('Add an ad account')"),
            page.locator("button:has-text('Add ad account'), div[role='button']:has-text('Add ad account')"),
            page.get_by_role("button", name="Add"),
        ]
        for loc in add_button_locators:
            if await loc.count() > 0 and await loc.first.is_visible():
                log_event("info", "Ad accounts page is ready with creation trigger.", step="OPEN_AD_ACCOUNTS")
                return True

        # Wait up to 5 seconds for any creation trigger
        for loc in add_button_locators[:3]:
            try:
                await loc.first.wait_for(state="visible", timeout=3000)
                log_event("info", "Ad accounts page is ready with creation trigger.", step="OPEN_AD_ACCOUNTS")
                return True
            except Exception:
                continue

        log_event("info", "Ad accounts page opened.", step="OPEN_AD_ACCOUNTS")
        return await is_on_ad_accounts_page(page)
    except Exception as exc:
        log_event("warning", f"Ad accounts page opened with warning: {exc}", step="OPEN_AD_ACCOUNTS")
        return await is_on_ad_accounts_page(page)
