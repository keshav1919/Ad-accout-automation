"""Telegram Bot Message, Command, and Callback Handlers."""
import asyncio
import logging
import time
from typing import Optional, Tuple, List, Dict, Any
from telegram import InputFile, Update
from telegram.error import Forbidden, RetryAfter, TelegramError, BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from automation.instagram import InstagramCredentials, parse_multi_account_credentials
from bot.config import config
from bot.job_manager import Job, job_manager
from bot.fb_add_manager import FBAddJob, fb_add_manager
from bot.messages import (
    msg_welcome,
    msg_help,
    msg_invalid_format,
    msg_invalid_totp,
    msg_duplicate_job,
    msg_account_already_has_ad_account,
    msg_user_limit_reached,
    msg_pro_no_queue,
    msg_free_trial_exhausted,
    msg_job_started,
    msg_job_queued,
    msg_job_success,
    msg_job_failed,
    msg_verification_required,
    msg_status_report,
    msg_server_status,
    msg_force_sub_prompt,
    msg_pro_required,
    msg_plan_congratulations,
    msg_user_plan_info,
    msg_broadcast_preview,
    msg_broadcast_report,
    msg_analytics_report,
    msg_fb_add_prompt,
    msg_ad_account_prompt,
    msg_fb_add_ultimate_required,
    msg_fb_add_success,
    msg_fb_add_missing_popup,
    msg_fb_add_failed,
    msg_fb_add_started,
    msg_fb_add_queued,
    msg_ultimate_process_select,
    msg_mass_fix_prompt,
    msg_mass_fix_ultimate_required,
    msg_mass_fix_invalid_format,
    msg_mass_fix_summary,
    kb_force_sub,
    kb_contact_admin,
    kb_job_running,
    kb_job_queued,
    kb_status_controls,
    kb_broadcast_confirm,
    kb_start_sections,
    kb_ultimate_process_select,
    kb_main_reply_keyboard,
)
from bot.permissions import (
    is_owner,
    is_pro_user,
    is_ultimate_user,
    get_user_plan_type,
    is_channel_member,
    get_user_max_parallel_jobs,
    can_user_queue,
    can_user_run_automation,
    has_free_trials_left,
    get_free_trials_used,
    get_free_trials_remaining,
)
from database.user_service import (
    register_or_update_user,
    get_all_active_users,
    get_user_analytics,
    get_existing_ad_account_for_instagram_user,
    grant_user_plan,
    grant_pro_access,
    grant_ultimate_access,
    revoke_user_plan,
    revoke_pro_access,
    revoke_ultimate_access,
    get_user_plan,
    get_user_free_success_count,
    increment_user_free_success,
    reset_user_free_success,
    mark_user_blocked,
)
from utils.logger import log_event

logger = logging.getLogger(__name__)


def _track_user(update: Update):
    """Auto-register or update user profile and activity timestamp in DB."""
    user = update.effective_user
    if user and isinstance(getattr(user, "id", None), int):
        try:
            username = str(user.username) if isinstance(user.username, str) else None
            first_name = str(user.first_name) if isinstance(user.first_name, str) else None
            last_name = str(user.last_name) if isinstance(user.last_name, str) else None
            register_or_update_user(
                user_id=int(user.id),
                username=username,
                first_name=first_name,
                last_name=last_name,
            )
        except Exception as exc:
            logger.debug(f"User tracking error: {exc}")


async def _check_sub(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Check if the user is a verified channel subscriber.
    If not, blocks execution and sends the Force-Subscribe prompt with green button.
    """
    _track_user(update)
    user = update.effective_user
    if not user:
        return False

    if is_owner(user.id):
        return True

    is_member = await is_channel_member(context.bot, user.id)
    if not is_member:
        if update.effective_message:
            await update.effective_message.reply_text(
                msg_force_sub_prompt(),
                reply_markup=kb_force_sub(),
            )
        return False
    return True


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command with section selection and persistent 4-dot bottom menu."""
    if not await _check_sub(update, context):
        return
    if update.effective_message and update.effective_user:
        user_id = update.effective_user.id
        free_rem = get_free_trials_remaining(user_id) if not is_pro_user(user_id) else None
        await update.effective_message.reply_text(
            msg_welcome(free_remaining=free_rem),
            reply_markup=kb_start_sections(),
        )
        await update.effective_message.reply_text(
            "⚡ Quick navigation menu loaded below (tap the 🎛️ 4-dot icon to open/close):",
            reply_markup=kb_main_reply_keyboard(),
        )
    elif update.effective_message:
        await update.effective_message.reply_text(
            msg_welcome(),
            reply_markup=kb_start_sections(),
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command."""
    if not await _check_sub(update, context):
        return
    if update.effective_message:
        await update.effective_message.reply_text(
            msg_help(),
            reply_markup=kb_main_reply_keyboard(),
        )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /status command: show running and queued jobs with live refresh & cancel buttons."""
    if not await _check_sub(update, context):
        return
    if not update.effective_user or not update.effective_message:
        return

    user_id = update.effective_user.id
    running, queued = job_manager.get_user_jobs(user_id)
    report = msg_status_report(running, queued)
    await update.effective_message.reply_text(report, reply_markup=kb_status_controls())


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /cancel [job_id] command."""
    if not await _check_sub(update, context):
        return
    if not update.effective_user or not update.effective_message:
        return

    user_id = update.effective_user.id
    args = context.args or []
    target_job_id = args[0].strip().lstrip("#") if args else None

    cancelled_ids = await job_manager.cancel_job(user_id, target_job_id)
    if cancelled_ids:
        ids_str = ", ".join(f"#{cid}" for cid in cancelled_ids)
        await update.effective_message.reply_text(f"⏹️ Cancelled job(s): {ids_str}")
    else:
        if target_job_id:
            await update.effective_message.reply_text(f"⚠️ No active or queued job found matching #{target_job_id}.")
        else:
            await update.effective_message.reply_text("ℹ️ You have no active or queued jobs to cancel.")


async def server_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /server command: safe operational diagnostics for Owner."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    user_id = update.effective_user.id
    if not is_owner(user_id):
        return  # Silently ignore non-owner requests

    stats = job_manager.get_system_stats()
    text = msg_server_status(
        running_count=stats["running_count"],
        queued_count=stats["queued_count"],
        global_limit=stats["global_limit"],
        ram_mb=stats["ram_mb"],
        cpu_percent=stats["cpu_percent"],
        uptime_str=stats["uptime_str"],
    )
    await update.effective_message.reply_text(
        text,
        reply_markup=kb_main_reply_keyboard(),
    )


async def analytics_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /stats and /analytics commands for Owner."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    stats = get_user_analytics()
    sys_stats = job_manager.get_system_stats()
    stats["running_jobs"] = sys_stats["running_count"]
    stats["queued_jobs"] = sys_stats["queued_count"]
    await update.effective_message.reply_text(msg_analytics_report(stats))


def _parse_target_user_and_hours(args) -> Tuple[Optional[int], Optional[float]]:
    """Parse a Telegram user ID and optional hours duration from command args."""
    if not args or len(args) < 1:
        return None, None
    try:
        user_id = int(args[0].strip())
        if user_id <= 0:
            return None, None
    except (TypeError, ValueError):
        return None, None

    hours: Optional[float] = None
    if len(args) >= 2:
        try:
            hours = float(args[1].strip())
            if hours <= 0:
                return None, None
        except (TypeError, ValueError):
            return None, None

    return user_id, hours


def _parse_target_user_id(args) -> Optional[int]:
    """Parse a positive Telegram user ID from a command argument list."""
    user_id, _ = _parse_target_user_and_hours(args)
    return user_id


async def addpro_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Grant Pro access with optional expiration by Telegram user ID (Owner only)."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    target_user_id, duration_hours = _parse_target_user_and_hours(context.args or [])
    if target_user_id is None:
        await update.effective_message.reply_text(
            "Usage: /addpro <user_id> [hours]\n"
            "Example: /addpro 123456789 12"
        )
        return
    if is_owner(target_user_id):
        await update.effective_message.reply_text(
            "The owner already has full lifetime access."
        )
        return

    is_new, expires_at = grant_user_plan(
        user_id=target_user_id,
        granted_by=update.effective_user.id,
        plan_type="PRO",
        duration_hours=duration_hours,
    )

    # Attempt to deliver congratulation message to user
    dm_sent = False
    try:
        congrats_text = msg_plan_congratulations(
            plan_type="PRO",
            duration_hours=duration_hours,
            expires_at=expires_at,
        )
        await context.bot.send_message(
            chat_id=target_user_id,
            text=congrats_text,
            parse_mode="Markdown",
        )
        dm_sent = True
    except Exception as dm_err:
        logger.warning(f"Could not send congratulations DM to {target_user_id}: {dm_err}")

    # Reply to owner
    dur_label = f" for {int(duration_hours) if duration_hours.is_integer() else duration_hours} hours" if duration_hours else " (Lifetime)"
    dm_status = "🎉 User was notified via DM." if dm_sent else "⚠️ User not DM'd (bot not started or blocked)."
    await update.effective_message.reply_text(
        f"✅ Pro plan enabled for user `{target_user_id}`{dur_label}.\n{dm_status}",
        parse_mode="Markdown",
    )


async def addultimate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Grant Ultimate access with optional expiration by Telegram user ID (Owner only)."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    target_user_id, duration_hours = _parse_target_user_and_hours(context.args or [])
    if target_user_id is None:
        await update.effective_message.reply_text(
            "Usage: /addultimate <user_id> [hours]\n"
            "Example: /addultimate 74839023 24"
        )
        return
    if is_owner(target_user_id):
        await update.effective_message.reply_text(
            "The owner already has full lifetime access."
        )
        return

    is_new, expires_at = grant_user_plan(
        user_id=target_user_id,
        granted_by=update.effective_user.id,
        plan_type="ULTIMATE",
        duration_hours=duration_hours,
    )

    # Attempt to deliver congratulation message to user
    dm_sent = False
    try:
        congrats_text = msg_plan_congratulations(
            plan_type="ULTIMATE",
            duration_hours=duration_hours,
            expires_at=expires_at,
        )
        await context.bot.send_message(
            chat_id=target_user_id,
            text=congrats_text,
            parse_mode="Markdown",
        )
        dm_sent = True
    except Exception as dm_err:
        logger.warning(f"Could not send congratulations DM to {target_user_id}: {dm_err}")

    # Reply to owner
    dur_label = f" for {int(duration_hours) if duration_hours.is_integer() else duration_hours} hours" if duration_hours else " (Lifetime)"
    dm_status = "🎉 User was notified via DM." if dm_sent else "⚠️ User not DM'd (bot not started or blocked)."
    await update.effective_message.reply_text(
        f"👑 Ultimate plan enabled for user `{target_user_id}`{dur_label}.\n{dm_status}",
        parse_mode="Markdown",
    )


async def removepro_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Revoke Pro / Ultimate access by Telegram user ID (Owner only)."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    target_user_id = _parse_target_user_id(context.args or [])
    if target_user_id is None:
        await update.effective_message.reply_text("Usage: /removepro <user_id>")
        return
    if is_owner(target_user_id):
        await update.effective_message.reply_text(
            "The owner always has access and cannot be removed."
        )
        return

    removed = revoke_user_plan(target_user_id)
    if removed:
        await update.effective_message.reply_text(
            f"Plan removed from user {target_user_id}."
        )
    else:
        await update.effective_message.reply_text(
            f"User {target_user_id} does not have an active plan."
        )


async def removeultimate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Revoke Ultimate access by Telegram user ID (Owner only)."""
    await removepro_command(update, context)


async def plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /plan and /myplan commands to view user subscription details."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return

    user_id = update.effective_user.id
    is_owner_user = is_owner(user_id)
    plan_info = get_user_plan(user_id)
    free_used = get_free_trials_used(user_id)
    text = msg_user_plan_info(
        plan_info,
        is_owner_user=is_owner_user,
        free_used=free_used,
        free_limit=config.FREE_TRIAL_LIMIT,
    )
    await update.effective_message.reply_text(
        text,
        parse_mode="Markdown",
        reply_markup=kb_main_reply_keyboard(),
    )


async def resetfree_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Reset free trial usage count for a user (Owner only)."""
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    target_user_id = _parse_target_user_id(context.args or [])
    if target_user_id is None:
        await update.effective_message.reply_text("Usage: /resetfree <user_id>")
        return

    reset_user_free_success(target_user_id)
    await update.effective_message.reply_text(
        f"✅ Free trial count reset to 0 for user `{target_user_id}`.",
        parse_mode="Markdown",
    )


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle /broadcast command (Owner only).
    Can be used by replying to any message (text, photo, video, document, etc.)
    or with text directly: /broadcast <message>
    """
    _track_user(update)
    if not update.effective_user or not update.effective_message:
        return
    if not is_owner(update.effective_user.id):
        return

    msg = update.effective_message
    target_msg = msg.reply_to_message or (msg if context.args else None)

    if not target_msg:
        await msg.reply_text(
            "ℹ️ *How to Broadcast:*\n\n"
            "1. Reply to any message (text, photo, video, document, sticker, audio) with `/broadcast`\n"
            "OR\n"
            "2. Type `/broadcast Your announcement text here`",
            parse_mode="Markdown"
        )
        return

    # Determine media type for preview
    if target_msg.photo:
        media_type = "photo"
    elif target_msg.video:
        media_type = "video"
    elif target_msg.animation:
        media_type = "animation / GIF"
    elif target_msg.document:
        media_type = "document"
    elif target_msg.audio or target_msg.voice:
        media_type = "audio / voice"
    elif target_msg.sticker:
        media_type = "sticker"
    else:
        media_type = "text message"

    active_users = get_all_active_users()
    context.user_data["pending_broadcast"] = {
        "from_chat_id": target_msg.chat_id,
        "message_id": target_msg.message_id,
    }

    await msg.reply_text(
        msg_broadcast_preview(target_count=len(active_users), media_type=media_type),
        reply_markup=kb_broadcast_confirm(),
    )


async def handle_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Process inline keyboard button clicks."""
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return

    user_id = update.effective_user.id
    data = query.data

    # 1. Channel membership verification check
    if data == "verify_membership":
        is_member = await is_channel_member(context.bot, user_id)
        if is_member:
            await query.answer(text="✅ Membership verified successfully!", show_alert=True)
            try:
                await query.edit_message_text(
                    "🟢 Verified! You now have full access to the bot.\n\n"
                    "Send your Instagram credentials in 3 lines:\n\n"
                    "username\npassword\n2fa_key\n\n"
                    "Or use /help for instructions."
                )
            except Exception:
                pass
        else:
            await query.answer(
                text="❌ You have not joined the channel yet! Please join the channel first, then click Verify.",
                show_alert=True
            )

    # 2. Refresh status
    elif data == "status_refresh":
        running, queued = job_manager.get_user_jobs(user_id)
        report = msg_status_report(running, queued)
        try:
            await query.edit_message_text(report, reply_markup=kb_status_controls())
        except Exception:
            pass
        await query.answer(text="Status refreshed 🟢")

    # 3. Cancel single job
    elif data.startswith("cancel_job:"):
        job_id = data.split(":", 1)[1]
        cancelled = await job_manager.cancel_job(user_id, job_id)
        if cancelled:
            await query.answer(text=f"Job #{job_id} cancelled 🔴", show_alert=True)
            try:
                await query.edit_message_text(f"⏹️ Job #{job_id} has been cancelled.")
            except Exception:
                pass
        else:
            await query.answer(text="⚠️ Job not found or already finished.", show_alert=True)

    # 4. Cancel all user jobs
    elif data == "cancel_my_jobs":
        cancelled = await job_manager.cancel_job(user_id)
        if cancelled:
            ids_str = ", ".join(f"#{cid}" for cid in cancelled)
            await query.answer(text="All active jobs cancelled 🔴", show_alert=True)
            try:
                await query.edit_message_text(f"⏹️ Cancelled job(s): {ids_str}")
            except Exception:
                pass
        else:
            await query.answer(text="ℹ️ No active jobs to cancel.", show_alert=True)

    # 5. Broadcast confirmation
    elif data == "broadcast_confirm":
        if not is_owner(user_id):
            await query.answer(text="Unauthorized", show_alert=True)
            return

        pending = context.user_data.pop("pending_broadcast", None)
        if not pending:
            await query.answer(text="No pending broadcast found.", show_alert=True)
            return

        await query.edit_message_text("⏳ Broadcast in progress... Please wait.")
        await query.answer()

        from_chat_id = pending["from_chat_id"]
        msg_id = pending["message_id"]

        # Run broadcast in background
        asyncio.create_task(
            _execute_broadcast(context.bot, user_id, from_chat_id, msg_id)
        )

    # 6. Broadcast cancel
    elif data == "broadcast_cancel":
        if not is_owner(user_id):
            await query.answer(text="Unauthorized", show_alert=True)
            return
        context.user_data.pop("pending_broadcast", None)
        try:
            await query.edit_message_text("❌ Broadcast cancelled.")
        except Exception:
            pass
        await query.answer(text="Broadcast cancelled")

    # 7. Section Selection: Ad Account Automation
    elif data == "select_ad_account":
        context.user_data["automation_section"] = "ad_account"
        await query.answer(text="Selected: Ad Account Automation 📊")
        free_rem = get_free_trials_remaining(user_id) if not is_pro_user(user_id) else None
        prompt_text = msg_ad_account_prompt(free_remaining=free_rem)
        try:
            await query.edit_message_text(prompt_text)
        except Exception:
            if update.effective_chat:
                await context.bot.send_message(chat_id=update.effective_chat.id, text=prompt_text)

    # 8. Section Selection: Mass Fix (Ultimate Only)
    elif data == "select_mass_fix":
        if not is_ultimate_user(user_id):
            await query.answer(text="Ultimate Plan Required 🔒", show_alert=True)
            req_text = msg_mass_fix_ultimate_required()
            try:
                await query.edit_message_text(req_text, reply_markup=kb_contact_admin())
            except Exception:
                if update.effective_chat:
                    await context.bot.send_message(chat_id=update.effective_chat.id, text=req_text, reply_markup=kb_contact_admin())
            return

        context.user_data["automation_section"] = "mass_fix"
        await query.answer(text="Selected: Mass Fix ⚡")
        prompt_text = msg_mass_fix_prompt()
        try:
            await query.edit_message_text(prompt_text, parse_mode="Markdown")
        except Exception:
            if update.effective_chat:
                await context.bot.send_message(chat_id=update.effective_chat.id, text=prompt_text, parse_mode="Markdown")

    # 9. Section Selection: FB Add
    elif data == "select_fb_add":
        if not is_ultimate_user(user_id):
            await query.answer(text="Ultimate Plan Required 🔒", show_alert=True)
            req_text = msg_fb_add_ultimate_required()
            try:
                await query.edit_message_text(req_text, reply_markup=kb_contact_admin())
            except Exception:
                if update.effective_chat:
                    await context.bot.send_message(chat_id=update.effective_chat.id, text=req_text, reply_markup=kb_contact_admin())
            return

        context.user_data["automation_section"] = "fb_add"
        await query.answer(text="Selected: FB Add 🔗")
        fb_prompt = msg_fb_add_prompt()
        try:
            await query.edit_message_text(fb_prompt)
        except Exception:
            if update.effective_chat:
                await context.bot.send_message(chat_id=update.effective_chat.id, text=fb_prompt)

    # 9. Ultimate Process Selection: Ad Account
    elif data == "start_proc_ad_account":
        if not is_ultimate_user(user_id):
            await query.answer("Ultimate access required.", show_alert=True)
            return
        pending = context.user_data.pop("pending_credentials", None)
        if not pending:
            await query.answer("⚠️ Credentials expired. Please send 3 lines again.", show_alert=True)
            try:
                await query.edit_message_text("⚠️ No pending credentials found. Please send your 3 lines again.")
            except Exception:
                pass
            return
        await query.answer("Starting Ad Account Automation 📊")
        await _start_ad_account_job(
            context=context,
            user_id=user_id,
            chat_id=update.effective_chat.id,
            username=pending["username"],
            password=pending["password"],
            totp_secret=pending["totp_secret"],
            query=query,
        )

    # 10. Ultimate Process Selection: FB Add
    elif data == "start_proc_fb_add":
        if not is_ultimate_user(user_id):
            await query.answer("Ultimate access required.", show_alert=True)
            return
        pending = context.user_data.pop("pending_credentials", None)
        if not pending:
            await query.answer("⚠️ Credentials expired. Please send 3 lines again.", show_alert=True)
            try:
                await query.edit_message_text("⚠️ No pending credentials found. Please send your 3 lines again.")
            except Exception:
                pass
            return
        await query.answer("Starting FB Add 🔗")
        await _start_fb_add_job(
            context=context,
            user_id=user_id,
            chat_id=update.effective_chat.id,
            username=pending["username"],
            password=pending["password"],
            totp_secret=pending["totp_secret"],
            query=query,
        )

    # 11. Cancel Process Selection
    elif data == "cancel_proc_selection":
        context.user_data.pop("pending_credentials", None)
        await query.answer("Cancelled")
        try:
            await query.edit_message_text("❌ Process selection cancelled.")
        except Exception:
            pass



async def _execute_broadcast(bot, admin_user_id: int, from_chat_id: int, message_id: int):
    """Broadcast message to all active users with rate limiting and error handling."""
    users = get_all_active_users()
    total = len(users)
    sent = 0
    blocked = 0
    start_time = time.time()

    log_event("info", f"Admin {admin_user_id} started broadcasting to {total} users.")

    for user in users:
        try:
            await bot.copy_message(
                chat_id=user.user_id,
                from_chat_id=from_chat_id,
                message_id=message_id,
            )
            sent += 1
        except Forbidden:
            # User blocked the bot
            mark_user_blocked(user.user_id)
            blocked += 1
        except RetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            try:
                await bot.copy_message(
                    chat_id=user.user_id,
                    from_chat_id=from_chat_id,
                    message_id=message_id,
                )
                sent += 1
            except Exception:
                blocked += 1
        except Exception as exc:
            logger.debug(f"Failed delivery to {user.user_id}: {exc}")
            blocked += 1

        # Rate-limiting: ~25 messages/sec
        await asyncio.sleep(0.04)

    duration = time.time() - start_time
    report = msg_broadcast_report(total=total, sent=sent, blocked=blocked, duration_secs=duration)
    log_event("info", f"Broadcast finished in {duration:.1f}s. Sent: {sent}, Blocked/Failed: {blocked}")

    try:
        await bot.send_message(chat_id=admin_user_id, text=report)
    except Exception as exc:
        log_event("error", f"Could not send broadcast report to admin: {exc}")


async def _start_ad_account_job(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    chat_id: int,
    username: str,
    password: str,
    totp_secret: Optional[str] = None,
    reply_to_message=None,
    query=None,
):
    """Submit and dispatch an Ad Account automation job."""
    async def on_job_completed(job: Job):
        """Callback invoked when automation finishes."""
        try:
            if job.status == "SUCCESS":
                ad_id = job.created_account.get("ad_account_id") if job.created_account else "Verified"
                ad_name = job.created_account.get("ad_account_name") if job.created_account else config.AD_ACCOUNT_NAME
                
                free_trial_text = None
                if not is_pro_user(job.user_id):
                    new_count = increment_user_free_success(job.user_id)
                    remaining = max(0, config.FREE_TRIAL_LIMIT - new_count)
                    if remaining == 0:
                        free_trial_text = (
                            f"🎁 Free Trial: {new_count}/{config.FREE_TRIAL_LIMIT} used (0 remaining).\n"
                            f"⚠️ You have used all {config.FREE_TRIAL_LIMIT} free trial Ad Accounts. "
                            "To continue creating Ad Accounts, please purchase a Pro or Ultimate plan."
                        )
                    else:
                        free_trial_text = f"🎁 Free Trial: {new_count}/{config.FREE_TRIAL_LIMIT} used ({remaining} remaining)."

                reply = msg_job_success(
                    username=job.username,
                    ad_account_id=ad_id,
                    ad_account_name=ad_name,
                    password=job.password_backup,
                    totp_secret=job.totp_secret_backup,
                    free_trial_info=free_trial_text,
                )
            elif job.status == "VERIFICATION_REQUIRED":
                reply = msg_verification_required(job.username)
            elif job.status == "CANCELLED":
                reply = f"⏹️ Automation cancelled for @{job.username} (Job #{job.job_id})."
            else:
                reply = msg_job_failed(job.username, job.job_id, job.error_category or "Automation failed")

            try:
                await context.bot.send_message(chat_id=job.chat_id, text=reply)
            except Exception as result_exc:
                log_event(
                    "error",
                    f"Failed sending result message to chat {job.chat_id}: {result_exc}",
                )

            if job.billing_screenshot:
                try:
                    await context.bot.send_photo(
                        chat_id=job.chat_id,
                        photo=InputFile(
                            job.billing_screenshot,
                            filename=f"billing-{job.job_id}.jpg",
                        ),
                        caption=(
                            f"Billing and Payments 💳 "
                            f"@{job.username} (Job #{job.job_id})."
                        ),
                    )
                except Exception as photo_exc:
                    log_event(
                        "error",
                        f"Failed sending billing screenshot to chat {job.chat_id}: {photo_exc}",
                    )
                    await context.bot.send_message(
                        chat_id=job.chat_id,
                        text="The billing screenshot could not be delivered. The browser will now close.",
                    )
            elif job.billing_screenshot_attempted:
                await context.bot.send_message(
                    chat_id=job.chat_id,
                    text=(
                        "The billing-details screenshot could not be captured after "
                        "the creation attempt. The automation browser will now close."
                    ),
                )
        except Exception as exc:
            log_event("error", f"Failed sending completion message to chat {job.chat_id}: {exc}")

    job, result_code = await job_manager.submit_job(
        user_id=user_id,
        chat_id=chat_id,
        username=username,
        password=password,
        totp_secret=totp_secret,
        callback=on_job_completed,
    )

    async def send_response(text: str, reply_markup=None):
        if query:
            try:
                await query.edit_message_text(text, reply_markup=reply_markup)
                return
            except Exception:
                pass
        if reply_to_message:
            await reply_to_message.reply_text(text, reply_markup=reply_markup)
        else:
            await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)

    if result_code == "ALREADY_CREATED":
        existing = get_existing_ad_account_for_instagram_user(username)
        ad_id = existing.ad_account_id if existing else None
        ad_name = existing.ad_account_name if existing else None
        await send_response(
            msg_account_already_has_ad_account(
                username=username,
                ad_account_id=ad_id,
                ad_account_name=ad_name,
            )
        )
    elif result_code == "FREE_TRIAL_EXHAUSTED":
        await send_response(
            msg_free_trial_exhausted(used=config.FREE_TRIAL_LIMIT, max_trials=config.FREE_TRIAL_LIMIT),
            reply_markup=kb_contact_admin(),
        )
    elif result_code == "DUPLICATE":
        await send_response(msg_duplicate_job(username))
    elif result_code == "PRO_NO_QUEUE":
        await send_response(msg_pro_no_queue())
    elif result_code == "USER_LIMIT":
        max_jobs = get_user_max_parallel_jobs(user_id)
        await send_response(msg_user_limit_reached(max_jobs))
    elif result_code == "INVALID_TOTP":
        await send_response(msg_invalid_totp())
    elif result_code == "STARTED" and job:
        await send_response(
            msg_job_started(job.username, job.job_id),
            reply_markup=kb_job_running(job.job_id),
        )
    elif result_code == "QUEUED" and job:
        await send_response(
            msg_job_queued(job.username, job.job_id, job.position),
            reply_markup=kb_job_queued(job.job_id),
        )


async def _start_fb_add_job(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    chat_id: int,
    username: str,
    password: str,
    totp_secret: Optional[str] = None,
    reply_to_message=None,
    query=None,
):
    """Submit and dispatch an FB Add automation job."""
    async def send_response(text: str, reply_markup=None):
        if query:
            try:
                await query.edit_message_text(text, reply_markup=reply_markup)
                return
            except Exception:
                pass
        if reply_to_message:
            await reply_to_message.reply_text(text, reply_markup=reply_markup)
        else:
            await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)

    if not is_ultimate_user(user_id):
        await send_response(
            msg_fb_add_ultimate_required(),
            reply_markup=kb_contact_admin(),
        )
        return

    async def on_fb_add_completed(fb_job: FBAddJob):
        """Callback invoked when FB Add finishes."""
        try:
            if fb_job.status == "SUCCESS":
                reply = msg_fb_add_success(username=fb_job.username, job_id=fb_job.job_id)
            elif fb_job.status == "MISSING_POPUP":
                reply = msg_fb_add_missing_popup(username=fb_job.username, job_id=fb_job.job_id)
            elif fb_job.status == "CANCELLED":
                reply = f"⏹️ FB Add cancelled for @{fb_job.username} (Job #{fb_job.job_id})."
            else:
                reason = (
                    fb_job.result.reason
                    if fb_job.result and fb_job.result.reason
                    else "Automation failed"
                )
                reply = msg_fb_add_failed(
                    username=fb_job.username, job_id=fb_job.job_id, reason=reason
                )

            await context.bot.send_message(chat_id=fb_job.chat_id, text=reply)

            if fb_job.screenshot:
                try:
                    await context.bot.send_photo(
                        chat_id=fb_job.chat_id,
                        photo=InputFile(
                            fb_job.screenshot,
                            filename=f"fb-add-{fb_job.job_id}.jpg",
                        ),
                        caption=f"FB Add 📸 @{fb_job.username} (Job #{fb_job.job_id})",
                    )
                except Exception as photo_exc:
                    log_event(
                        "error",
                        f"Failed sending FB Add screenshot to {fb_job.chat_id}: {photo_exc}",
                    )
        except Exception as exc:
            log_event(
                "error",
                f"Failed sending FB Add completion to {fb_job.chat_id}: {exc}",
            )

    fb_job, result_code = await fb_add_manager.submit_job(
        user_id=user_id,
        chat_id=chat_id,
        username=username,
        password=password,
        totp_secret=totp_secret,
        callback=on_fb_add_completed,
    )

    if result_code == "UNAUTHORIZED":
        await send_response(
            msg_fb_add_ultimate_required(),
            reply_markup=kb_contact_admin(),
        )
    elif result_code == "DUPLICATE":
        await send_response(msg_duplicate_job(username))
    elif result_code == "INVALID_TOTP":
        await send_response(msg_invalid_totp())
    elif result_code == "STARTED" and fb_job:
        await send_response(
            msg_fb_add_started(fb_job.username, fb_job.job_id),
            reply_markup=kb_job_running(fb_job.job_id),
        )
    elif result_code == "QUEUED" and fb_job:
        await send_response(
            msg_fb_add_queued(fb_job.username, fb_job.job_id, fb_job.position),
            reply_markup=kb_job_queued(fb_job.job_id),
        )


async def _start_mass_fix_batch(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    chat_id: int,
    accounts: List[InstagramCredentials],
    reply_to_message=None,
):
    """Submit a batch of accounts for Mass Fix Ad Account automation."""
    account_results: List[Dict[str, Any]] = []
    started_count = 0
    queued_count = 0
    skipped_count = 0

    async def on_job_completed(job: Job):
        """Callback invoked when automation finishes for a job."""
        try:
            if job.status == "SUCCESS":
                ad_id = job.created_account.get("ad_account_id") if job.created_account else "Verified"
                ad_name = job.created_account.get("ad_account_name") if job.created_account else config.AD_ACCOUNT_NAME

                free_trial_text = None
                if not is_pro_user(job.user_id):
                    new_count = increment_user_free_success(job.user_id)
                    remaining = max(0, config.FREE_TRIAL_LIMIT - new_count)
                    if remaining == 0:
                        free_trial_text = (
                            f"🎁 Free Trial: {new_count}/{config.FREE_TRIAL_LIMIT} used (0 remaining).\n"
                            f"⚠️ You have used all {config.FREE_TRIAL_LIMIT} free trial Ad Accounts. "
                            "To continue creating Ad Accounts, please purchase a Pro or Ultimate plan."
                        )
                    else:
                        free_trial_text = f"🎁 Free Trial: {new_count}/{config.FREE_TRIAL_LIMIT} used ({remaining} remaining)."

                reply = msg_job_success(
                    username=job.username,
                    ad_account_id=ad_id,
                    ad_account_name=ad_name,
                    password=job.password_backup,
                    totp_secret=job.totp_secret_backup,
                    free_trial_info=free_trial_text,
                )
            elif job.status == "VERIFICATION_REQUIRED":
                reply = msg_verification_required(job.username)
            elif job.status == "CANCELLED":
                reply = f"⏹️ Automation cancelled for @{job.username} (Job #{job.job_id})."
            else:
                reply = msg_job_failed(job.username, job.job_id, job.error_category or "Automation failed")

            try:
                await context.bot.send_message(chat_id=job.chat_id, text=reply)
            except Exception as result_exc:
                log_event(
                    "error",
                    f"Failed sending result message to chat {job.chat_id}: {result_exc}",
                )

            if job.billing_screenshot:
                try:
                    await context.bot.send_photo(
                        chat_id=job.chat_id,
                        photo=InputFile(
                            job.billing_screenshot,
                            filename=f"billing-{job.job_id}.jpg",
                        ),
                        caption=(
                            f"Billing and Payments 💳 "
                            f"@{job.username} (Job #{job.job_id})."
                        ),
                    )
                except Exception as photo_exc:
                    log_event(
                        "error",
                        f"Failed sending billing screenshot to chat {job.chat_id}: {photo_exc}",
                    )
                    await context.bot.send_message(
                        chat_id=job.chat_id,
                        text="The billing screenshot could not be delivered. The browser will now close.",
                    )
            elif job.billing_screenshot_attempted:
                await context.bot.send_message(
                    chat_id=job.chat_id,
                    text=(
                        "The billing-details screenshot could not be captured after "
                        "the creation attempt. The automation browser will now close."
                    ),
                )
        except Exception as exc:
            log_event("error", f"Failed sending completion message to chat {job.chat_id}: {exc}")

    for creds in accounts:
        job, result_code = await job_manager.submit_job(
            user_id=user_id,
            chat_id=chat_id,
            username=creds.username,
            password=creds.password,
            totp_secret=creds.totp_secret,
            callback=on_job_completed,
        )

        item: Dict[str, Any] = {
            "username": creds.username,
            "status": result_code,
            "job_id": job.job_id if job else None,
            "position": job.position if job else None,
        }

        if result_code == "STARTED":
            started_count += 1
        elif result_code == "QUEUED":
            queued_count += 1
        else:
            skipped_count += 1
            item["reason"] = result_code

        account_results.append(item)

    summary_text = msg_mass_fix_summary(
        total=len(accounts),
        started=started_count,
        queued=queued_count,
        skipped=skipped_count,
        account_items=account_results,
    )

    if reply_to_message:
        await reply_to_message.reply_text(summary_text, reply_markup=kb_main_reply_keyboard())
    else:
        await context.bot.send_message(chat_id=chat_id, text=summary_text, reply_markup=kb_main_reply_keyboard())


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Parse credentials message and handle quick reply keyboard buttons."""
    if not await _check_sub(update, context):
        return

    if not update.effective_message or not update.effective_user or not update.effective_chat:
        return

    text = (update.effective_message.text or "").strip()
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    # 1. Quick navigation buttons from the 4-dot persistent bottom menu
    clean_text = text.lower()
    if clean_text in ("📊 ad account automation", "ad account automation"):
        context.user_data["automation_section"] = "ad_account"
        free_rem = get_free_trials_remaining(user_id) if not is_pro_user(user_id) else None
        await update.effective_message.reply_text(
            msg_ad_account_prompt(free_remaining=free_rem),
            reply_markup=kb_main_reply_keyboard(),
        )
        return

    if clean_text in ("⚡ mass fix", "mass fix", "⚡ mass fix (multi accounts)", "mass fix (multi accounts)"):
        if not is_ultimate_user(user_id):
            await update.effective_message.reply_text(
                msg_mass_fix_ultimate_required(),
                reply_markup=kb_contact_admin(),
            )
            return
        context.user_data["automation_section"] = "mass_fix"
        await update.effective_message.reply_text(
            msg_mass_fix_prompt(),
            parse_mode="Markdown",
            reply_markup=kb_main_reply_keyboard(),
        )
        return

    if clean_text in ("🔗 fb add", "fb add", "🔗 fb add (connect fb)", "fb add (connect fb)"):
        if not is_ultimate_user(user_id):
            await update.effective_message.reply_text(
                msg_fb_add_ultimate_required(),
                reply_markup=kb_contact_admin(),
            )
            return
        context.user_data["automation_section"] = "fb_add"
        await update.effective_message.reply_text(
            msg_fb_add_prompt(),
            reply_markup=kb_main_reply_keyboard(),
        )
        return

    if clean_text in ("👑 my plan", "my plan"):
        await plan_command(update, context)
        return

    if clean_text in ("📊 job status", "job status"):
        await status_command(update, context)
        return

    if clean_text in ("📖 help", "help"):
        await help_command(update, context)
        return

    if clean_text in ("⚡ server status", "server status"):
        await server_command(update, context)
        return

    if clean_text in ("❌ close menu", "close menu", "close"):
        from telegram import ReplyKeyboardRemove
        await update.effective_message.reply_text(
            "Menu closed. Tap the 🎛️ 4-dot icon or send /start to reopen anytime.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    # 2. Parse credentials input (single or multi account)
    section = context.user_data.get("automation_section")
    raw_lines = text.splitlines()
    lines = [line.strip() for line in raw_lines if line.strip()]

    # Check if input represents multiple accounts or if in Mass Fix mode
    is_multi_input = (
        section == "mass_fix"
        or len(lines) > 3
        or ("\n\n" in text and len([b for b in text.split("\n\n") if b.strip()]) > 1)
    )

    if is_multi_input:
        if not is_ultimate_user(user_id):
            await update.effective_message.reply_text(
                msg_mass_fix_ultimate_required(),
                reply_markup=kb_contact_admin(),
            )
            return

        parsed_accounts, parse_errors = parse_multi_account_credentials(text)
        if not parsed_accounts:
            await update.effective_message.reply_text(
                msg_mass_fix_invalid_format(parse_errors),
                reply_markup=kb_main_reply_keyboard(),
            )
            return

        if len(parsed_accounts) == 1 and section != "mass_fix":
            # Single account received outside mass_fix section
            single_acc = parsed_accounts[0]
            if section == "ad_account":
                await _start_ad_account_job(
                    context=context,
                    user_id=user_id,
                    chat_id=chat_id,
                    username=single_acc.username,
                    password=single_acc.password,
                    totp_secret=single_acc.totp_secret,
                    reply_to_message=update.effective_message,
                )
            elif section == "fb_add":
                await _start_fb_add_job(
                    context=context,
                    user_id=user_id,
                    chat_id=chat_id,
                    username=single_acc.username,
                    password=single_acc.password,
                    totp_secret=single_acc.totp_secret,
                    reply_to_message=update.effective_message,
                )
            else:
                context.user_data["pending_credentials"] = {
                    "username": single_acc.username,
                    "password": single_acc.password,
                    "totp_secret": single_acc.totp_secret,
                }
                await update.effective_message.reply_text(
                    msg_ultimate_process_select(single_acc.username),
                    reply_markup=kb_ultimate_process_select(),
                )
            return

        # Start mass fix batch
        await _start_mass_fix_batch(
            context=context,
            user_id=user_id,
            chat_id=chat_id,
            accounts=parsed_accounts,
            reply_to_message=update.effective_message,
        )
        return

    # Single 3-line format validation
    if len(lines) != 3:
        await update.effective_message.reply_text(
            msg_invalid_format(),
            reply_markup=kb_main_reply_keyboard(),
        )
        return

    username, password, totp_secret = lines[0], lines[1], lines[2]

    # If Ultimate user (or owner), present process selection if not in specific section
    if is_ultimate_user(user_id):
        if section == "ad_account":
            await _start_ad_account_job(
                context=context,
                user_id=user_id,
                chat_id=chat_id,
                username=username,
                password=password,
                totp_secret=totp_secret,
                reply_to_message=update.effective_message,
            )
            return
        elif section == "fb_add":
            await _start_fb_add_job(
                context=context,
                user_id=user_id,
                chat_id=chat_id,
                username=username,
                password=password,
                totp_secret=totp_secret,
                reply_to_message=update.effective_message,
            )
            return

        context.user_data["pending_credentials"] = {
            "username": username,
            "password": password,
            "totp_secret": totp_secret,
        }
        await update.effective_message.reply_text(
            msg_ultimate_process_select(username),
            reply_markup=kb_ultimate_process_select(),
        )
        return

    # For non-ultimate users (Free Trial / Pro)
    if section == "fb_add":
        await update.effective_message.reply_text(
            msg_fb_add_ultimate_required(),
            reply_markup=kb_contact_admin(),
        )
        return

    await _start_ad_account_job(
        context=context,
        user_id=user_id,
        chat_id=chat_id,
        username=username,
        password=password,
        totp_secret=totp_secret,
        reply_to_message=update.effective_message,
    )


def register_handlers(app: Application):
    """Attach command, message, and callback handlers to Telegram application."""
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("plan", plan_command))
    app.add_handler(CommandHandler("myplan", plan_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("cancel", cancel_command))
    app.add_handler(CommandHandler("server", server_command))
    app.add_handler(CommandHandler("stats", analytics_command))
    app.add_handler(CommandHandler("analytics", analytics_command))
    app.add_handler(CommandHandler("addpro", addpro_command))
    app.add_handler(CommandHandler("addultimate", addultimate_command))
    app.add_handler(CommandHandler("removepro", removepro_command))
    app.add_handler(CommandHandler("removeultimate", removeultimate_command))
    app.add_handler(CommandHandler("resetfree", resetfree_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CallbackQueryHandler(handle_callback_query))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
