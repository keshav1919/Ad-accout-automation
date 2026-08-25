"""Tests for local Instagram credential and authenticator helpers."""
import pytest

from automation.instagram import (
    InstagramCredentials,
    generate_totp_code,
    is_instagram_rejection_message,
    normalize_totp_secret,
)
from automation.selectors import INSTAGRAM_2FA_INPUT, INSTAGRAM_PASSWORD_INPUT, INSTAGRAM_USERNAME_INPUT
from browser.chrome import get_user_data_dir


def test_totp_matches_rfc_6238_sha1_vector_last_six_digits():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert generate_totp_code(secret, timestamp=59) == "287082"


def test_totp_secret_normalization_accepts_spaces_and_lowercase():
    assert normalize_totp_secret("jbsw y3dp-ehpk 3pxp") == "JBSWY3DPEHPK3PXP"


def test_credentials_are_normalized_and_not_exposed_by_repr():
    credentials = InstagramCredentials(" @demo_user ", "super-secret", "jbsw y3dp ehpk3pxp")
    normalized = credentials.normalized()
    assert normalized.username == "demo_user"
    assert normalized.totp_secret == "JBSWY3DPEHPK3PXP"
    assert "super-secret" not in repr(credentials)


def test_invalid_totp_secret_is_rejected_before_browser_start():
    with pytest.raises(ValueError, match="valid Base32"):
        InstagramCredentials("demo", "password", "not-a-valid-key!").normalized()


def test_normal_chrome_profile_cannot_be_used_for_automation(monkeypatch, tmp_path):
    normal_profile = tmp_path / "Google" / "Chrome" / "User Data"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("CHROME_USER_DATA_DIR", str(normal_profile / "Default"))
    with pytest.raises(ValueError, match="normal Chrome User Data"):
        get_user_data_dir()


def test_instagram_login_selectors_cover_both_form_variants():
    assert "input[name='username']" in INSTAGRAM_USERNAME_INPUT
    assert "input[name='email']" in INSTAGRAM_USERNAME_INPUT
    assert "input[name='password']" in INSTAGRAM_PASSWORD_INPUT
    assert "input[name='pass']" in INSTAGRAM_PASSWORD_INPUT
    assert "input[autocomplete='one-time-code']" in INSTAGRAM_2FA_INPUT
    assert "input[type='text'][autocomplete='off'][tabindex='0']" in INSTAGRAM_2FA_INPUT


@pytest.mark.parametrize(
    "message",
    [
        "Input Code is being validated.",
        "Validating security code",
        "Checking your information",
    ],
)
def test_instagram_validation_status_is_not_treated_as_rejection(message):
    assert not is_instagram_rejection_message(message)


@pytest.mark.parametrize(
    "message",
    [
        "The code you entered is incorrect.",
        "Invalid code. Please try again.",
        "Please wait a few minutes before you try again.",
    ],
)
def test_actual_instagram_login_errors_are_detected(message):
    assert is_instagram_rejection_message(message)
