"""Business Portfolio and Meta Business Suite Onboarding handlers."""
import asyncio
import re
from typing import Optional, Tuple
from playwright.async_api import Page
from browser.helpers import (
    find_element_with_fallbacks,
    click_first_matching_button,
    dismiss_overlays,
)
from automation.selectors import (
    BUSINESS_SETUP_BUTTONS,
    BUSINESS_PORTFOLIO_SELECTORS,
)
from utils.logger import log_event


async def extract_business_info(page: Page) -> Tuple[Optional[str], Optional[str]]:
    """
    Attempt to extract the current Business Portfolio Name and Business ID from Meta's UI.
    """
    business_name: Optional[str] = None
    business_id: Optional[str] = None

    try:
        # Check portfolio switchers or headings
        portfolio_buttons = page.locator("button[aria-label*='Business portfolio' i], button[aria-label*='Business account' i], div[role='banner'] button")
        if await portfolio_buttons.count() > 0:
            text = (await portfolio_buttons.first.text_content() or "").strip()
            if text and "business" not in text.lower() and len(text) < 60:
                business_name = text

        # Check URL for business_id parameter
        url = page.url
        id_match = re.search(r'business_id=(\d+)', url) or re.search(r'/business_settings/\?business_id=(\d+)', url) or re.search(r'/settings/\?business_id=(\d+)', url)
        if id_match:
            business_id = id_match.group(1)

        # Check page text for ID
        if not business_id:
            body_text = await page.content()
            id_text_match = re.search(r'Business\s*Account\s*ID:\s*(\d{10,20})', body_text, re.IGNORECASE) or re.search(r'Business\s*Portfolio\s*ID:\s*(\d{10,20})', body_text, re.IGNORECASE)
            if id_text_match:
                business_id = id_text_match.group(1)

    except Exception as exc:
        log_event("debug", f"Error extracting business info: {exc}")

    return business_name, business_id


async def handle_business_onboarding(page: Page) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Handle normal Meta Business portfolio onboarding or selection.
    """
    log_event("info", "Checking Business Portfolio onboarding status...", step="BUSINESS_SETUP")
    await dismiss_overlays(page)

    # Check if onboarding / setup prompt is displayed
    setup_clicked = await click_first_matching_button(
        page, 
        BUSINESS_SETUP_BUTTONS, 
        step_name="BUSINESS_SETUP", 
        timeout_ms=2000
    )
    if setup_clicked:
        log_event("info", "Progressed business setup step.", step="BUSINESS_SETUP")
        await asyncio.sleep(2)
        await dismiss_overlays(page)

    # Click through follow-up setup dialogs if any (e.g. Next / Continue / Get Started)
    for _ in range(2):
        progressed = await click_first_matching_button(
            page, 
            ["Get Started", "Get started", "Continue", "Next", "Done", "Save"], 
            step_name="BUSINESS_SETUP", 
            timeout_ms=1500
        )
        if progressed:
            await asyncio.sleep(1.5)
            await dismiss_overlays(page)
        else:
            break

    biz_name, biz_id = await extract_business_info(page)
    if biz_name or biz_id:
        log_event("info", f"Active Business Portfolio: {biz_name or 'Default Portfolio'} (ID: {biz_id or 'N/A'})", step="BUSINESS_SETUP")

    return True, biz_name, biz_id
