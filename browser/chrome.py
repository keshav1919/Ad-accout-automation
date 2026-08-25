"""Persistent Google Chrome context launcher using Playwright."""
import os
from pathlib import Path
from typing import Optional, Tuple
from playwright.async_api import async_playwright, BrowserContext, Playwright
from utils.logger import log_event
from dotenv import load_dotenv

load_dotenv()


def get_user_data_dir() -> Path:
    """Resolve Chrome persistent user data directory."""
    custom_dir = os.getenv("CHROME_USER_DATA_DIR", "data/chrome-profile")
    path = Path(custom_dir)
    if not path.is_absolute():
        base_dir = Path(__file__).resolve().parent.parent
        path = base_dir / custom_dir
    path = path.resolve()

    # Session cleanup must never be able to target the user's everyday Chrome
    # profile, even if CHROME_USER_DATA_DIR is configured incorrectly.
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        normal_chrome_dir = (Path(local_app_data) / "Google" / "Chrome" / "User Data").resolve()
        if path == normal_chrome_dir or normal_chrome_dir in path.parents:
            raise ValueError(
                "CHROME_USER_DATA_DIR cannot point to the normal Chrome User Data folder. "
                "Use the dedicated data/chrome-profile directory."
            )
    path.mkdir(parents=True, exist_ok=True)
    return path


async def launch_chrome_context(
    user_data_dir: Optional[Path] = None,
    headless: Optional[bool] = None,
) -> Tuple[Playwright, BrowserContext]:
    """
    Launch a persistent Chrome browser context.
    Uses Google Chrome channel with realistic user profile args.
    """
    profile_dir = user_data_dir or get_user_data_dir()
    is_headless = headless if headless is not None else (os.getenv("HEADLESS", "false").lower() == "true")
    channel = os.getenv("CHROME_CHANNEL", "chrome")

    log_event("info", f"Launching persistent Chrome context from profile: {profile_dir.as_posix()}", step="BROWSER_INIT")

    pw = await async_playwright().start()

    # Browser launch arguments tailored for stability and normal interactive use
    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
        "--start-maximized",
        "--disable-features=IsolateOrigins,site-per-process",
        "--password-store=basic",
        "--disable-notifications",
        "--deny-permission-prompts",
    ]

    try:
        # Try launching with Google Chrome channel
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            channel=channel,
            headless=is_headless,
            viewport=None,  # Allows window to use actual maximized size
            args=args,
            slow_mo=25,
        )
        log_event("info", f"Persistent Google Chrome context launched successfully (channel: {channel}).", step="BROWSER_INIT")
        return pw, context
    except Exception as exc:
        log_event("warning", f"Failed with channel '{channel}': {exc}. Falling back to default chromium bundle...", step="BROWSER_INIT")
        # Fallback to bundled chromium if Google Chrome is not installed
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=is_headless,
            viewport=None,
            args=args,
            slow_mo=25,
        )
        log_event("info", "Chromium persistent context launched successfully.", step="BROWSER_INIT")
        return pw, context


async def close_chrome_context(pw: Optional[Playwright], context: Optional[BrowserContext]):
    """Close the persistent browser context and stop Playwright cleanly."""
    if context:
        try:
            await context.close()
        except Exception:
            pass
    if pw:
        try:
            await pw.stop()
        except Exception:
            pass
    log_event("info", "Browser context closed cleanly.", step="BROWSER_CLOSE")
