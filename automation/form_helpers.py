"""Fill and submit Meta's ad-account wizard with adaptive multi-step support."""
import asyncio
import random
import re
from typing import Dict, Optional, Tuple

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from automation.ad_accounts import creation_dialog
from automation.selectors import (
    AD_ACCOUNT_CONFIRM_BUTTON,
    AD_ACCOUNT_DETAILS_NEXT_BUTTON,
    AD_ACCOUNT_TERMS_CHECKBOX,
    AD_ACCOUNT_USAGE_NEXT_BUTTON,
)
from automation.verification import wait_for_creation_success_dialog
from utils.logger import log_event


async def _visible_creation_dialog(page: Page):
    """Find and return the active create ad account dialog with flexible fallbacks."""
    dialog = creation_dialog(page)
    if await dialog.count() > 0 and await dialog.last.is_visible():
        return dialog.last

    # Fallback to any visible modal dialog
    any_dialog = page.locator("div[role='dialog'], [role='dialog'], div[aria-modal='true']")
    if await any_dialog.count() > 0 and await any_dialog.last.is_visible():
        return any_dialog.last

    await dialog.last.wait_for(state="visible", timeout=8000)
    return dialog.last


async def _first_visible(*locators):
    for locator in locators:
        try:
            count = await locator.count()
            for index in range(count):
                candidate = locator.nth(index)
                if await candidate.is_visible():
                    return candidate
        except Exception:
            continue
    return None


async def _name_input(dialog, page: Optional[Page] = None):
    """Find the Ad Account Name input field using multiple resilient locator strategies."""
    # 1. Search within dialog by role textbox
    textbox = dialog.get_by_role("textbox", name=re.compile(r"ad account name|account name|name", re.IGNORECASE))
    if await textbox.count() > 0 and await textbox.first.is_visible():
        return textbox.first

    # 2. Search within dialog by label / placeholder
    by_label = dialog.get_by_label(re.compile(r"ad account name|account name", re.IGNORECASE))
    if await by_label.count() > 0 and await by_label.first.is_visible():
        return by_label.first

    by_ph = dialog.get_by_placeholder(re.compile(r"ad account name|account name", re.IGNORECASE))
    if await by_ph.count() > 0 and await by_ph.first.is_visible():
        return by_ph.first

    # 3. Explicit input names or attributes
    named_input = dialog.locator("input[name='adAccountName'], input[name='name'], input[aria-label*='name' i], input[id*='ad-account-name' i]")
    if await named_input.count() > 0 and await named_input.first.is_visible():
        return named_input.first

    # 4. Any visible text input inside dialog
    any_input = dialog.locator("input[type='text'], input:not([type='radio']):not([type='checkbox']):not([type='hidden'])")
    if await any_input.count() > 0 and await any_input.first.is_visible():
        return any_input.first

    # 5. Global fallback on page if dialog is un-scoped
    if page:
        global_input = page.locator("div[role='dialog'] input[type='text'], input[placeholder*='name' i], input[aria-label*='account name' i]")
        if await global_input.count() > 0 and await global_input.first.is_visible():
            return global_input.first

    return dialog.locator("input").first


async def _dropdown_control(dialog, field_name: str, fallback_index: int):
    """Locate one of Meta's custom Time zone/Currency dropdown controls."""
    label_pattern = re.compile(field_name, re.IGNORECASE)
    semantic = await _first_visible(
        dialog.get_by_role("combobox", name=label_pattern),
        dialog.get_by_label(label_pattern),
        dialog.locator(
            "[role='combobox'], [aria-haspopup='listbox'], [aria-haspopup='menu']"
        ).filter(has_text=label_pattern),
    )
    if semantic is not None:
        return semantic

    value_pattern = (
        re.compile(r"^\s*\(GMT[+-]\d{2}:\d{2}\).+", re.IGNORECASE)
        if "time" in field_name.lower()
        else re.compile(r"^\s*[A-Z]{3}\s*(?:—|–|-)\s*.+")
    )
    value_nodes = dialog.locator("div, button, [role='button'], [tabindex='0']").filter(
        has_text=value_pattern
    )
    for index in range(await value_nodes.count()):
        candidate = value_nodes.nth(index)
        if await candidate.is_visible():
            return candidate

    # Last semantic fallback: in the current Details dialog the first two
    # comboboxes are Time zone and Currency, in that order.
    all_dropdowns = dialog.locator(
        "[role='combobox'], [aria-haspopup='listbox'], [aria-haspopup='menu']"
    )
    if await all_dropdowns.count() > fallback_index:
        return all_dropdowns.nth(fallback_index)
    return None


async def _select_random_dropdown_value(
    page: Page,
    dialog,
    field_name: str,
    fallback_index: int,
    requested_value: Optional[str] = None,
) -> Optional[str]:
    """Open a Meta custom dropdown and choose a visible random option."""
    control = await _dropdown_control(dialog, field_name, fallback_index)
    if control is None:
        raise RuntimeError(f"{field_name} dropdown was not found.")

    try:
        current_text = (await control.inner_text()).strip()
    except Exception:
        current_text = ""

    try:
        await control.click(timeout=5000)
    except Exception:
        await control.click(force=True, timeout=2500)
    await asyncio.sleep(0.35)

    option_locator = page.locator(
        "[role='option'], [role='menuitemradio'], [role='menuitem'], "
        "[role='listbox'] [tabindex='0'], [aria-selected]"
    )
    options = []
    for index in range(await option_locator.count()):
        option = option_locator.nth(index)
        try:
            if not await option.is_visible():
                continue
            text = " ".join((await option.inner_text()).split())
            disabled = (await option.get_attribute("aria-disabled")) == "true"
            selected = (await option.get_attribute("aria-selected")) == "true"
            if not text or disabled or selected or text == current_text:
                continue
            options.append((option, text))
        except Exception:
            continue

    if options:
        if requested_value:
            target = requested_value.casefold()
            matching = [item for item in options if target in item[1].casefold()]
            chosen, chosen_text = random.choice(matching or options)
        else:
            chosen, chosen_text = random.choice(options)
        try:
            await chosen.click(timeout=5000)
        except Exception:
            await chosen.click(force=True, timeout=2500)
        await asyncio.sleep(0.25)
        return chosen_text

    # Keyboard fallback for Meta variants that do not expose role=option.
    # Home establishes a stable start, then a randomized number of ArrowDown
    # presses ensures the retained value is not always Meta's default.
    await page.keyboard.press("Home")
    steps = random.randint(1, 12)
    for _ in range(steps):
        await page.keyboard.press("ArrowDown")
    await page.keyboard.press("Enter")
    await asyncio.sleep(0.25)
    try:
        selected_text = " ".join((await control.inner_text()).split())
        return selected_text or f"Random {field_name} option"
    except Exception:
        return f"Random {field_name} option"


async def fill_ad_account_form(
    page: Page,
    ad_account_name: str,
    target_currency: Optional[str] = None,
    target_timezone: Optional[str] = None,
    selection_result: Optional[Dict[str, str]] = None,
) -> bool:
    """Fill the name and choose a random Time zone and Currency."""
    log_event("info", f"Entering ad account name: '{ad_account_name}'...", step="FILL_ACCOUNT")
    try:
        dialog = await _visible_creation_dialog(page)
        name_input = await _name_input(dialog, page)
        await name_input.wait_for(state="visible", timeout=10000)

        await name_input.click()
        await asyncio.sleep(0.2)
        await name_input.fill("")
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        
        # Fill name
        await name_input.fill(ad_account_name)
        await asyncio.sleep(0.2)

        # Trigger React input and change events explicitly
        try:
            await name_input.evaluate("""(el) => {
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }""")
        except Exception:
            pass

        val = (await name_input.input_value()).strip()
        if val != ad_account_name:
            await name_input.click()
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")
            await name_input.press_sequentially(ad_account_name, delay=30)
            val = (await name_input.input_value()).strip()

        # Blur to trigger field validation
        await page.keyboard.press("Tab")
        await asyncio.sleep(0.3)

        selected_timezone = await _select_random_dropdown_value(
            page,
            dialog,
            "Time zone",
            fallback_index=0,
            requested_value=target_timezone,
        )
        selected_currency = await _select_random_dropdown_value(
            page,
            dialog,
            "Currency",
            fallback_index=1,
            requested_value=target_currency,
        )
        if selection_result is not None:
            selection_result["timezone"] = selected_timezone or "Random Meta option"
            selection_result["currency"] = selected_currency or "Random Meta option"

        log_event(
            "info",
            f"Ad account details ready: name='{ad_account_name}', "
            f"timezone='{selected_timezone}', currency='{selected_currency}'.",
            step="FILL_ACCOUNT",
        )
        return True
    except Exception as exc:
        log_event("error", f"Could not fill the Details dialog: {exc}", step="FILL_ACCOUNT")
        return False


async def validate_ad_account_form(page: Page, expected_name: str) -> Tuple[bool, Optional[str]]:
    """Require the real visible Details dialog, exact name, and an enabled Next/Create button."""
    log_event("info", "Validating the Details step...", step="VERIFY_FORM")
    try:
        dialog = await _visible_creation_dialog(page)
        name_input = await _name_input(dialog, page)
        actual_name = (await name_input.input_value()).strip()
        if actual_name != expected_name:
            return False, f"Ad account name mismatch: expected '{expected_name}', found '{actual_name}'."

        next_button_selectors = [
            page.locator(AD_ACCOUNT_DETAILS_NEXT_BUTTON),
            dialog.get_by_role("button", name=re.compile(r"^(?:next|continue|create(?:\s+ad\s*account)?)$", re.IGNORECASE)),
            dialog.locator("button:has-text('Next'), div[role='button']:has-text('Next'), button:has-text('Continue'), div[role='button']:has-text('Continue'), button:has-text('Create'), div[role='button']:has-text('Create')"),
            page.locator(AD_ACCOUNT_USAGE_NEXT_BUTTON),
            dialog.locator("button[type='submit']"),
        ]

        next_button = await _first_visible(*next_button_selectors)
        if next_button is None:
            return False, "Next or Create button was not found on Details step."

        # Wait up to 3 seconds for React validation to enable the Next button
        is_ready = False
        for _ in range(15):
            is_enabled = await next_button.is_enabled()
            aria_disabled = (await next_button.get_attribute("aria-disabled")) == "true"
            if is_enabled and not aria_disabled:
                is_ready = True
                break
            # Try re-triggering input event if still disabled
            try:
                await name_input.evaluate("""(el) => {
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }""")
            except Exception:
                pass
            await asyncio.sleep(0.2)

        if not is_ready:
            return False, "The Next button is disabled on the Details step."

        invalid = dialog.locator("[aria-invalid='true']")
        for index in range(await invalid.count()):
            if await invalid.nth(index).is_visible():
                return False, "Meta reports an invalid value on the Details step."

        log_event("info", "Details step is valid and ready.", step="VERIFY_FORM")
        return True, None
    except Exception as exc:
        return False, f"The active Create ad account dialog could not be validated: {exc}"


async def _is_selected(control) -> bool:
    try:
        return await control.is_checked()
    except Exception:
        return (await control.get_attribute("aria-checked")) == "true"


async def _wait_for_wizard_dialog(page: Page, pattern: re.Pattern, timeout: int = 20):
    """Wait for a visible wizard dialog whose text identifies the required step."""
    for _ in range(timeout * 2):
        dialogs = page.locator(
            "div[role='dialog'], [role='dialog'], div[aria-modal='true']"
        )
        for index in range(await dialogs.count()):
            dialog = dialogs.nth(index)
            try:
                if await dialog.is_visible() and pattern.search(await dialog.inner_text()):
                    return dialog
            except Exception:
                continue
        await asyncio.sleep(0.5)
    return None


async def _wait_until_enabled(control, timeout: int = 10) -> bool:
    for _ in range(timeout * 4):
        try:
            if (
                await control.is_visible()
                and await control.is_enabled()
                and (await control.get_attribute("aria-disabled")) != "true"
            ):
                return True
        except Exception:
            pass
        await asyncio.sleep(0.25)
    return False


async def _ensure_checked(checkbox) -> bool:
    """Check the terms input and verify Meta retained the checked state."""
    if await _is_selected(checkbox):
        return True
    try:
        await checkbox.check(timeout=5000)
    except Exception:
        try:
            await checkbox.click(timeout=5000)
        except Exception:
            await checkbox.click(force=True, timeout=2500)

    for _ in range(20):
        if await _is_selected(checkbox):
            return True
        await asyncio.sleep(0.25)
    return False


async def submit_ad_account_wizard(
    page: Page,
    click_create: bool = True,
    expected_name: Optional[str] = None,
) -> bool:
    """Complete every wizard stage and return only after strict Meta success."""
    log_event("info", "Starting ad account creation wizard submission...", step="SUBMIT")
    try:
        dialog = await _visible_creation_dialog(page)

        # Details -> Usage
        next_button = await _first_visible(
            page.locator(AD_ACCOUNT_DETAILS_NEXT_BUTTON),
            dialog.get_by_role(
                "button", name=re.compile(r"^\s*next\s*$", re.IGNORECASE)
            ),
            dialog.locator(
                "button:has-text('Next'), div[role='button']:has-text('Next')"
            ),
        )
        if next_button is None:
            raise RuntimeError("Next button not found on Details step.")
        if not await _wait_until_enabled(next_button):
            raise RuntimeError("Next button did not become enabled on Details step.")
        await next_button.click(timeout=8000)

        log_event("info", "Clicked Next on Details step.", step="SUBMIT")

        usage_dialog = await _wait_for_wizard_dialog(
            page,
            re.compile(
                r"(?:select )?who will use this ad account|this ad account will be used for|my business",
                re.IGNORECASE,
            ),
        )
        if usage_dialog is None:
            raise RuntimeError("Usage step did not appear after Details.")
        log_event("info", "Usage step detected.", step="SUBMIT")

        # Meta preselects "My business" on this screen. Do not touch the radio;
        # click only the exact Usage Next surface supplied by the current UI.
        usage_next = await _first_visible(page.locator(AD_ACCOUNT_USAGE_NEXT_BUTTON))
        if usage_next is None or not await _wait_until_enabled(usage_next):
            raise RuntimeError("Next button was unavailable on Usage step.")
        try:
            await usage_next.click(timeout=8000)
        except Exception:
            await usage_next.click(force=True, timeout=4000)
        log_event("info", "Clicked Next on Usage step.", step="SUBMIT")

        # Usage -> Confirm. Do not infer success from this dialog: it contains
        # the account name and a Close button before anything is created.
        confirm_dialog = await _wait_for_wizard_dialog(
            page,
            re.compile(
                r"confirm the ad account|commercial terms|advertising policies",
                re.IGNORECASE,
            ),
        )
        if confirm_dialog is None:
            raise RuntimeError("Confirm step did not appear after Usage.")
        log_event("info", "Confirm step detected.", step="SUBMIT")

        checkbox = await _first_visible(
            page.locator(AD_ACCOUNT_TERMS_CHECKBOX),
            confirm_dialog.locator("input[type='checkbox'], [role='checkbox']"),
        )
        if checkbox is None:
            raise RuntimeError("Commercial Terms checkbox was not found.")
        if not await _ensure_checked(checkbox):
            raise RuntimeError("Commercial Terms checkbox did not stay checked.")
        log_event("info", "Commercial Terms checkbox checked and verified.", step="SUBMIT")

        create_btn = await _first_visible(
            page.locator(AD_ACCOUNT_CONFIRM_BUTTON),
            confirm_dialog.get_by_role(
                "button",
                name=re.compile(r"^\s*create ad account\s*$", re.IGNORECASE),
            ),
            confirm_dialog.locator(
                "button:has-text('Create ad account'), "
                "div[role='button']:has-text('Create ad account')"
            ),
        )
        if create_btn is None or not await _wait_until_enabled(create_btn):
            raise RuntimeError("Create ad account button did not become enabled.")

        if not click_create:
            log_event(
                "info",
                "Dry Run reached the enabled Create ad account button; click skipped.",
                step="SUBMIT",
            )
            return True

        await create_btn.click(timeout=10000)
        log_event(
            "info",
            "Clicked Create ad account; waiting for Meta to finish loading...",
            step="SUBMIT",
        )

        success_dialog = await wait_for_creation_success_dialog(
            page,
            expected_name or "",
            wait_seconds=60,
        )
        if success_dialog is None:
            raise RuntimeError(
                "Meta did not show 'Ad account created successfully' after Create."
            )
        log_event(
            "info",
            "Meta displayed the strict ad-account success screen.",
            step="SUBMIT",
        )
        return True
    except PlaywrightTimeoutError as exc:
        log_event("error", f"The create wizard timed out: {exc}", step="SUBMIT")
        return False
    except Exception as exc:
        log_event("error", f"Could not complete the create wizard: {exc}", step="SUBMIT")
        return False
