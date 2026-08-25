"""Browser Session Manager singleton."""
import asyncio
from pathlib import Path
from typing import Optional
from playwright.async_api import BrowserContext, Page, Playwright
from .chrome import launch_chrome_context, close_chrome_context
from utils.logger import log_event


class BrowserSession:
    """Manages active persistent browser lifecycle and pages."""

    def __init__(self, user_data_dir: Optional[Path] = None):
        self._user_data_dir = user_data_dir
        self._pw: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._context_closed: bool = False
        self._lock = asyncio.Lock()

    def _mark_context_closed(self, closed_context: BrowserContext):
        """Remember browser-window closure so the next run launches a new context."""
        if self._context is closed_context:
            self._context_closed = True
            self._page = None

    @property
    def is_active(self) -> bool:
        """Check if browser context is running and accessible."""
        if not self._context or self._context_closed:
            return False
        try:
            _ = self._context.pages
            return True
        except Exception:
            return False

    async def get_or_create_context(self) -> BrowserContext:
        """Return existing context or launch a new persistent Chrome context."""
        async with self._lock:
            if self._context is None or self._context_closed:
                old_pw, old_context = self._pw, self._context
                self._pw = None
                self._context = None
                self._page = None
                self._context_closed = False
                if old_pw or old_context:
                    await close_chrome_context(old_pw, old_context)
                self._pw, self._context = await launch_chrome_context(user_data_dir=self._user_data_dir)
                launched_context = self._context
                launched_context.on(
                    "close",
                    lambda *_: self._mark_context_closed(launched_context),
                )
            return self._context

    async def get_or_create_page(self) -> Page:
        """Return the active page or open a fresh page in context."""
        for attempt in range(2):
            context = await self.get_or_create_context()

            # Check if existing page is still open and responsive.
            if self._page is not None:
                try:
                    if not self._page.is_closed():
                        await self._page.title()
                        return self._page
                except Exception:
                    self._page = None

            try:
                open_pages = [candidate for candidate in context.pages if not candidate.is_closed()]
                if open_pages:
                    self._page = open_pages[0]
                    await self._page.title()
                    return self._page

                self._page = await context.new_page()
                return self._page
            except Exception as exc:
                if attempt == 1:
                    raise
                log_event(
                    "warning",
                    f"Cached automation browser was closed; launching a fresh context: {exc}",
                    step="BROWSER_INIT",
                )
                await self.close()

        raise RuntimeError("Could not create an automation browser page.")

    async def navigate_to(self, url: str, wait_until: str = "domcontentloaded") -> Page:
        """Navigate active page to URL with safe waiting."""
        page = await self.get_or_create_page()
        log_event("debug", f"Navigating browser to {url}...", step="BROWSER_NAV")
        try:
            await page.goto(url, wait_until=wait_until, timeout=45000)
        except Exception as exc:
            log_event("warning", f"Navigation to {url} had partial timeout/notice: {exc}", step="BROWSER_NAV")
        return page

    async def clear_automation_session(self, page: Optional[Page] = None, show_login: bool = True) -> Page:
        """Clear Meta/Instagram auth data only inside the dedicated automation profile."""
        context = await self.get_or_create_context()
        active_page = (
            page
            if page and not page.is_closed() and any(candidate is page for candidate in context.pages)
            else await self.get_or_create_page()
        )

        # This context uses data/chrome-profile (or CHROME_USER_DATA_DIR), never the
        # user's normal Chrome profile. Clearing all cookies is therefore isolated.
        await context.clear_cookies()
        await context.clear_permissions()

        for origin in (
            "https://www.instagram.com",
            "https://www.facebook.com",
            "https://business.facebook.com",
        ):
            try:
                cdp = await context.new_cdp_session(active_page)
                await cdp.send(
                    "Storage.clearDataForOrigin",
                    {"origin": origin, "storageTypes": "all"},
                )
                await cdp.detach()
            except Exception as exc:
                log_event("debug", f"Could not clear all storage for {origin}: {exc}", step="SESSION_CLEAR")

        if show_login:
            try:
                await active_page.goto(
                    "https://www.instagram.com/accounts/login/",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
            except Exception as exc:
                log_event("warning", f"Instagram login page opened with a notice: {exc}", step="SESSION_CLEAR")

        log_event(
            "info",
            "Automation browser session cleared; normal Chrome data was not touched.",
            step="SESSION_CLEAR",
        )
        return active_page

    async def close(self):
        """Close browser context and clean up Playwright."""
        async with self._lock:
            pw, context = self._pw, self._context
            self._page = None
            self._context = None
            self._pw = None
            self._context_closed = False
            if pw or context:
                await close_chrome_context(pw, context)


# Global session singleton
browser_session = BrowserSession()
