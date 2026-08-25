from typing import Optional
from bot.config import config
from database.user_service import get_user_plan, has_pro_access, has_ultimate_access


def is_owner(user_id: Optional[int]) -> bool:
    """Check if Telegram user is the configured Owner / Admin."""
    if user_id is None:
        return False
    return int(user_id) == config.OWNER_TELEGRAM_ID


def get_user_plan_type(user_id: Optional[int]) -> str:
    """Return user plan tier ('ULTIMATE', 'PRO', or 'FREE')."""
    if user_id is None:
        return "FREE"
    if is_owner(user_id):
        return "ULTIMATE"
    plan = get_user_plan(int(user_id))
    if not plan:
        return "FREE"
    return str(plan.get("plan_type", "PRO")).upper()


def is_ultimate_user(user_id: Optional[int]) -> bool:
    """Check if Telegram user has Ultimate tier permissions."""
    if user_id is None:
        return False
    return is_owner(user_id) or has_ultimate_access(int(user_id))


def is_pro_user(user_id: Optional[int]) -> bool:
    """Check if Telegram user has Pro or higher tier permissions."""
    if user_id is None:
        return False
    return is_owner(user_id) or has_pro_access(int(user_id))


def can_user_queue(user_id: Optional[int]) -> bool:
    """
    Check if a user is allowed to queue automation jobs.
    Ultimate tier users & owner have unlimited queuing.
    Pro tier users can only do 1 task at a time without queuing.
    """
    if user_id is None:
        return False
    return is_ultimate_user(user_id)


def get_user_max_parallel_jobs(user_id: Optional[int]) -> int:
    """Return maximum concurrent automation jobs allowed for a user."""
    if is_ultimate_user(user_id):
        return config.ULTIMATE_MAX_PARALLEL_JOBS
    if is_pro_user(user_id):
        return config.PRO_MAX_PARALLEL_JOBS
    return config.NORMAL_MAX_PARALLEL_JOBS


async def is_channel_member(bot, user_id: Optional[int]) -> bool:
    """Check if the user is currently a member/admin/creator in the required channel."""
    if user_id is None:
        return False
    if is_owner(user_id):
        return True

    channel_id = config.REQUIRED_CHANNEL_ID
    if not channel_id:
        return True

    try:
        from telegram.error import BadRequest
        member = await bot.get_chat_member(chat_id=channel_id, user_id=int(user_id))
        # Allowed statuses: 'creator', 'administrator', 'member', 'restricted'
        # Denied statuses: 'left', 'kicked'
        return member.status in ("creator", "administrator", "member", "restricted")
    except Exception as exc:
        return False


