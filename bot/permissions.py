from typing import Optional, Tuple
from bot.config import config
from database.user_service import (
    get_user_plan,
    has_pro_access,
    has_ultimate_access,
    get_user_free_success_count,
)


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


def get_free_trials_used(user_id: Optional[int]) -> int:
    """Get the number of successful free trial ad accounts created by user."""
    if user_id is None:
        return 0
    return get_user_free_success_count(int(user_id))


def get_free_trials_remaining(user_id: Optional[int]) -> int:
    """Get the number of free trial creations remaining for user."""
    used = get_free_trials_used(user_id)
    return max(0, config.FREE_TRIAL_LIMIT - used)


def has_free_trials_left(user_id: Optional[int]) -> bool:
    """Check if a free user has remaining free trial ad account creations."""
    if user_id is None:
        return False
    return get_free_trials_used(user_id) < config.FREE_TRIAL_LIMIT


def can_user_run_automation(user_id: Optional[int]) -> Tuple[bool, str]:
    """
    Check if a user is eligible to submit/run an automation job.
    Returns (can_run, reason_code):
      - (True, "ACTIVE_PLAN") for Owner / Pro / Ultimate users
      - (True, "FREE_TRIAL") for Free users with trials remaining
      - (False, "FREE_TRIAL_EXHAUSTED") for Free users who hit 3 successful creations
    """
    if user_id is None:
        return False, "UNAUTHORIZED"
    if is_pro_user(user_id):
        return True, "ACTIVE_PLAN"
    if has_free_trials_left(user_id):
        return True, "FREE_TRIAL"
    return False, "FREE_TRIAL_EXHAUSTED"


def can_user_queue(user_id: Optional[int]) -> bool:
    """
    Check if a user is allowed to queue automation jobs.
    Ultimate tier users & owner have unlimited queuing.
    Free and Pro tier users can only do 1 task at a time without queuing.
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


