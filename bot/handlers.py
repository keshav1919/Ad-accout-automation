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

from bot.config import config
from bot.job_manager import Job, job_manager
from bot.messages import (
    msg_welcome,
    msg_help,
    msg_invalid_format,
    msg_invalid_totp,
    msg_duplicate_job,
    msg_account_already_has_ad_account,
    msg_user_limit_reached,
    msg_pro_no_queue,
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
    kb_force_sub,
    kb_contact_admin,
    kb_job_running,
    kb_job_queued,
    kb_status_controls,
    kb_broadcast_confirm,
)
from bot.permissions import (
    is_owner,
    is_pro_user,
    is_ultimate_user,
    get_user_plan_type,
    is_channel_member,
    get_user_max_parallel_jobs,
    can_user_queue,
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

    if not is_pro_user(user.id):
        if update.effective_message:
            await update.effective_message.reply_text(
                msg_pro_required(),
                reply_markup=kb_contact_admin(),
            )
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
    """Handle /start command."""
    if not await _check_sub(update, context):
        return
    if update.effective_message:
        await update.effective_message.reply_text(msg_welcome())


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command."""
    if not await _check_sub(update, context):
        return
    if update.effective_message:
        await update.effective_message.reply_text(msg_help())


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
    await update.effective_message.reply_text(text)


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
    text = msg_user_plan_info(plan_info, is_owner_user=is_owner_user)
    await update.effective_message.reply_text(text, parse_mode="Markdown")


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

    if not is_pro_user(user_id):
        await query.answer(text="Pro plan required. Contact the admin.", show_alert=True)
        try:
            await query.edit_message_text(
                msg_pro_required(),
                reply_markup=kb_contact_admin(),
            )
        except Exception:
            pass
        return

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


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Parse 3-line credentials message and trigger automation."""
    if not await _check_sub(update, context):
        return

    if not update.effective_message or not update.effective_user or not update.effective_chat:
        return

    text = update.effective_message.text or ""
    raw_lines = text.strip().splitlines()
    lines = [line.strip() for line in raw_lines if line.strip()]

    # Validate exact 3-line input format
    if len(lines) != 3:
        await update.effective_message.reply_text(msg_invalid_format())
        return

    username, password, totp_secret = lines[0], lines[1], lines[2]
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    async def on_job_completed(job: Job):
        """Callback invoked when automation finishes."""
        try:
            if job.status == "SUCCESS":
                ad_id = job.created_account.get("ad_account_id") if job.created_account else "Verified"
                ad_name = job.created_account.get("ad_account_name") if job.created_account else config.AD_ACCOUNT_NAME
                reply = msg_job_success(
                    username=job.username,
                    ad_account_id=ad_id,
                    ad_account_name=ad_name,
                    password=job.password_backup,
                    totp_secret=job.totp_secret_backup,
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

    if result_code == "ALREADY_CREATED":
        existing = get_existing_ad_account_for_instagram_user(username)
        ad_id = existing.ad_account_id if existing else None
        ad_name = existing.ad_account_name if existing else None
        await update.effective_message.reply_text(
            msg_account_already_has_ad_account(
                username=username,
                ad_account_id=ad_id,
                ad_account_name=ad_name,
            )
        )
    elif result_code == "DUPLICATE":
        await update.effective_message.reply_text(msg_duplicate_job(username))
    elif result_code == "PRO_NO_QUEUE":
        await update.effective_message.reply_text(msg_pro_no_queue())
    elif result_code == "USER_LIMIT":
        max_jobs = get_user_max_parallel_jobs(user_id)
        await update.effective_message.reply_text(msg_user_limit_reached(max_jobs))
    elif result_code == "INVALID_TOTP":
        await update.effective_message.reply_text(msg_invalid_totp())
    elif result_code == "STARTED" and job:
        await update.effective_message.reply_text(
            msg_job_started(job.username, job.job_id),
            reply_markup=kb_job_running(job.job_id),
        )
    elif result_code == "QUEUED" and job:
        await update.effective_message.reply_text(
            msg_job_queued(job.username, job.job_id, job.position),
            reply_markup=kb_job_queued(job.job_id),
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
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    app.add_handler(CallbackQueryHandler(handle_callback_query))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
