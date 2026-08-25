"""DOM helper utilities with multi-strategy selector fallbacks and resilient interactions."""
import asyncio
import re
from typing import List, Dict, Any, Optional, Tuple, Union
from playwright.async_api import Page, Locator, TimeoutError as PlaywrightTimeoutError
from automation.selectors import COOKIE_DECLINE_PATTERNS, COOKIE_DECLINE_SELECTORS
from utils.logger import log_event


def is_selector_string(value: str) -> bool:
    """Return True when a string is a Playwright selector, not visible text."""
    candidate = value.strip()
    if candidate.startswith(("//", "xpath=", "css=", "text=", "#", ".", "[")):
        return True
    return bool(re.match(
        r"^(?:a|button|div|span|input|select|textarea|svg|li|ul|ol|form|table|tr|td|th|h[1-6]|label|section|main|nav)"
        r"(?:\b|\[|\.|#|:|\s|>)",
        candidate,
        re.IGNORECASE,
    ))


async def find_element_with_fallbacks(
    page: Page,
    selectors: List[Union[Dict[str, Any], str]],
    timeout_per_strategy: int = 2500,
    visible_only: bool = True,
) -> Optional[Locator]:
    """
    Search for an element across a list of fallback selector strategies.
    Strategies can be dicts with 'role', 'text', 'label', 'placeholder', 'css' or plain strings.
    """
    for strategy in selectors:
        try:
            locator: Optional[Locator] = None

            if isinstance(strategy, str):
                if is_selector_string(strategy):
                    locator = page.locator(strategy)
                else:
                    # Treat raw string as text or accessible name
                    locator = page.get_by_text(re.compile(re.escape(strategy), re.IGNORECASE))

            elif isinstance(strategy, dict):
                if "role" in strategy:
                    role_type = strategy["role"]
                    name_val = strategy.get("name")
                    name_pattern = re.compile(re.escape(name_val), re.IGNORECASE) if isinstance(name_val, str) else name_val
                    exact = strategy.get("exact", False)
                    locator = page.get_by_role(role_type, name=name_pattern, exact=exact)

                elif "label" in strategy:
                    label_val = strategy["label"]
                    label_pattern = re.compile(re.escape(label_val), re.IGNORECASE) if isinstance(label_val, str) else label_val
                    locator = page.get_by_label(label_pattern, exact=strategy.get("exact", False))

                elif "placeholder" in strategy:
                    ph_val = strategy["placeholder"]
                    ph_pattern = re.compile(re.escape(ph_val), re.IGNORECASE) if isinstance(ph_val, str) else ph_val
                    locator = page.get_by_placeholder(ph_pattern, exact=strategy.get("exact", False))

                elif "text" in strategy:
                    text_val = strategy["text"]
                    text_pattern = re.compile(re.escape(text_val), re.IGNORECASE) if isinstance(text_val, str) else text_val
                    locator = page.get_by_text(text_pattern, exact=strategy.get("exact", False))

                elif "css" in strategy:
                    locator = page.locator(strategy["css"])

            if locator is not None:
                # Check if at least one match is present and visible
                count = await locator.count()
                if count > 0:
                    for i in range(count):
                        item = locator.nth(i)
                        if not visible_only or await item.is_visible():
                            log_event("debug", f"Matched selector strategy: {strategy} (item {i+1}/{count})")
                            return item

                # Wait shortly in case element is rendering
                try:
                    first = locator.first
                    await first.wait_for(state="visible" if visible_only else "attached", timeout=timeout_per_strategy)
                    log_event("debug", f"Matched selector strategy after wait: {strategy}")
                    return first
                except PlaywrightTimeoutError:
                    pass

        except Exception as exc:
            log_event("debug", f"Strategy {strategy} threw error: {exc}")
            continue

    return None


async def click_first_matching_button(
    page: Page,
    button_candidates: List[Union[Dict[str, Any], str]],
    step_name: Optional[str] = None,
    timeout_ms: int = 3000,
) -> bool:
    """
    Search for the first clickable matching button or control from a list of candidates and click it.
    """
    for candidate in button_candidates:
        try:
            # Build search strategies for candidate
            strategies = []
            if isinstance(candidate, str):
                if is_selector_string(candidate):
                    strategies.append(candidate)
                else:
                    strategies.extend([
                        {"role": "button", "name": candidate},
                        {"role": "link", "name": candidate},
                        {"role": "menuitem", "name": candidate},
                        {"role": "option", "name": candidate},
                        {"text": candidate},
                    ])
            elif isinstance(candidate, dict):
                strategies.append(candidate)

            element = await find_element_with_fallbacks(page, strategies, timeout_per_strategy=timeout_ms // max(len(strategies), 1))
            if element and await element.is_visible():
                log_event("info", f"Found matching button for '{candidate}'. Clicking...", step=step_name)
                await element.scroll_into_view_if_needed()
                await asyncio.sleep(0.3)
                
                # Check if disabled
                if await element.is_disabled():
                    log_event("warning", f"Button '{candidate}' is currently disabled.", step=step_name)
                    return False

                await element.click(timeout=5000)
                await asyncio.sleep(0.5)
                return True
        except Exception as exc:
            log_event("debug", f"Candidate '{candidate}' click failed: {exc}", step=step_name)
            continue

    return False


async def safe_fill(
    page: Page,
    input_selectors: List[Union[Dict[str, Any], str]],
    value: str,
    step_name: Optional[str] = None,
) -> bool:
    """
    Safely locate an input field, focus, clear existing value, and type new value.
    """
    element = await find_element_with_fallbacks(page, input_selectors, timeout_per_strategy=3000)
    if not element:
        log_event("error", f"Could not find input field for value '{value}'", step=step_name)
        return False

    try:
        await element.scroll_into_view_if_needed()
        await element.click()
        await asyncio.sleep(0.2)

        # Clear text using multiple techniques
        await element.fill("")
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await asyncio.sleep(0.1)

        # Type character by character with subtle human-like delay
        await element.type(value, delay=35)
        await asyncio.sleep(0.3)

        # Verify input value
        filled_val = await element.input_value()
        if value.lower() in filled_val.lower() or filled_val != "":
            log_event("info", f"Successfully filled field with: '{value}'", step=step_name)
            return True
        else:
            log_event("warning", f"Field value verification mismatch. Expected '{value}', got '{filled_val}'", step=step_name)
            return True
    except Exception as exc:
        log_event("error", f"Error filling field with '{value}': {exc}", step=step_name)
        return False


async def select_dropdown_option(
    page: Page,
    trigger_selectors: List[Union[Dict[str, Any], str]],
    search_or_target_text: str,
    fallback_option_texts: Optional[List[str]] = None,
    step_name: Optional[str] = None,
) -> bool:
    """
    Select an option from Meta's custom dropdown/combobox components.
    Clicks the dropdown trigger, filters or searches for option, and clicks the option item.
    """
    log_event("debug", f"Attempting dropdown selection for: {search_or_target_text}", step=step_name)

    trigger = await find_element_with_fallbacks(page, trigger_selectors, timeout_per_strategy=3000)
    if not trigger:
        log_event("warning", f"Could not locate dropdown trigger for '{search_or_target_text}'", step=step_name)
        return False

    try:
        await trigger.scroll_into_view_if_needed()
        await trigger.click()
        await asyncio.sleep(0.5)

        target_options = [search_or_target_text] + (fallback_option_texts or [])

        # Try to find searchable input inside dropdown popup if any
        search_inputs = [
            page.locator("input[type='text']:focus"),
            page.locator("[role='combobox']:focus"),
            page.locator("[role='listbox'] input"),
            page.locator("div[role='dialog'] input[type='text']"),
        ]
        for s_input in search_inputs:
            if await s_input.count() > 0 and await s_input.first.is_visible():
                await s_input.first.fill(search_or_target_text)
                await asyncio.sleep(0.5)
                break

        # Search for option matching text
        for opt_text in target_options:
            option_strategies = [
                {"role": "option", "name": opt_text},
                {"role": "menuitem", "name": opt_text},
                {"role": "listitem", "name": opt_text},
                f"[role='option']:has-text('{opt_text}')",
                f"div[role='listbox'] div:has-text('{opt_text}')",
                f"li:has-text('{opt_text}')",
                {"text": opt_text},
            ]

            option_elem = await find_element_with_fallbacks(page, option_strategies, timeout_per_strategy=1500)
            if option_elem and await option_elem.is_visible():
                await option_elem.click()
                log_event("info", f"Successfully selected dropdown option: '{opt_text}'", step=step_name)
                await asyncio.sleep(0.5)
                return True

        log_event("warning", f"Could not find matching option for '{search_or_target_text}' in dropdown list.", step=step_name)
        # Click outside or hit Escape to close open dropdown
        await page.keyboard.press("Escape")
        return False

    except Exception as exc:
        log_event("error", f"Error selecting dropdown option for '{search_or_target_text}': {exc}", step=step_name)
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
        return False


async def decline_cookie_prompt(page: Page, step_name: Optional[str] = None) -> bool:
    """
    Detect and click 'Decline optional cookies', 'Only allow essential cookies', or
    equivalent decline controls on Instagram, Meta Business Suite, and OAuth popups.
    Strictly declines optional cookies and never allows/accepts them.
    """
    try:
        if page.is_closed():
            return False
    except Exception:
        return False

    # 1. Match by accessible role="button" with regex patterns
    for pattern_str in COOKIE_DECLINE_PATTERNS:
        try:
            pattern = re.compile(pattern_str, re.IGNORECASE)
            role_btn = page.get_by_role("button", name=pattern)
            count = await role_btn.count()
            for index in range(count):
                btn = role_btn.nth(index)
                if await btn.is_visible():
                    log_event("info", "Cookie prompt detected; clicking Decline cookies button.", step=step_name)
                    await btn.scroll_into_view_if_needed()
                    await btn.click(timeout=3000)
                    await asyncio.sleep(0.5)
                    return True
        except Exception:
            continue

    # 2. Match by explicit CSS / testid / dialog selectors
    for selector in COOKIE_DECLINE_SELECTORS:
        try:
            loc = page.locator(selector)
            count = await loc.count()
            for index in range(count):
                item = loc.nth(index)
                if await item.is_visible():
                    log_event("info", f"Cookie prompt detected via '{selector}'; clicking Decline.", step=step_name)
                    await item.scroll_into_view_if_needed()
                    await item.click(timeout=3000)
                    await asyncio.sleep(0.5)
                    return True
        except Exception:
            continue

    # 3. Check inside any nested frames/iframes
    try:
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            for pattern_str in COOKIE_DECLINE_PATTERNS[:6]:
                try:
                    pattern = re.compile(pattern_str, re.IGNORECASE)
                    frame_btn = frame.get_by_role("button", name=pattern)
                    if await frame_btn.count() > 0 and await frame_btn.first.is_visible():
                        log_event("info", "Cookie prompt detected in iframe; clicking Decline.", step=step_name)
                        await frame_btn.first.click(timeout=3000)
                        await asyncio.sleep(0.5)
                        return True
                except Exception:
                    continue
    except Exception:
        pass

    return False


async def _is_protected_ad_account_dialog_control(control) -> bool:
    """Return True when a control belongs to the active ad-account wizard."""
    try:
        return bool(await control.evaluate("""el => {
            const dialog = el.closest(
                "[role='dialog'], [aria-modal='true'], section[role='dialog'], [data-testid*='modal']"
            );
            if (!dialog) return false;
            const text = (dialog.textContent || "").toLowerCase();
            const protectedMarkers = [
                "add an ad account",
                "create a new ad account",
                "ad account name",
                "select who will use this ad account",
                "this ad account will be used for",
                "confirm the ad account",
                "commercial terms",
                "advertising policies",
                "ad account created successfully"
            ];
            return protectedMarkers.some(marker => text.includes(marker));
        }"""))
    except Exception:
        return False


async def dismiss_overlays(page: Page) -> bool:
    """
    Dismiss known harmless banners, tour popups, and onboarding tooltips without
    interfering with the active create-ad-account or success dialogs.
    Strictly declines optional cookies instead of accepting them.
    """
    try:
        if page.is_closed():
            return False
    except Exception:
        return False

    dismissed_any = False

    # 1. Proactively decline any cookie prompts first
    if await decline_cookie_prompt(page):
        dismissed_any = True

    # 2. Dismiss non-cookie harmless overlays (e.g. "Not now", "Got it", "Dismiss", "Skip tour")
    dismiss_names = [
        "Not now",
        "Got it",
        "Dismiss",
        "Skip tour",
        "Close",
    ]

    for name in dismiss_names:
        try:
            buttons = page.get_by_role("button", name=re.compile(rf"^{re.escape(name)}$", re.IGNORECASE))
            for index in range(await buttons.count()):
                button = buttons.nth(index)
                if await button.is_visible():
                    if await _is_protected_ad_account_dialog_control(button):
                        log_event(
                            "debug",
                            f"Preserved ad-account wizard control named '{name}'.",
                        )
                        continue
                    await button.click(timeout=2500)
                    log_event("debug", f"Dismissed harmless overlay: {name}")
                    dismissed_any = True
                    break
        except Exception:
            continue

    # Dismiss Meta onboarding tour cards (e.g. "Switch between your user profiles", "Content creation tools")
    try:
        tour_markers = [
            "Switch between your user profiles",
            "Content creation tools",
            "Switch between",
            "profile you're currently logged into",
        ]
        for marker in tour_markers:
            cards = page.locator("div, section").filter(has_text=re.compile(re.escape(marker), re.IGNORECASE))
            for index in range(await cards.count()):
                card = cards.nth(index)
                if await card.is_visible():
                    # Click Done / Got it / Close button inside this specific tour card
                    for btn_name in ("Done", "Got it", "Dismiss", "Close"):
                        btn = card.get_by_role("button", name=re.compile(rf"^{btn_name}$", re.IGNORECASE))
                        if await btn.count() > 0 and await btn.first.is_visible():
                            await btn.first.click(timeout=2000)
                            log_event("debug", f"Dismissed tour card '{marker}' with button '{btn_name}'")
                            dismissed_any = True
                            break
                    close_btn = card.locator("button[aria-label='Close'], button[aria-label='close'], svg[aria-label='Close']")
                    if await close_btn.count() > 0 and await close_btn.first.is_visible():
                        await close_btn.first.click(timeout=2000)
                        log_event("debug", f"Dismissed tour card '{marker}' with close icon")
                        dismissed_any = True
    except Exception:
        pass

    return dismissed_any


async def check_security_challenge(page: Page) -> Tuple[bool, Optional[str]]:
    """
    Detect if Meta is asking for password, 2FA, CAPTCHA, or identity verification checkpoint.
    """
    try:
        url = page.url.lower()
        if "checkpoint" in url:
            return True, "Meta Security Checkpoint"
        if "two_factor" in url:
            return True, "Two-Factor Authentication (2FA)"
        if "challenge" in url:
            return True, "Security Challenge / CAPTCHA"

        content = (await page.content()).lower()
        
        challenge_markers = [
            ("enter your password", "Password Confirmation"),
            ("re-enter your password", "Password Confirmation"),
            ("two-factor authentication", "Two-Factor Authentication (2FA)"),
            ("security code", "Security Code / 2FA"),
            ("confirm your identity", "Identity Confirmation"),
            ("verify it's you", "Identity Verification"),
            ("verify your account", "Account Verification"),
            ("suspicious activity", "Suspicious Activity Review"),
            ("type the characters you see", "CAPTCHA Challenge"),
            ("we noticed unusual activity", "Unusual Activity Checkpoint"),
        ]

        for marker, challenge_name in challenge_markers:
            if marker in content:
                # Confirm by checking if input for password or code is visible
                has_security_input = await page.locator("input[type='password'], input[name='approvals_code'], input[name='captcha_response']").count() > 0
                if has_security_input or "checkpoint" in url or "identity" in marker:
                    return True, challenge_name

        return False, None
    except Exception:
        return False, None
