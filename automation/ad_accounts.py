"""Ad Accounts page actions for Meta's current creation dialog."""
import asyncio
import re
from typing import Set

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from browser.helpers import dismiss_overlays
from utils.logger import log_event


def creation_dialog(page: Page):
    """Return the dialog/modal that contains Meta's create-ad-account form (with name input)."""
    dialogs = page.locator("div[role='dialog'], [role='dialog'], div[aria-modal='true'], section[role='dialog'], div[data-testid*='modal'], div[class*='Modal']")
    # Only match dialogs that are actual form dialogs or contain inputs, NOT the 3-option chooser modal
    filtered = dialogs.filter(
        has=page.locator("input[type='text'], input:not([type='radio']):not([type='checkbox']):not([type='hidden']), input[name='adAccountName'], input[name='name']")
    )
    return filtered


def is_chooser_modal_open(page: Page):
    """Detect if the 3-option 'Add an ad account' chooser modal is currently open."""
    dialogs = page.locator("div[role='dialog'], [role='dialog'], div[aria-modal='true'], section[role='dialog']")
    chooser = dialogs.filter(
        has_text=re.compile(r"add an existing ad account|request access to an ad account|can't be removed from a business portfolio", re.IGNORECASE)
    )
    return chooser


async def get_existing_ad_account_names(page: Page) -> Set[str]:
    """Scrape visible account names for informational duplicate checking."""
    existing_names: Set[str] = set()
    try:
        rows = page.locator("table tr, div[role='row']")
        for index in range(min(await rows.count(), 50)):
            text = (await rows.nth(index).inner_text()).strip()
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if lines and len(lines[0]) < 100:
                existing_names.add(lines[0])
    except Exception as exc:
        log_event("debug", f"Could not read existing account names: {exc}")
    return existing_names


async def _click_first_visible(locators) -> bool:
    for locator in locators:
        try:
            count = await locator.count()
            for index in range(count):
                item = locator.nth(index)
                if await item.is_visible():
                    try:
                        await item.click(timeout=4000)
                        return True
                    except Exception:
                        try:
                            await item.click(force=True, timeout=2000)
                            return True
                        except Exception:
                            continue
        except Exception:
            continue
    return False


async def _click_add_button(page: Page) -> bool:
    """Click the '+ Add' blue button on the Ad Accounts page."""
    log_event("info", "Clicking the '+ Add' button...", step="START_CREATE")

    # 1. Prefer Meta's stable surface identifier supplied by the current UI.
    exact_add = page.locator(
        "[role='button'][data-surface*='add-asset-by-asset-type']"
    )
    if await _click_first_visible([exact_add]):
        log_event("info", "Clicked the Ad Accounts '+ Add' surface.", step="START_CREATE")
        return True

    # 2. Check if empty state card with + Add button exists.
    try:
        empty_card = page.locator("div").filter(
            has_text=re.compile(r"^\s*No ad accounts added", re.IGNORECASE)
        )
        if await empty_card.count() > 0 and await empty_card.first.is_visible():
            btn = empty_card.first.get_by_role(
                "button", name=re.compile(r"^\s*(?:\+\s*)?Add\s*$", re.IGNORECASE)
            )
            if await btn.count() > 0 and await btn.first.is_visible():
                try:
                    await btn.first.click(timeout=4000)
                    log_event("info", "Clicked '+ Add' button in 'No ad accounts added' card.", step="START_CREATE")
                    return True
                except Exception:
                    await btn.first.click(force=True, timeout=2000)
                    log_event("info", "Force-clicked '+ Add' button in 'No ad accounts added' card.", step="START_CREATE")
                    return True
    except Exception:
        pass

    # 3. Main toolbar or general Add button
    add_locators = [
        page.locator("[role='button'][data-surface*='add-asset-by-asset-type']"),
        page.locator("button:has-text('Add'), div[role='button']:has-text('Add')"),
        page.get_by_role("button", name=re.compile(r"^\s*(?:\+\s*)?add\s*$", re.IGNORECASE)),
        page.locator("button[aria-haspopup='menu'], div[role='button'][aria-haspopup='menu']"),
        page.locator("button:has-text('Create ad account'), div[role='button']:has-text('Create ad account')"),
        page.locator("button:has-text('Add an ad account'), div[role='button']:has-text('Add an ad account')"),
        page.locator("button:has-text('Add ad account'), div[role='button']:has-text('Add ad account')"),
        page.locator("button, div[role='button']").filter(has_text=re.compile(r"^\s*(?:\+\s*)?add\s*$", re.IGNORECASE)),
        page.locator("button, div[role='button']").filter(has_text=re.compile(r"^\s*(?:\+\s*)?create\s*$", re.IGNORECASE)),
    ]

    for loc in add_locators:
        try:
            count = await loc.count()
            for i in range(count):
                item = loc.nth(i)
                if await item.is_visible():
                    text = (await item.inner_text()).lower()
                    if any(skip in text for skip in ("people", "partner", "asset", "page", "user", "payment")):
                        continue
                    try:
                        await item.click(timeout=4000)
                        log_event("info", f"Clicked Add trigger button: '{text.strip()}'", step="START_CREATE")
                        return True
                    except Exception:
                        try:
                            await item.click(force=True, timeout=2000)
                            log_event("info", f"Force-clicked Add trigger button: '{text.strip()}'", step="START_CREATE")
                            return True
                        except Exception:
                            continue
        except Exception:
            continue

    # 3. JavaScript fallback to find and click the Add button in the DOM
    try:
        clicked = await page.evaluate("""() => {
            const buttons = Array.from(document.querySelectorAll("button, div[role='button']"));
            for (const b of buttons) {
                const text = (b.textContent || "").trim().toLowerCase();
                if ((text === "+ add" || text === "add" || text === "add an ad account" || text === "create ad account" || text.includes("add ad account")) &&
                    !text.includes("people") && !text.includes("partner") && !text.includes("payment") && !text.includes("asset")) {
                    b.click();
                    return true;
                }
            }
            return false;
        }""")
        if clicked:
            log_event("info", "Clicked Add button via JavaScript evaluation.", step="START_CREATE")
            return True
    except Exception:
        pass

    return False


async def _click_create_option_card(page: Page) -> bool:
    """Click the 'Create a new ad account' option inside the 'Add an ad account' popup."""
    log_event("info", "Clicking 'Create a new ad account' option in popup...", step="START_CREATE")
    option_pattern = re.compile(r"create (?:a )?new ad account", re.IGNORECASE)

    # 1. Playwright locators for Option 1 ("Create a new ad account")
    locators = [
        page.locator("div[role='dialog']").get_by_text("Create a new ad account", exact=True),
        page.locator("div[role='dialog']").get_by_text("Create a new ad account", exact=False),
        page.get_by_text("Create a new ad account", exact=False),
        page.locator("div[role='dialog'] div[role='button']").filter(has_text=option_pattern),
        page.locator("div[role='dialog'] [tabindex='0']").filter(has_text=option_pattern),
        page.locator("div[role='dialog'] [role='menuitem']").filter(has_text=option_pattern),
        page.locator("div[role='dialog'] div").filter(has_text=re.compile(r"^\s*Create a new ad account", re.IGNORECASE)),
        page.locator("div[role='dialog']").get_by_role("heading", name=option_pattern),
        page.get_by_role("heading", name=option_pattern),
        page.locator("text='Create a new ad account'"),
        page.locator("div:has-text('Create a new ad account')"),
    ]

    for loc in locators:
        try:
            count = await loc.count()
            for i in range(count):
                item = loc.nth(i)
                if await item.is_visible():
                    try:
                        await item.click(timeout=3000)
                        log_event("info", "Clicked 'Create a new ad account' option.", step="START_CREATE")
                        await asyncio.sleep(0.5)
                        return True
                    except Exception:
                        try:
                            await item.click(force=True, timeout=2000)
                            log_event("info", "Force-clicked 'Create a new ad account' option.", step="START_CREATE")
                            await asyncio.sleep(0.5)
                            return True
                        except Exception:
                            try:
                                await item.evaluate("el => el.click()")
                                log_event("info", "JS-clicked 'Create a new ad account' option.", step="START_CREATE")
                                await asyncio.sleep(0.5)
                                return True
                            except Exception:
                                continue
        except Exception:
            continue

    # 2. JavaScript DOM traversal fallback inside the dialog
    try:
        clicked_js = await page.evaluate("""() => {
            const dialogs = Array.from(document.querySelectorAll("div[role='dialog'], [role='dialog'], div[aria-modal='true']"));
            for (const dialog of dialogs) {
                const elements = Array.from(dialog.querySelectorAll("*"));
                for (const el of elements) {
                    const text = (el.textContent || "").trim().toLowerCase();
                    if (text.startsWith("create a new ad account") || text === "create a new ad account") {
                        el.click();
                        return true;
                    }
                }
            }
            return false;
        }""")
        if clicked_js:
            log_event("info", "JavaScript evaluated click on 'Create a new ad account' option.", step="START_CREATE")
            await asyncio.sleep(0.5)
            return True
    except Exception:
        pass

    return False


async def trigger_create_ad_account_dialog(page: Page) -> bool:
    """Open '+ Add', click 'Create a new ad account', and verify the Details form dialog is ready."""
    log_event("info", "Opening Create a new ad account...", step="START_CREATE")

    # 1. Inspect the three-option chooser before the Details form. This is
    # essential on retries because the chooser's X button is named "Close".
    chooser = is_chooser_modal_open(page)
    if await chooser.count() > 0 and await chooser.last.is_visible():
        log_event("info", "Detected 'Add an ad account' chooser modal on screen.", step="START_CREATE")
        await _click_create_option_card(page)
    else:
        # 2. If the Details form is already open, preserve it and continue.
        form_dlg = creation_dialog(page)
        if await form_dlg.count() > 0 and await form_dlg.last.is_visible():
            log_event("info", "Create ad account Details dialog is already open.", step="START_CREATE")
            return True

        # Safe here because no ad-account dialog is open yet.
        await dismiss_overlays(page)

        # 3. Click the '+ Add' / 'Create' trigger button on Ad Accounts page
        add_clicked = await _click_add_button(page)
        if not add_clicked:
            # Check if modal or chooser is already visible
            if await is_chooser_modal_open(page).count() > 0 or await creation_dialog(page).count() > 0:
                add_clicked = True
            else:
                log_event("error", "Could not find or click the Add/Create button.", step="START_CREATE")
                return False

        await asyncio.sleep(0.5)

        # 4. Now click 'Create a new ad account' option from the opened modal or menu
        option_clicked = False
        for _ in range(25):
            # Check if Details form with input is already ready
            if await creation_dialog(page).count() > 0 and await creation_dialog(page).last.is_visible():
                option_clicked = True
                break
            # Try clicking the option card
            if await _click_create_option_card(page):
                option_clicked = True
                break
            await asyncio.sleep(0.2)

        if not option_clicked and await creation_dialog(page).count() == 0:
            log_event("error", "Could not click 'Create a new ad account' option.", step="START_CREATE")
            return False

    # 5. Handle any intermediate 'Next' / 'Continue' button on the chooser modal if required
    await asyncio.sleep(0.4)
    chooser_dialogs = page.locator("div[role='dialog'], [role='dialog']").filter(
        has_text=re.compile(r"add an existing ad account|request access", re.IGNORECASE)
    )
    if await chooser_dialogs.count() > 0 and await chooser_dialogs.last.is_visible():
        next_btn = chooser_dialogs.last.get_by_role("button", name=re.compile(r"^(?:next|continue)$", re.IGNORECASE))
        if await next_btn.count() > 0 and await next_btn.first.is_visible() and await next_btn.first.is_enabled():
            try:
                await next_btn.first.click(timeout=3000)
                log_event("info", "Clicked Next on chooser dialog.", step="START_CREATE")
            except Exception:
                pass

    # 6. Verify the Details dialog has opened and name input is visible
    try:
        log_event("info", "Waiting for ad account Details dialog to become ready...", step="START_CREATE")
        dialog = page.locator("div[role='dialog'], [role='dialog'], div[aria-modal='true'], div[data-testid*='modal']")
        await dialog.last.wait_for(state="visible", timeout=15000)

        name_inputs = [
            dialog.last.get_by_role("textbox", name=re.compile(r"ad account name|account name|name", re.IGNORECASE)),
            dialog.last.get_by_label(re.compile(r"ad account name|account name", re.IGNORECASE)),
            dialog.last.get_by_placeholder(re.compile(r"ad account name|account name", re.IGNORECASE)),
            dialog.last.locator("input[name='adAccountName'], input[name='name'], input[aria-label*='name' i]"),
            page.locator("div[role='dialog'] input[type='text'], input[name='adAccountName'], input[name='name']"),
            dialog.last.locator("input:not([type='radio']):not([type='checkbox']):not([type='hidden'])"),
        ]

        ready_input = None
        for cand in name_inputs:
            if await cand.count() > 0 and await cand.first.is_visible():
                ready_input = cand.first
                break

        if ready_input is None:
            await name_inputs[-1].first.wait_for(state="visible", timeout=8000)

        log_event("info", "Create-ad-account Details dialog is ready with input field.", step="START_CREATE")
        return True
    except PlaywrightTimeoutError:
        log_event("error", "Meta did not open the ad-account Details dialog with name input.", step="START_CREATE")
        return False
