"""Unit and Integration Tests for 3 Free Ad Account Trial System and Meta Login Auto-Close."""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from bot.config import config
from bot.job_manager import Job, JobManager
from bot.messages import (
    msg_welcome,
    msg_help,
    msg_user_plan_info,
    msg_free_trial_exhausted,
    msg_job_success,
    kb_contact_admin,
)
from bot.permissions import (
    is_owner,
    is_pro_user,
    is_ultimate_user,
    get_user_plan_type,
    can_user_run_automation,
    has_free_trials_left,
    get_free_trials_used,
    get_free_trials_remaining,
)
from database.db import init_db
from database.user_service import (
    register_or_update_user,
    get_user_free_success_count,
    increment_user_free_success,
    reset_user_free_success,
    grant_pro_access,
    revoke_pro_access,
)
from bot.handlers import (
    start_command,
    plan_command,
    resetfree_command,
    handle_text_message,
)
from automation.states import AutomationState
from automation.instagram import InstagramCredentials


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


# ==============================================================================
# 1. Database & User Service Free Trial Tests
# ==============================================================================
def test_free_trial_database_operations():
    test_user_id = 987654321
    register_or_update_user(user_id=test_user_id, username="trial_user")

    # Initial state
    assert get_user_free_success_count(test_user_id) == 0

    # Increment 1
    count1 = increment_user_free_success(test_user_id)
    assert count1 == 1
    assert get_user_free_success_count(test_user_id) == 1

    # Increment 2 and 3
    count2 = increment_user_free_success(test_user_id)
    assert count2 == 2
    count3 = increment_user_free_success(test_user_id)
    assert count3 == 3
    assert get_user_free_success_count(test_user_id) == 3

    # Reset
    assert reset_user_free_success(test_user_id) is True
    assert get_user_free_success_count(test_user_id) == 0


# ==============================================================================
# 2. Permissions and Eligibility Tests
# ==============================================================================
def test_free_trial_permissions_flow(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "FREE_TRIAL_LIMIT", 3)

    user_id = 888111222
    register_or_update_user(user_id=user_id, username="trial_perm_user")
    reset_user_free_success(user_id)

    # 0/3 used -> Can run
    assert get_free_trials_used(user_id) == 0
    assert get_free_trials_remaining(user_id) == 3
    assert has_free_trials_left(user_id) is True
    can_run, code = can_user_run_automation(user_id)
    assert can_run is True
    assert code == "FREE_TRIAL"

    # 1/3 used -> Can run
    increment_user_free_success(user_id)
    assert get_free_trials_used(user_id) == 1
    assert get_free_trials_remaining(user_id) == 2
    assert has_free_trials_left(user_id) is True

    # 2/3 used -> Can run
    increment_user_free_success(user_id)
    assert get_free_trials_used(user_id) == 2
    assert get_free_trials_remaining(user_id) == 1
    assert has_free_trials_left(user_id) is True

    # 3/3 used -> Limit reached!
    increment_user_free_success(user_id)
    assert get_free_trials_used(user_id) == 3
    assert get_free_trials_remaining(user_id) == 0
    assert has_free_trials_left(user_id) is False
    can_run, code = can_user_run_automation(user_id)
    assert can_run is False
    assert code == "FREE_TRIAL_EXHAUSTED"

    # Upgrading user to Pro overrides free trial limits
    grant_pro_access(user_id, granted_by=5232576810)
    assert is_pro_user(user_id) is True
    can_run, code = can_user_run_automation(user_id)
    assert can_run is True
    assert code == "ACTIVE_PLAN"

    # Revoking Pro returns to free trial status (which is exhausted at 3)
    revoke_pro_access(user_id)
    assert is_pro_user(user_id) is False
    can_run, code = can_user_run_automation(user_id)
    assert can_run is False
    assert code == "FREE_TRIAL_EXHAUSTED"


# ==============================================================================
# 3. Message Formatting Tests
# ==============================================================================
def test_free_trial_messages():
    # Welcome message with trials remaining
    welcome = msg_welcome(free_remaining=2)
    assert "2 free creation(s) remaining" in welcome

    # Help message mentions free trial
    help_text = msg_help()
    assert "3 successful Ad Account creations free" in help_text

    # Plan info for Free user with remaining trials
    plan_info_active = msg_user_plan_info(
        plan_info=None,
        is_owner_user=False,
        free_used=1,
        free_limit=3,
    )
    assert "YOUR PLAN: FREE TRIAL" in plan_info_active
    assert "1/3 Used" in plan_info_active
    assert "2 free trials left" in plan_info_active

    # Plan info for Free user with 0 remaining
    plan_info_exhausted = msg_user_plan_info(
        plan_info=None,
        is_owner_user=False,
        free_used=3,
        free_limit=3,
    )
    assert "3/3 Used" in plan_info_exhausted
    assert "Expired" in plan_info_exhausted

    # Free trial exhausted message
    exhausted_msg = msg_free_trial_exhausted(used=3, max_trials=3)
    assert "FREE TRIAL EXHAUSTED" in exhausted_msg
    assert "used all 3 free trial" in exhausted_msg

    # Success message with free trial footer
    success_msg = msg_job_success(
        username="trialuser",
        ad_account_id="123456789",
        ad_account_name="Legend Ad Account",
        free_trial_info="🎁 Free Trial: 1/3 used (2 remaining).",
    )
    assert "AD ACCOUNT CREATED SUCCESSFULLY" in success_msg
    assert "Free Trial: 1/3 used (2 remaining)." in success_msg


# ==============================================================================
# 4. Job Manager Free Trial Enforcement Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_job_manager_rejects_exhausted_free_user(monkeypatch):
    monkeypatch.setattr(config, "FREE_TRIAL_LIMIT", 3)
    user_id = 444555666
    register_or_update_user(user_id=user_id, username="exhausted_user")
    reset_user_free_success(user_id)

    jm = JobManager()

    # User has 0 used -> Submitting job succeeds
    job1, code1 = await jm.submit_job(user_id=user_id, chat_id=user_id, username="acc_1", password="pwd")
    assert code1 == "STARTED"
    assert job1 is not None

    # Simulate 3 successful completions
    increment_user_free_success(user_id)
    increment_user_free_success(user_id)
    increment_user_free_success(user_id)

    # Cancel previous job to free concurrency slot
    await jm.cancel_job(user_id)

    # Submitting 4th job -> Blocked with FREE_TRIAL_EXHAUSTED
    job2, code2 = await jm.submit_job(user_id=user_id, chat_id=user_id, username="acc_2", password="pwd")
    assert job2 is None
    assert code2 == "FREE_TRIAL_EXHAUSTED"


# ==============================================================================
# 5. Handler Commands & Success Increment Flow Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_free_user_success_increments_and_notifies(monkeypatch):
    monkeypatch.setattr(config, "FREE_TRIAL_LIMIT", 3)
    monkeypatch.setattr(config, "ADMIN_CONTACT_URL", "https://t.me/admin")

    user_id = 777111222
    register_or_update_user(user_id=user_id, username="success_flow_user")
    reset_user_free_success(user_id)

    async def allow_sub(update, context):
        return True

    monkeypatch.setattr("bot.handlers._check_sub", allow_sub)

    # Simulate job execution callback
    captured_replies = []

    async def fake_submit_job(**kwargs):
        job = Job(
            job_id="TRIAL1",
            user_id=user_id,
            chat_id=user_id,
            username="ig_trial_1",
            credentials=None,
            status="SUCCESS",
            created_account={"ad_account_id": "111222333", "ad_account_name": "Test Trial Account"},
        )
        await kwargs["callback"](job)
        return job, "STARTED"

    monkeypatch.setattr("bot.handlers.job_manager.submit_job", fake_submit_job)

    mock_msg = MagicMock(text="ig_trial_1\nmypass\nJBSWY3DPEHPK3PXP")
    mock_msg.reply_text = AsyncMock()
    mock_update = MagicMock(
        effective_message=mock_msg,
        effective_user=MagicMock(id=user_id),
        effective_chat=MagicMock(id=user_id),
    )
    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock(side_effect=lambda chat_id, text, **kw: captured_replies.append(text))
    mock_context = MagicMock(bot=mock_bot)

    await handle_text_message(mock_update, mock_context)

    # Free success count must now be 1
    assert get_user_free_success_count(user_id) == 1
    assert any("Free Trial: 1/3 used (2 remaining)." in r for r in captured_replies)


@pytest.mark.asyncio
async def test_owner_can_reset_free_trials(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    user_id = 999888777
    register_or_update_user(user_id=user_id, username="reset_user")
    increment_user_free_success(user_id)
    increment_user_free_success(user_id)
    increment_user_free_success(user_id)
    assert get_user_free_success_count(user_id) == 3

    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_update = MagicMock(
        effective_message=mock_msg,
        effective_user=MagicMock(id=5232576810),  # Owner
    )
    mock_context = MagicMock(args=[str(user_id)])

    await resetfree_command(mock_update, mock_context)

    assert get_user_free_success_count(user_id) == 0
    mock_msg.reply_text.assert_awaited_once()
    assert "Free trial count reset to 0" in mock_msg.reply_text.await_args[0][0]


# ==============================================================================
# 6. Meta Login Stuck / Timeout Auto-Close Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_stuck_at_meta_login_closes_browser(monkeypatch, tmp_path):
    events = []

    class FakeSession:
        def __init__(self, *args, **kwargs):
            pass

        async def close(self):
            events.append("browser_closed")

    class FakeEngine:
        def __init__(self, *args, **kwargs):
            self.state = AutomationState.FAILED
            self.created_account_data = None
            self.last_error = "Stuck at Meta login: timed out after 60s."
            self.step_detail = "Stuck at Meta login"
            self.is_running = False
            self.ad_account_creation_attempted = False
            self.instagram_logged_in = True
            self.dry_run = False

        def add_state_listener(self, listener):
            pass

        def remove_state_listener(self, listener):
            pass

        async def start(self, dry_run=False, credentials=None):
            pass

        async def wait(self):
            pass

    import bot.job_manager as jm_module
    monkeypatch.setattr(jm_module, "AutomationEngine", FakeEngine)
    monkeypatch.setattr(jm_module, "BrowserSession", FakeSession)
    monkeypatch.setattr(jm_module.config, "PROFILES_DIR", tmp_path)

    async def fake_cb(job):
        events.append("callback_executed")

    job = Job(
        job_id="STUCK1",
        user_id=12345,
        chat_id=12345,
        username="stuck_user",
        credentials=InstagramCredentials("stuck_user", "pwd", None),
        callback=fake_cb,
    )

    manager = JobManager()
    await manager._execute_job(job)

    assert job.status == "FAILED"
    assert job.error_category == "Automation timed out"
    assert "browser_closed" in events
    assert "callback_executed" in events
    assert job.job_id not in manager._inspection_sessions
