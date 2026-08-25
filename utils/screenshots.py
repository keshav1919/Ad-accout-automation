"""Safe, bounded screenshot helpers for automation evidence and errors."""
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from playwright.async_api import Page
from .logger import log_event

SCREENSHOTS_DIR = Path(__file__).resolve().parent.parent / "logs" / "screenshots"
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

BILLING_DETAILS_URL = "https://business.facebook.com/latest/billing_hub/accounts/details/"

# Patterns indicating sensitive screens where screenshots must NOT be captured
SENSITIVE_SCREEN_INDICATORS = [
    r"password",
    r"security\s*code",
    r"two-factor",
    r"2-step\s*verification",
    r"checkpoint",
    r"captcha",
    r"confirm\s*your\s*identity",
    r"recovery\s*code",
    r"verify\s*it['’]?s\s*you",
]


async def is_sensitive_screen(page: Page) -> bool:
    """Check if current page contains password, 2FA, CAPTCHA or identity challenges."""
    try:
        url = page.url.lower()
        if "checkpoint" in url or "two_factor" in url or "challenge" in url:
            return True

        # Inspect visible body text instead of the full HTML/JavaScript bundle.
        # Meta bundles commonly contain words such as "password" even when no
        # credential UI is displayed, which would incorrectly block evidence.
        content = await page.locator("body").inner_text(timeout=5000)
        content_lower = content.lower()
        for pattern in SENSITIVE_SCREEN_INDICATORS:
            if re.search(pattern, content_lower):
                return True
        return False
    except Exception:
        return False


async def capture_error_screenshot(page: Optional[Page], step_name: str, error_message: str) -> Optional[str]:
    """
    Capture a screenshot when a step encounters an unexpected error,
    unless the page contains sensitive security/2FA challenges.
    """
    if not page:
        return None

    try:
        # Avoid capturing sensitive screens
        if await is_sensitive_screen(page):
            log_event("info", "Skipping screenshot capture: sensitive security/auth screen detected.", step=step_name)
            return None

        clean_step = re.sub(r'[^a-zA-Z0-9_\-]', '_', step_name).strip('_')
        timestamp_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"{timestamp_str}_{clean_step}.png"
        filepath = SCREENSHOTS_DIR / filename
        meta_filepath = SCREENSHOTS_DIR / f"{timestamp_str}_{clean_step}.json"

        # Capture screenshot
        await page.screenshot(path=str(filepath), full_page=False)

        # Save metadata
        page_title = await page.title()
        url = page.url
        metadata = {
            "timestamp": datetime.now().isoformat(),
            "step": step_name,
            "error": error_message,
            "url": url,
            "title": page_title,
            "screenshot_file": filename,
        }
        with open(meta_filepath, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)

        log_event("warning", f"Saved error screenshot to logs/screenshots/{filename}", step=step_name)
        return str(filepath)
    except Exception as exc:
        log_event("error", f"Failed to capture error screenshot: {exc}", step=step_name)
        return None


async def capture_billing_details_screenshot(page: Optional[Page]) -> Optional[bytes]:
    """Load Meta billing details and return one compressed viewport JPEG.

    The screenshot stays in memory, is limited to the visible viewport, and uses
    moderate JPEG compression so Ultimate-job evidence does not add large files
    or expensive full-page image processing to the worker.
    """
    if not page or page.is_closed():
        return None

    step_name = "BILLING_EVIDENCE"
    try:
        await page.goto(BILLING_DETAILS_URL, wait_until="domcontentloaded", timeout=45000)

        # Meta is an SPA and can keep background requests alive indefinitely.
        # Wait for the normal load event and then give network-idle a short,
        # bounded chance to confirm that the visible billing UI has settled.
        try:
            await page.wait_for_load_state("load", timeout=20000)
        except Exception as exc:
            log_event("debug", f"Billing page load event notice: {exc}", step=step_name)
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            log_event(
                "debug",
                "Billing page kept background requests active; capturing the loaded viewport.",
                step=step_name,
            )

        parsed_url = urlparse(page.url)
        if (
            parsed_url.hostname != "business.facebook.com"
            or "/billing_hub/accounts/details" not in parsed_url.path
        ):
            log_event(
                "warning",
                f"Billing evidence skipped after unexpected redirect to {page.url}",
                step=step_name,
            )
            return None

        if await is_sensitive_screen(page):
            log_event(
                "warning",
                "Billing evidence skipped because Meta displayed a sensitive security screen.",
                step=step_name,
            )
            return None

        screenshot = await page.screenshot(
            type="jpeg",
            quality=55,
            full_page=False,
            animations="disabled",
            caret="hide",
            timeout=15000,
        )
        log_event(
            "info",
            f"Captured compressed billing evidence ({len(screenshot)} bytes).",
            step=step_name,
        )
        return screenshot
    except Exception as exc:
        log_event("error", f"Could not capture billing evidence: {exc}", step=step_name)
        return None
