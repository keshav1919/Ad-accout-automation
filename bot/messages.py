"""Telegram Bot Message Templates and Formatters."""
from typing import List, Optional, Dict, Any
from bot.config import config


def msg_welcome() -> str:
    return (
        "\U0001f44b Welcome to Legend Fb Fix Bot!\n\n"
        "Send account details in exactly 3 lines:\n\n"
        "username\n"
        "password\n"
        "2fa_key\n\n"
        "Available Commands:\n"
        "/plan - View your active plan details & expiry\n"
        "/status - Check your running and queued jobs\n"
        "/cancel - Cancel active or queued jobs\n"
        "/help - Show usage instructions"
    )


def msg_help() -> str:
    return (
        "\U0001f4d6 How to Use:\n\n"
        "Send a single message with exactly 3 lines:\n\n"
        "username\n"
        "password\n"
        "2fa_key\n\n"
        "Commands:\n"
        "/plan - View your active plan & expiry\n"
        "/status - View progress of your jobs\n"
        "/cancel [job_id] - Cancel running/queued job\n"
        "/help - View help information\n\n"
        "⭐ Plans:\n"
        "• Pro Plan: 1 task at a time (1-by-1)\n"
        "• Ultimate Plan: 2 tasks in parallel + Unlimited Queuing"
    )


def msg_invalid_format() -> str:
    return (
        "\u274c Invalid format.\n\n"
        "Send account details in exactly 3 lines:\n\n"
        "username\n"
        "password\n"
        "2fa_key"
    )


def msg_invalid_totp() -> str:
    return (
        "\u274c Invalid 2FA secret key.\n\n"
        "Please provide a valid Base32 authenticator secret key."
    )


def msg_duplicate_job(username: str) -> str:
    return "\u26a0\ufe0f This account already has an active automation job."


def msg_account_already_has_ad_account(
    username: str,
    ad_account_id: Optional[str] = None,
    ad_account_name: Optional[str] = None,
) -> str:
    ad_id_str = f"\nAd Account ID: {ad_account_id}" if ad_account_id else ""
    ad_name_str = f"\nAd Account Name: {ad_account_name}" if ad_account_name else ""
    return (
        "⚠️ ALREADY HAS AN AD ACCOUNT\n\n"
        f"The Instagram account @{username} already has a successfully created Ad Account.{ad_id_str}{ad_name_str}\n\n"
        "Duplicate processing was skipped."
    )


def msg_user_limit_reached(max_jobs: int) -> str:
    return f"\u26a0\ufe0f You have reached your maximum concurrent job limit ({max_jobs}). Please wait for an active job to finish."


def msg_pro_no_queue() -> str:
    return (
        "⚠️ PRO PLAN LIMIT\n\n"
        "Pro plan allows processing 1 account at a time and does not support queuing.\n\n"
        "Please wait until your current task finishes before sending another account."
    )


def msg_job_started(username: str, job_id: str) -> str:
    return (
        f"\U0001f680 Automation Started\n\n"
        f"Account: {username}\n"
        f"Job: #{job_id}\n"
        f"Status: Running"
    )


def msg_job_queued(username: str, job_id: str, position: int) -> str:
    return (
        f"\u23f3 Automation Queued\n\n"
        f"Account: {username}\n"
        f"Job: #{job_id}\n"
        f"Position: {position}\n\n"
        f"Automation will start automatically as soon as a worker is free."
    )


def msg_job_success(
    username: str,
    ad_account_id: str,
    ad_account_name: str,
    password: Optional[str] = None,
    totp_secret: Optional[str] = None,
) -> str:
    if config.RETURN_CREDENTIALS_IN_SUCCESS and password:
        return (
            "==================\n"
            "\u2705 AD ACCOUNT CREATED SUCCESSFULLY\n"
            "==================\n\n"
            f"Username: {username}\n"
            f"Password: {password}\n"
            f"2FA Key: {totp_secret or 'N/A'}\n"
            f"Ad Account ID: {ad_account_id}\n"
            f"Ad Account Name: {ad_account_name}"
        )
    else:
        return (
            "==================\n"
            "\u2705 AD ACCOUNT CREATED SUCCESSFULLY\n"
            "==================\n\n"
            f"Username: {username}\n"
            f"Ad Account ID: {ad_account_id}\n"
            f"Ad Account Name: {ad_account_name}"
        )


def msg_job_failed(username: str, job_id: str, reason: str) -> str:
    return (
        f"\u274c AUTOMATION FAILED\n\n"
        f"Account: {username}\n"
        f"Job: #{job_id}\n"
        f"Reason: {reason}"
    )


def msg_verification_required(username: str) -> str:
    return (
        f"\u26a0\ufe0f ADDITIONAL VERIFICATION REQUIRED\n\n"
        f"Account: {username}\n\n"
        f"Instagram/Meta requires manual security verification.\n"
        f"Complete the verification on the account and retry."
    )


def msg_status_report(running_jobs: List[Dict[str, Any]], queued_jobs: List[Dict[str, Any]]) -> str:
    if not running_jobs and not queued_jobs:
        return "\u2139\ufe0f No active or queued automation jobs."

    lines = [
        f"Running: {len(running_jobs)}",
        f"Queued: {len(queued_jobs)}",
        ""
    ]

    for job in running_jobs:
        step = job.get("step_detail", "Running")
        lines.append(f"\U0001f7e2 {job.get('username')} \u2014 {step}")

    for job in queued_jobs:
        lines.append(f"\U0001f7e1 {job.get('username')} \u2014 Queued")

    return "\n".join(lines)


def msg_server_status(
    running_count: int,
    queued_count: int,
    global_limit: int,
    ram_mb: float,
    cpu_percent: float,
    uptime_str: str,
) -> str:
    return (
        "\U0001f4ca SERVER STATUS\n\n"
        f"Running jobs: {running_count}\n"
        f"Queued jobs: {queued_count}\n"
        f"Configured worker limit: {global_limit}\n"
        f"Process RAM: {ram_mb:.1f} MB\n"
        f"CPU usage: {cpu_percent:.1f}%\n"
        f"Uptime: {uptime_str}"
    )


def msg_force_sub_prompt() -> str:
    return (
        "🔒 ACCESS DENIED\n\n"
        "To use this automation bot, you must join our official Telegram channel first.\n\n"
        "If you leave the channel at any time, you will not be able to use the bot until you rejoin.\n\n"
        "👉 Join the channel below and click 'Check / Verify Membership':"
    )


def msg_pro_required() -> str:
    return (
        "🔒 PRO ACCESS REQUIRED\n\n"
        "This bot is available to Pro and Ultimate users only.\n"
        "Contact the admin to activate your plan."
    )


def msg_plan_congratulations(
    plan_type: str,
    duration_hours: Optional[float] = None,
    expires_at: Optional[Any] = None,
) -> str:
    norm_type = (plan_type or "PRO").upper()
    if norm_type == "ULTIMATE":
        title = "👑 CONGRATULATIONS! ULTIMATE PLAN ACTIVATED 👑"
        features = (
            "✨ *Plan Benefits:*\n"
            "• Run up to *2 accounts simultaneously*\n"
            "• *Unlimited Queuing* — queue as many accounts as you want!\n"
            "• Highest execution priority"
        )
    else:
        title = "🎉 CONGRATULATIONS! PRO PLAN ACTIVATED 🎉"
        features = (
            "✨ *Plan Benefits:*\n"
            "• Process *1 account at a time* (1-by-1)\n"
            "• Fast automated Ad Account creation"
        )

    if duration_hours:
        h_val = float(duration_hours)
        h_str = f"{int(h_val)} hours" if h_val.is_integer() else f"{h_val:.1f} hours"
        duration_text = f"⏱ *Duration:* {h_str}"
        if expires_at:
            exp_str = expires_at.strftime("%Y-%m-%d %H:%M:%S UTC") if hasattr(expires_at, "strftime") else str(expires_at)
            duration_text += f"\n📅 *Expires At:* `{exp_str}`"
    elif expires_at:
        exp_str = expires_at.strftime("%Y-%m-%d %H:%M:%S UTC") if hasattr(expires_at, "strftime") else str(expires_at)
        duration_text = f"📅 *Expires At:* `{exp_str}`"
    else:
        duration_text = "⏱ *Duration:* Lifetime / Permanent ♾️"

    return (
        f"{title}\n\n"
        f"{features}\n\n"
        f"{duration_text}\n\n"
        "👉 *Get Started:*\n"
        "Send your Instagram credentials in 3 lines:\n"
        "`username`\n"
        "`password`\n"
        "`2fa_key`\n\n"
        "Use /help to view all bot commands."
    )


def msg_user_plan_info(plan_info: Optional[Dict[str, Any]], is_owner_user: bool = False) -> str:
    if is_owner_user:
        return (
            "👑 *YOUR PLAN: OWNER / ULTIMATE (LIFETIME)*\n\n"
            "• Parallel Tasks: 2 simultaneous\n"
            "• Queuing: Unlimited\n"
            "• Status: Active ♾️"
        )
    if not plan_info or not plan_info.get("is_active"):
        return (
            "🔒 *YOUR PLAN: FREE*\n\n"
            "You do not have an active plan.\n"
            "Contact the admin to activate Pro or Ultimate plan."
        )

    plan_type = plan_info.get("plan_type", "PRO").upper()
    expires_at = plan_info.get("expires_at")
    if expires_at:
        exp_str = expires_at.strftime("%Y-%m-%d %H:%M:%S UTC") if hasattr(expires_at, "strftime") else str(expires_at)
    else:
        exp_str = "Lifetime / Permanent ♾️"

    if plan_type == "ULTIMATE":
        return (
            "👑 *YOUR PLAN: ULTIMATE*\n\n"
            f"• Parallel Tasks: 2 simultaneous\n"
            f"• Queuing: Unlimited\n"
            f"• Expiry: `{exp_str}`"
        )
    else:
        return (
            "⭐ *YOUR PLAN: PRO*\n\n"
            f"• Parallel Tasks: 1 at a time (1-by-1)\n"
            f"• Queuing: Disabled (submit after task finishes)\n"
            f"• Expiry: `{exp_str}`"
        )


def msg_broadcast_preview(target_count: int, media_type: str) -> str:
    return (
        "📢 BROADCAST CONFIRMATION\n\n"
        f"👥 Target Audience: {target_count} registered users\n"
        f"📦 Content Type: {media_type.capitalize()}\n\n"
        "Are you sure you want to broadcast this message to all users?"
    )


def msg_broadcast_report(total: int, sent: int, blocked: int, duration_secs: float) -> str:
    rate = (sent / total * 100) if total > 0 else 0.0
    return (
        "📊 BROADCAST COMPLETED\n\n"
        f"👥 Total Users: {total}\n"
        f"🟢 Successfully Delivered: {sent}\n"
        f"🔴 Blocked / Failed: {blocked}\n"
        f"📈 Success Rate: {rate:.1f}%\n"
        f"⏱️ Duration: {duration_secs:.1f}s"
    )


def msg_analytics_report(stats: Dict[str, Any]) -> str:
    return (
        "📈 BOT ANALYTICS & STATS\n\n"
        "👥 User Statistics:\n"
        f"• Total Registered Users: {stats.get('total_users', 0)}\n"
        f"• Active Users: {stats.get('active_users', 0)}\n"
        f"• Blocked Bot: {stats.get('blocked_users', 0)}\n"
        f"• Active Last 24h: {stats.get('active_24h', 0)}\n"
        f"• Active Last 7d: {stats.get('active_7d', 0)}\n\n"
        "🚀 Automation Statistics:\n"
        f"• Total Ad Accounts Created: {stats.get('total_ad_accounts', 0)}\n"
        f"• Running Jobs: {stats.get('running_jobs', 0)}\n"
        f"• Queued Jobs: {stats.get('queued_jobs', 0)}"
    )


# ==============================================================================
# Green (🟢 / ✅) and Red (🔴 / ❌) Inline Keyboards
# ==============================================================================
def kb_force_sub():
    """Inline keyboard for channel membership verification."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [InlineKeyboardButton("🟢 Join Official Channel ↗️", url=config.REQUIRED_CHANNEL_LINK)],
        [InlineKeyboardButton("✅ Check / Verify Membership", callback_data="verify_membership")],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_contact_admin():
    """Inline keyboard that directs free users to the configured admin."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [InlineKeyboardButton("Contact Admin", url=config.ADMIN_CONTACT_URL)],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_job_running(job_id: str):
    """Inline keyboard for active running job."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [
            InlineKeyboardButton("🟢 Live Status", callback_data="status_refresh"),
            InlineKeyboardButton("🔴 Cancel Job", callback_data=f"cancel_job:{job_id}"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_job_queued(job_id: str):
    """Inline keyboard for queued job."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [
            InlineKeyboardButton("🟢 Queue Position", callback_data="status_refresh"),
            InlineKeyboardButton("🔴 Leave Queue", callback_data=f"cancel_job:{job_id}"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_status_controls():
    """Inline keyboard for /status command."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [
            InlineKeyboardButton("🟢 Refresh Status", callback_data="status_refresh"),
            InlineKeyboardButton("🔴 Cancel Active Jobs", callback_data="cancel_my_jobs"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_broadcast_confirm():
    """Inline keyboard for broadcast confirmation."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    keyboard = [
        [
            InlineKeyboardButton("🟢 Confirm & Send Broadcast", callback_data="broadcast_confirm"),
            InlineKeyboardButton("🔴 Cancel Broadcast", callback_data="broadcast_cancel"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
