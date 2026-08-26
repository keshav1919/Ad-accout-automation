"""Bot Configuration Loader."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class BotConfig:
    """Telegram Bot and Automation settings from environment variables."""

    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_PROXY_URL: str = os.getenv("TELEGRAM_PROXY_URL", "").strip()
    TELEGRAM_CONNECT_TIMEOUT_SECONDS: float = float(
        os.getenv("TELEGRAM_CONNECT_TIMEOUT_SECONDS", "30").strip() or 30
    )
    TELEGRAM_READ_TIMEOUT_SECONDS: float = float(
        os.getenv("TELEGRAM_READ_TIMEOUT_SECONDS", "30").strip() or 30
    )
    TELEGRAM_BOOTSTRAP_RETRIES: int = int(
        os.getenv("TELEGRAM_BOOTSTRAP_RETRIES", "-1").strip() or -1
    )
    OWNER_TELEGRAM_ID: int = int(os.getenv("OWNER_TELEGRAM_ID", "5232576810").strip() or 5232576810)
    ADMIN_CONTACT_URL: str = (
        os.getenv("ADMIN_CONTACT_URL", "").strip()
        or f"tg://user?id={OWNER_TELEGRAM_ID}"
    )

    GLOBAL_MAX_PARALLEL_JOBS: int = int(os.getenv("GLOBAL_MAX_PARALLEL_JOBS", "2").strip() or 2)
    ULTIMATE_MAX_PARALLEL_JOBS: int = int(os.getenv("ULTIMATE_MAX_PARALLEL_JOBS", "2").strip() or 2)
    PRO_MAX_PARALLEL_JOBS: int = int(os.getenv("PRO_MAX_PARALLEL_JOBS", "1").strip() or 1)
    NORMAL_MAX_PARALLEL_JOBS: int = int(os.getenv("NORMAL_MAX_PARALLEL_JOBS", "1").strip() or 1)

    REQUIRED_CHANNEL_ID: int = int(os.getenv("REQUIRED_CHANNEL_ID", "-1004483464492").strip() or -1004483464492)
    REQUIRED_CHANNEL_LINK: str = os.getenv("REQUIRED_CHANNEL_LINK", "https://t.me/+IMLxlk2X0tIxNWVl").strip() or "https://t.me/+IMLxlk2X0tIxNWVl"

    FREE_TRIAL_LIMIT: int = int(os.getenv("FREE_TRIAL_LIMIT", "3").strip() or 3)
    META_LOGIN_TIMEOUT_SECONDS: int = int(os.getenv("META_LOGIN_TIMEOUT_SECONDS", "60").strip() or 60)

    RETURN_CREDENTIALS_IN_SUCCESS: bool = os.getenv("RETURN_CREDENTIALS_IN_SUCCESS", "false").lower() == "true"
    JOB_TIMEOUT_SECONDS: int = int(os.getenv("JOB_TIMEOUT_SECONDS", "300").strip() or 300)

    HEADLESS: bool = os.getenv("HEADLESS", "false").lower() == "true"
    DRY_RUN: bool = os.getenv("DRY_RUN", "false").lower() == "true"
    AD_ACCOUNT_NAME: str = os.getenv("AD_ACCOUNT_NAME", "Legend Ad Account").strip() or "Legend Ad Account"
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

    PROFILES_DIR: Path = BASE_DIR / "data" / "profiles"

    # FB Add Configuration
    FB_ADD_FACEBOOK_USERNAME: str = os.getenv("FB_ADD_FACEBOOK_USERNAME", "").strip()
    FB_ADD_FACEBOOK_PASSWORD: str = os.getenv("FB_ADD_FACEBOOK_PASSWORD", "").strip()
    FB_ADD_FACEBOOK_2FA_KEY: str = os.getenv("FB_ADD_FACEBOOK_2FA_KEY", "").strip()
    FB_ADD_PROFILE_DIR: Path = BASE_DIR / os.getenv("FB_ADD_PROFILE_DIR", "data/fb-add-profile").strip()
    FB_ADD_POPUP_TIMEOUT_SECONDS: int = int(os.getenv("FB_ADD_POPUP_TIMEOUT_SECONDS", "20").strip() or 20)
    FB_ADD_PROCESS_TIMEOUT_SECONDS: int = int(os.getenv("FB_ADD_PROCESS_TIMEOUT_SECONDS", "120").strip() or 120)


config = BotConfig()

