"""Structured Logging with Real-time WebSocket broadcasting and sensitive data redaction."""
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Callable, Optional
from dotenv import load_dotenv

load_dotenv()

# Log directory
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
APP_LOG_FILE = LOGS_DIR / "automation.log"

# Sensitive pattern scrubbers
SENSITIVE_PATTERNS = [
    re.compile(r'(password|passwd|pwd|secret|token|auth_token|access_token|session_id|2fa|otp|backup_code)[\s:=]+([^\s,;]+)', re.IGNORECASE),
    re.compile(r'(Bearer\s+)[A-Za-z0-9\-\._~\+\/]+=*', re.IGNORECASE),
    re.compile(r'(\b\d{6}\b)', re.IGNORECASE), # Potential 6-digit 2FA codes
    re.compile(r'(\b\d{8,12}:[A-Za-z0-9_-]{30,45}\b)'), # Telegram Bot Tokens
    re.compile(r'\b[A-Z2-7]{16,32}\b'), # Base32 2FA Secret Keys
]

# Subscribers for real-time UI log broadcasting
_log_listeners: List[Callable[[dict], None]] = []


def sanitize_text(text: str) -> str:
    """Scrub sensitive information such as tokens, passwords, and 2FA keys from logs."""
    if not isinstance(text, str):
        text = str(text)
    sanitized = text
    # Redact configured bot token explicitly if set
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if bot_token and len(bot_token) > 5 and bot_token in sanitized:
        sanitized = sanitized.replace(bot_token, "[REDACTED_BOT_TOKEN]")
    # Redact FB Add credentials if set
    fb_pass = os.getenv("FB_ADD_FACEBOOK_PASSWORD", "").strip()
    if fb_pass and len(fb_pass) > 2 and fb_pass in sanitized:
        sanitized = sanitized.replace(fb_pass, "[REDACTED_FB_PASSWORD]")
    fb_2fa = os.getenv("FB_ADD_FACEBOOK_2FA_KEY", "").strip()
    if fb_2fa and len(fb_2fa) > 5 and fb_2fa in sanitized:
        sanitized = sanitized.replace(fb_2fa, "[REDACTED_FB_2FA]")
    for pattern in SENSITIVE_PATTERNS:
        sanitized = pattern.sub(r'[REDACTED]', sanitized)
    return sanitized


def add_log_listener(listener: Callable[[dict], None]):
    """Register a listener callback to receive log events in real-time."""
    if listener not in _log_listeners:
        _log_listeners.append(listener)


def remove_log_listener(listener: Callable[[dict], None]):
    """Remove a registered log listener."""
    if listener in _log_listeners:
        _log_listeners.remove(listener)


def log_event(level: str, message: str, step: Optional[str] = None, details: Optional[dict] = None):
    """
    Log an event to console, log file, and notify all registered UI listeners.
    """
    clean_msg = sanitize_text(message)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    event_data = {
        "timestamp": timestamp,
        "level": level.upper(),
        "step": step or "",
        "message": clean_msg,
        "details": details or {},
    }

    # Console output
    formatted = f"[{timestamp}] [{level.upper()}]"
    if step:
        formatted += f" [{step}]"
    formatted += f" {clean_msg}"
    print(formatted, flush=True)

    # Append to file
    try:
        with open(APP_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(formatted + "\n")
    except Exception:
        pass

    # Broadcast to web dashboard listeners
    for listener in list(_log_listeners):
        try:
            listener(event_data)
        except Exception:
            pass


def setup_logger():
    """Setup root application logger."""
    debug_mode = os.getenv("DEBUG", "true").lower() == "true"
    level = logging.DEBUG if debug_mode else logging.INFO

    logger = logging.getLogger("meta_automation")
    logger.setLevel(level)

    if not logger.handlers:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s")
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger
