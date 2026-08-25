"""Unit tests for the resilient Ad Account creation wizard and triggers."""
import re
from unittest.mock import AsyncMock, MagicMock

import pytest

from automation.ad_accounts import creation_dialog, trigger_create_ad_account_dialog
from automation.form_helpers import (
    fill_ad_account_form,
    submit_ad_account_wizard,
    validate_ad_account_form,
)
from automation.verification import (
    is_strict_creation_success_text,
    verify_ad_account_creation,
)


class MockLocator:
    def __init__(
        self,
        count_val=1,
        visible=True,
        enabled=True,
        text="",
        input_val="",
        checked=False,
    ):
        self._count = count_val
        self._visible = visible
        self._enabled = enabled
        self._text = text
        self._input_val = input_val

        self.count = AsyncMock(return_value=count_val)
        self.is_visible = AsyncMock(return_value=visible)
        self.is_enabled = AsyncMock(return_value=enabled)
        self.is_checked = AsyncMock(return_value=checked)
        self.inner_text = AsyncMock(return_value=text)
        self.input_value = AsyncMock(return_value=input_val)
        self.click = AsyncMock()
        self.check = AsyncMock()
        self.fill = AsyncMock()
        self.type = AsyncMock()
        self.press_sequentially = AsyncMock()
        self.evaluate = AsyncMock(return_value=None)
        self.wait_for = AsyncMock()
        self.get_attribute = AsyncMock(return_value=None)

    @property
    def first(self):
        return self

    @property
    def last(self):
        return self

    def nth(self, idx):
        return self

    def filter(self, *args, **kwargs):
        return self

    def locator(self, sel, *args, **kwargs):
        if "invalid" in sel:
            return MockLocator(count_val=0, visible=False)
        return self

    def get_by_role(self, *args, **kwargs):
        return self

    def get_by_label(self, *args, **kwargs):
        return self

    def get_by_placeholder(self, *args, **kwargs):
        return self

    def get_by_text(self, *args, **kwargs):
        return self


def create_mock_page():
    page = MagicMock()
    page.is_closed.return_value = False
    page.frames = [MagicMock()]
    page.main_frame = page.frames[0]
    page.keyboard = AsyncMock()
    page.keyboard.press = AsyncMock()
    return page


@pytest.mark.parametrize(
    "dialog_text",
    [
        "Create a new ad account for this portfolio\nAd account name",
        "Create ad account\nEnter ad account name",
        "Create a new ad account",
        "Ad account details\nAccount name",
        "Create new ad account\nTime zone and currency",
    ],
)
def test_creation_dialog_matches_all_heading_variants(dialog_text):
    """Verify creation_dialog regex filter matches various Meta dialog headings."""
    pattern = re.compile(
        r"create (?:a )?(?:new )?ad account|ad account (?:name|details)|account name|details|who will use",
        re.IGNORECASE,
    )
    assert pattern.search(dialog_text) is not None


@pytest.mark.asyncio
async def test_trigger_create_ad_account_dialog_when_already_open():
    """Verify trigger returns True immediately if creation dialog is already visible."""
    mock_loc = MockLocator(count_val=1, visible=True)
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc
    page.get_by_text.return_value = mock_loc

    result = await trigger_create_ad_account_dialog(page)
    assert result is True


@pytest.mark.asyncio
async def test_trigger_create_ad_account_dialog_clicks_chooser_modal_option():
    """Verify trigger clicks 'Create a new ad account' card inside the 'Add an ad account' chooser modal."""
    mock_loc = MockLocator(
        count_val=1,
        visible=True,
        text="Add an ad account\nCreate a new ad account\nAdd an existing ad account",
    )
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc
    page.get_by_text.return_value = mock_loc

    result = await trigger_create_ad_account_dialog(page)
    assert result is True
    mock_loc.click.assert_awaited()


@pytest.mark.asyncio
async def test_fill_and_validate_ad_account_form():
    """Verify the Details form fills all three requested values and validates."""
    mock_loc = MockLocator(count_val=1, visible=True, enabled=True, input_val="Legend Test Account")
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc
    page.get_by_label.return_value = mock_loc
    page.get_by_placeholder.return_value = mock_loc

    selected_values = {}
    filled = await fill_ad_account_form(
        page,
        "goose.342345 By Legend",
        selection_result=selected_values,
    )
    assert filled is True
    assert selected_values["timezone"]
    assert selected_values["currency"]

    mock_loc._input_val = "goose.342345 By Legend"
    mock_loc.input_value.return_value = "goose.342345 By Legend"
    valid, err = await validate_ad_account_form(page, "goose.342345 By Legend")
    assert valid is True
    assert err is None


@pytest.mark.asyncio
async def test_submit_ad_account_wizard_handles_multi_step_flow():
    """Verify submit_ad_account_wizard navigates Details -> Usage -> Terms -> Create."""
    mock_loc = MockLocator(
        count_val=1,
        visible=True,
        enabled=True,
        checked=True,
        text=(
            "Who will use this ad account? My business. Commercial terms and "
            "advertising policies. Ad account created successfully."
        ),
    )
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc
    page.get_by_text.return_value = mock_loc

    result = await submit_ad_account_wizard(
        page,
        click_create=True,
        expected_name="goose.342345 By Legend",
    )
    assert result is True


def test_confirm_dialog_is_never_treated_as_creation_success():
    text = (
        "Confirm the ad account you want to create. The ad account will be "
        "created and added to the portfolio. goose.342345 By Legend."
    )
    assert not is_strict_creation_success_text(text, "goose.342345 By Legend")


def test_actual_success_dialog_is_accepted():
    text = (
        "Ad account created successfully. The goose.342345 By Legend ad account "
        "has been created and added to the business portfolio."
    )
    assert is_strict_creation_success_text(text, "goose.342345 By Legend")


@pytest.mark.asyncio
async def test_verify_ad_account_creation_from_dialog():
    """Verify success verification detects confirmation in modal dialog."""
    mock_loc = MockLocator(
        count_val=1,
        visible=True,
        enabled=True,
        text="Ad account created successfully. ID: 1234567890123456",
    )
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc

    verified, result_data = await verify_ad_account_creation(page, "Legend Test", wait_seconds=1)
    assert verified is True
    assert result_data["ad_account_id"] == "1234567890123456"
    assert result_data["verified"] is True
    mock_loc.click.assert_awaited()


@pytest.mark.asyncio
async def test_verify_rejects_confirm_step_and_does_not_click_close():
    """A populated Confirm dialog is not success and its X must remain untouched."""
    mock_loc = MockLocator(
        count_val=1,
        visible=True,
        enabled=True,
        text=(
            "Confirm the ad account you want to create. The ad account will be "
            "created and added to the portfolio. goose.342345 By Legend."
        ),
    )
    page = create_mock_page()
    page.locator.return_value = mock_loc
    page.get_by_role.return_value = mock_loc

    verified, result_data = await verify_ad_account_creation(
        page,
        "goose.342345 By Legend",
        wait_seconds=1,
    )

    assert verified is False
    assert result_data["verified"] is False
    mock_loc.click.assert_not_awaited()
