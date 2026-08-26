"""Telegram Bot Message Templates and Formatters."""
from typing import List, Optional, Dict, Any
from bot.config import config


def msg_welcome(free_remaining: Optional[int] = None) -> str:
    trial_str = f"🎁 Free Trial: {free_remaining} free creation(s) remaining\n\n" if free_remaining is not None else ""
    return (
        "👋 Welcome to Legend Fb Fix Bot!\n\n"
        f"{trial_str}"
        "Select an automation section below:\n"
        "• 📊 Ad Account Automation\n"
        "• ⚡ Mass Fix (Ultimate only)\n"
        "• 🔗 FB Add (Ultimate only)\n\n"
        "Or send account details directly in exactly 3 lines:\n\n"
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
        "📖 How to Use:\n\n"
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
        "• 🆓 Free Trial: 3 successful Ad Account creations free!\n"
        "• ⭐ Pro Plan: 1 task at a time (1-by-1)\n"
        "• 👑 Ultimate Plan: 2 tasks in parallel + Unlimited Queuing + Mass Fix & FB Add"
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
    free_trial_info: Optional[str] = None,
) -> str:
    trial_footer = f"\n\n{free_trial_info}" if free_trial_info else ""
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
            f"{trial_footer}"
        )
    else:
        return (
            "==================\n"
            "\u2705 AD ACCOUNT CREATED SUCCESSFULLY\n"
            "==================\n\n"
            f"Username: {username}\n"
            f"Ad Account ID: {ad_account_id}\n"
            f"Ad Account Name: {ad_account_name}"
            f"{trial_footer}"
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


def msg_free_trial_exhausted(used: int = 3, max_trials: int = 3) -> str:
    return (
        "🔒 FREE TRIAL EXHAUSTED\n\n"
        f"You have used all {max_trials} free trial Ad Account creations.\n\n"
        "To continue creating Ad Accounts, please purchase a Pro or Ultimate plan.\n"
        "Contact the admin below to activate your plan."
    )


def msg_user_plan_info(
    plan_info: Optional[Dict[str, Any]],
    is_owner_user: bool = False,
    free_used: int = 0,
    free_limit: int = 3,
) -> str:
    if is_owner_user:
        return (
            "👑 *YOUR PLAN: OWNER / ULTIMATE (LIFETIME)*\n\n"
            "• Parallel Tasks: 2 simultaneous\n"
            "• Queuing: Unlimited\n"
            "• Status: Active ♾️"
        )
    if not plan_info or not plan_info.get("is_active"):
        remaining = max(0, free_limit - free_used)
        if remaining > 0:
            status_line = f"Active ({remaining} free trials left) 🟢"
        else:
            status_line = "Expired (0 remaining - Upgrade required) 🔒"
        return (
            "🆓 *YOUR PLAN: FREE TRIAL*\n\n"
            f"• Free Ad Accounts: {free_used}/{free_limit} Used\n"
            f"• Free Trials Remaining: {remaining}\n"
            f"• Parallel Tasks: 1 at a time (1-by-1)\n"
            f"• Queuing: Disabled\n"
            f"• Status: {status_line}\n\n"
            "Contact the admin to upgrade to Pro or Ultimate plan."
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
# Styled Inline Keyboards with Native Background Colors
# ==============================================================================
def kb_force_sub():
    """Inline keyboard for channel membership verification."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [InlineKeyboardButton("📢 Join Official Channel ↗️", url=config.REQUIRED_CHANNEL_LINK, style=KeyboardButtonStyle.PRIMARY)],
        [InlineKeyboardButton("⚡ Verify Membership", callback_data="verify_membership", style=KeyboardButtonStyle.SUCCESS)],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_contact_admin():
    """Inline keyboard that directs free users to the configured admin DM to upgrade."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    admin_url = config.ADMIN_CONTACT_URL or f"tg://user?id={config.OWNER_TELEGRAM_ID}"
    keyboard = [
        [InlineKeyboardButton("👑 Contact Admin to Upgrade ↗️", url=admin_url, style=KeyboardButtonStyle.PRIMARY)],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_job_running(job_id: str):
    """Inline keyboard for active running job."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [
            InlineKeyboardButton("📊 Live Status", callback_data="status_refresh", style=KeyboardButtonStyle.PRIMARY),
            InlineKeyboardButton("⏹️ Cancel Job", callback_data=f"cancel_job:{job_id}", style=KeyboardButtonStyle.DANGER),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_job_queued(job_id: str):
    """Inline keyboard for queued job."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [
            InlineKeyboardButton("⏳ Queue Position", callback_data="status_refresh", style=KeyboardButtonStyle.PRIMARY),
            InlineKeyboardButton("🚪 Leave Queue", callback_data=f"cancel_job:{job_id}", style=KeyboardButtonStyle.DANGER),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_status_controls():
    """Inline keyboard for /status command."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [
            InlineKeyboardButton("🔄 Refresh Status", callback_data="status_refresh", style=KeyboardButtonStyle.PRIMARY),
            InlineKeyboardButton("⏹️ Cancel Active Jobs", callback_data="cancel_my_jobs", style=KeyboardButtonStyle.DANGER),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_broadcast_confirm():
    """Inline keyboard for broadcast confirmation."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [
            InlineKeyboardButton("🚀 Confirm & Send", callback_data="broadcast_confirm", style=KeyboardButtonStyle.SUCCESS),
            InlineKeyboardButton("❌ Cancel Broadcast", callback_data="broadcast_cancel", style=KeyboardButtonStyle.DANGER),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_start_sections():
    """Inline keyboard for /start menu with section selection."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [InlineKeyboardButton("📊 Ad Account Automation", callback_data="select_ad_account", style=KeyboardButtonStyle.SUCCESS)],
        [InlineKeyboardButton("⚡ Mass Fix (Multi Accounts)", callback_data="select_mass_fix", style=KeyboardButtonStyle.PRIMARY)],
        [InlineKeyboardButton("🔗 FB Add (Connect FB)", callback_data="select_fb_add", style=KeyboardButtonStyle.PRIMARY)],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_ultimate_process_select():
    """Inline keyboard for Ultimate users to pick automation type upon sending credentials."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import KeyboardButtonStyle
    keyboard = [
        [InlineKeyboardButton("📊 Create Ad Account", callback_data="start_proc_ad_account", style=KeyboardButtonStyle.SUCCESS)],
        [InlineKeyboardButton("🔗 FB Add (Connect FB)", callback_data="start_proc_fb_add", style=KeyboardButtonStyle.PRIMARY)],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel_proc_selection", style=KeyboardButtonStyle.DANGER)],
    ]
    return InlineKeyboardMarkup(keyboard)


def kb_main_reply_keyboard():
    """Reply Keyboard with 4-circle dot box support to open and close."""
    from telegram import KeyboardButton, ReplyKeyboardMarkup
    keyboard = [
        [
            KeyboardButton("📊 Ad Account Automation"),
            KeyboardButton("⚡ Mass Fix"),
        ],
        [
            KeyboardButton("🔗 FB Add"),
            KeyboardButton("👑 My Plan"),
        ],
        [
            KeyboardButton("📊 Job Status"),
            KeyboardButton("⚡ Server Status"),
        ],
        [
            KeyboardButton("📖 Help"),
            KeyboardButton("❌ Close Menu"),
        ],
    ]
    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        is_persistent=False,
        one_time_keyboard=False,
    )


def msg_ultimate_process_select(username: str) -> str:
    """Prompt Ultimate user to choose which automation process to start."""
    return (
        "👑 ULTIMATE AUTOMATION PANEL\n\n"
        f"👤 Account: @{username}\n\n"
        "Please choose which automation process to start:"
    )


def msg_fb_add_prompt() -> str:
    """Prompt for FB Add Instagram credentials."""
    return (
        "🔗 FB ADD AUTOMATION\n\n"
        "Send your Instagram credentials in exactly 3 lines:\n\n"
        "username\n"
        "password\n"
        "2fa_key\n\n"
        "Facebook account will be connected to your Instagram post automatically."
    )


def msg_ad_account_prompt(free_remaining: Optional[int] = None) -> str:
    """Prompt for Ad Account Automation Instagram credentials."""
    trial_str = f"🎁 Free Trial: {free_remaining} free creation(s) remaining\n\n" if free_remaining is not None else ""
    return (
        "📊 AD ACCOUNT AUTOMATION\n\n"
        f"{trial_str}"
        "Send account details in exactly 3 lines:\n\n"
        "username\n"
        "password\n"
        "2fa_key\n\n"
        "Automation will create and configure a Meta Ad Account for your profile."
    )


def msg_fb_add_ultimate_required() -> str:
    """Access denied message when a non-Ultimate user tries to use FB Add."""
    return (
        "🔒 ULTIMATE PLAN REQUIRED\n\n"
        "✨ The FB Add (Connect FB) feature is exclusive to Ultimate Plan users.\n\n"
        "💎 Upgrade to Ultimate Plan for:\n"
        "• Automatic Facebook Session Connection\n"
        "• Dedicated Serial Worker Queue\n"
        "• Priority Processing & Instant Execution\n"
        "• Full Access to All Bot Automations\n\n"
        "👇 Tap below to contact Admin in DM and upgrade your plan:"
    )


def msg_fb_add_success(username: str, job_id: str) -> str:
    """Successful completion message for FB Add."""
    return (
        "✅ FB ADD COMPLETED\n\n"
        f"Instagram: @{username}\n"
        f"Job: #{job_id}\n"
        "Facebook ad account was added successfully."
    )


def msg_fb_add_missing_popup(username: str, job_id: str) -> str:
    """Failure message when Boost Post did not open the required popup."""
    return (
        "❌ FAILED TO ADD FB\n\n"
        f"Instagram: @{username}\n"
        f"Job: #{job_id}\n"
        "Reason: Boost Post did not open the required popup."
    )


def msg_fb_add_failed(username: str, job_id: str, reason: str) -> str:
    """General failure message for FB Add."""
    return (
        "❌ FB ADD FAILED\n\n"
        f"Instagram: @{username}\n"
        f"Job: #{job_id}\n"
        f"Reason: {reason}"
    )


def msg_fb_add_started(username: str, job_id: str) -> str:
    """Started message for FB Add."""
    return (
        f"🚀 FB Add Started\n\n"
        f"Account: @{username}\n"
        f"Job: #{job_id}\n"
        f"Status: Running"
    )


def msg_fb_add_queued(username: str, job_id: str, position: int) -> str:
    """Queued message for FB Add."""
    return (
        f"⏳ FB Add Queued\n\n"
        f"Account: @{username}\n"
        f"Job: #{job_id}\n"
        f"Position: {position}\n\n"
        f"FB Add operates as a serial queue and will start when the worker is free."
    )


def msg_mass_fix_prompt() -> str:
    """Prompt for Ultimate Mass Fix multi-account automation."""
    return (
        "⚡ MASS FIX (MULTI AD ACCOUNTS)\n\n"
        "👑 *Ultimate Plan Feature*\n\n"
        "Send multiple Instagram accounts at once in 3-line blocks:\n\n"
        "`username1`\n"
        "`password1`\n"
        "`2fa_key1`\n\n"
        "`username2`\n"
        "`password2`\n"
        "`2fa_key2`\n\n"
        "`username3`\n"
        "`password3`\n"
        "`2fa_key3`\n\n"
        "⚡ *Parallel Processing:*\n"
        "• Up to 2 accounts run simultaneously in parallel\n"
        "• Remaining accounts stay in queue (pending) and run automatically as slots free up\n"
        "• You will receive completion notifications and billing screenshots for each account!"
    )


def msg_mass_fix_ultimate_required() -> str:
    """Access denied message when a non-Ultimate user tries to use Mass Fix."""
    return (
        "🔒 ULTIMATE PLAN REQUIRED\n\n"
        "✨ The *Mass Fix (Multi Ad Accounts)* feature is exclusive to Ultimate Plan users.\n\n"
        "💎 Upgrade to Ultimate Plan for:\n"
        "• Mass Multi-Account Creation from a single message\n"
        "• 2 Parallel Workers processing accounts simultaneously\n"
        "• Unlimited Queuing for all remaining accounts\n"
        "• Automatic Billing Screenshots & Live Status\n\n"
        "👇 Tap below to contact Admin in DM and upgrade your plan:"
    )


def msg_mass_fix_invalid_format(error_details: Optional[List[str]] = None) -> str:
    """Error message when multi-account input cannot be parsed."""
    err_str = ""
    if error_details:
        err_str = "\n\n⚠️ " + "\n⚠️ ".join(error_details[:5])
    return (
        "❌ INVALID MULTI-ACCOUNT FORMAT\n\n"
        "Please send accounts in 3 lines per account (separated by empty lines):\n\n"
        "username1\n"
        "password1\n"
        "2fa_key1\n\n"
        "username2\n"
        "password2\n"
        "2fa_key2"
        f"{err_str}"
    )


def msg_mass_fix_summary(
    total: int,
    started: int,
    queued: int,
    skipped: int,
    account_items: List[Dict[str, Any]],
) -> str:
    """Structured batch submission report for Mass Fix."""
    lines = [
        "⚡ MASS FIX BATCH SUBMITTED\n",
        f"📊 Total Accounts: {total}",
        f"🟢 Started (Running): {started}",
        f"⏳ Queued (Pending): {queued}",
    ]
    if skipped > 0:
        lines.append(f"⚠️ Skipped / Errors: {skipped}")
    lines.append("\n👥 Account Status:")
    for idx, item in enumerate(account_items, start=1):
        u = item.get("username", "unknown")
        status = item.get("status", "UNKNOWN")
        job_id = item.get("job_id")
        pos = item.get("position")
        reason = item.get("reason", "")
        if status == "STARTED":
            lines.append(f"{idx}. @{u} — 🟢 Running (#{job_id})")
        elif status == "QUEUED":
            pos_str = f" (Pos #{pos})" if pos else ""
            lines.append(f"{idx}. @{u} — ⏳ Queued{pos_str} (#{job_id})")
        elif status == "ALREADY_CREATED":
            lines.append(f"{idx}. @{u} — ⚠️ Skipped (Already Created)")
        elif status == "DUPLICATE":
            lines.append(f"{idx}. @{u} — ⚠️ Skipped (Active Job Exists)")
        elif status == "INVALID_TOTP":
            lines.append(f"{idx}. @{u} — ❌ Invalid 2FA Key")
        else:
            lines.append(f"{idx}. @{u} — ❌ Skipped ({reason or status})")

    lines.append("\nℹ️ Each account will send its result and billing screenshot upon completion.")
    return "\n".join(lines)

