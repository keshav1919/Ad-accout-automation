"""Telegram Bot Application Entry Point."""
import asyncio
import os
import signal
import sys
from pathlib import Path

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv
load_dotenv()

from telegram.ext import ApplicationBuilder

from bot.config import config
from bot.handlers import register_handlers
from bot.job_manager import job_manager
from database.db import init_db
from utils.logger import log_event, setup_logger


def main():
    """Start Telegram Bot with polling and graceful shutdown."""
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    setup_logger()
    init_db()

    token = config.TELEGRAM_BOT_TOKEN
    if not token or token == "YOUR_TELEGRAM_BOT_TOKEN":
        print("==================================================================")
        print("❌ ERROR: TELEGRAM_BOT_TOKEN is not configured in your .env file!")
        print("Please edit .env and set your Telegram bot token obtained from @BotFather:")
        print("TELEGRAM_BOT_TOKEN=123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ_1234567")
        print("==================================================================")
        sys.exit(1)

    print("==================================================================")
    print("🤖 Meta Ad Account Automation Telegram Bot")
    print("==================================================================")
    print("• Owner Telegram ID:        ", config.OWNER_TELEGRAM_ID)
    print("• Global Worker Limit:      ", config.GLOBAL_MAX_PARALLEL_JOBS)
    print("• Ultimate Worker Limit:    ", config.ULTIMATE_MAX_PARALLEL_JOBS)
    print("• Pro User Worker Limit:    ", config.PRO_MAX_PARALLEL_JOBS)
    print("• Normal User Worker Limit: ", config.NORMAL_MAX_PARALLEL_JOBS)
    print("• Headless Mode:            ", config.HEADLESS)
    print("• Dry Run:                  ", config.DRY_RUN)
    print("• Ad Account Name Format:   <Instagram username> By @Legend_tg")
    print("==================================================================")
    print("Bot is starting up and polling for messages... Press Ctrl+C to stop.\n")

    async def on_post_init(application):
        job_manager.initialize()

    async def on_post_shutdown(application):
        await job_manager.shutdown()

    # Use longer timeouts for slow networks. A proxy can be configured for
    # environments where api.telegram.org is not reachable directly.
    builder = (
        ApplicationBuilder()
        .token(token)
        .connect_timeout(config.TELEGRAM_CONNECT_TIMEOUT_SECONDS)
        .read_timeout(config.TELEGRAM_READ_TIMEOUT_SECONDS)
        .get_updates_connect_timeout(config.TELEGRAM_CONNECT_TIMEOUT_SECONDS)
        .get_updates_read_timeout(config.TELEGRAM_READ_TIMEOUT_SECONDS)
        .post_init(on_post_init)
        .post_shutdown(on_post_shutdown)
    )
    if config.TELEGRAM_PROXY_URL:
        builder = builder.proxy(config.TELEGRAM_PROXY_URL).get_updates_proxy(
            config.TELEGRAM_PROXY_URL
        )
        print("Telegram proxy: enabled")

    # Build Telegram Bot application with async lifecycle hooks.
    app = builder.build()
    register_handlers(app)

    try:
        app.run_polling(
            drop_pending_updates=True,
            allowed_updates=["message", "edited_message", "callback_query"],
            # -1 retries forever, so a temporary outage no longer kills the bot.
            bootstrap_retries=config.TELEGRAM_BOOTSTRAP_RETRIES,
        )
    except (KeyboardInterrupt, SystemExit):
        print("\nShutting down Telegram Bot...")
    finally:
        print("Bot stopped cleanly.")


if __name__ == "__main__":
    main()
