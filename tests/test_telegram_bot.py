"""Unit and Integration Tests for Telegram Bot Automation System."""
import asyncio
import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from bot.config import config
from bot.messages import (
    msg_welcome,
    msg_help,
    msg_invalid_format,
    msg_invalid_totp,
    msg_duplicate_job,
    msg_user_limit_reached,
    msg_job_started,
    msg_job_queued,
    msg_job_success,
    msg_job_failed,
    msg_verification_required,
    msg_status_report,
    msg_server_status,
    msg_mass_fix_prompt,
    msg_mass_fix_ultimate_required,
    msg_mass_fix_invalid_format,
    msg_mass_fix_summary,
    kb_start_sections,
    kb_main_reply_keyboard,
)
from bot.permissions import is_owner, is_pro_user, is_ultimate_user, get_user_max_parallel_jobs
from bot.job_manager import JobManager, Job, classify_error
from automation.states import AutomationState
from automation.instagram import InstagramCredentials, generate_totp_code, parse_multi_account_credentials
from utils.logger import sanitize_text


# ==============================================================================
# 1. Message Format and Command Tests
# ==============================================================================
def test_welcome_and_help_messages():
    welcome = msg_welcome()
    assert "username" in welcome
    assert "password" in welcome
    assert "2fa_key" in welcome
    assert "/status" in welcome
    assert "/cancel" in welcome

    help_text = msg_help()
    assert "username" in help_text
    assert "/status" in help_text


def test_invalid_format_message():
    inv = msg_invalid_format()
    assert "❌ Invalid format." in inv
    assert "username" in inv
    assert "password" in inv
    assert "2fa_key" in inv


def test_success_message_credential_toggle(monkeypatch):
    # When RETURN_CREDENTIALS_IN_SUCCESS is False
    monkeypatch.setattr(config, "RETURN_CREDENTIALS_IN_SUCCESS", False)
    msg_no_creds = msg_job_success("testuser", "12345678", "Legend Ad Account", "secretpass", "JBSWY3DPEHPK3PXP")
    assert "Username: testuser" in msg_no_creds
    assert "Ad Account ID: 12345678" in msg_no_creds
    assert "secretpass" not in msg_no_creds
    assert "JBSWY3DPEHPK3PXP" not in msg_no_creds

    # When RETURN_CREDENTIALS_IN_SUCCESS is True
    monkeypatch.setattr(config, "RETURN_CREDENTIALS_IN_SUCCESS", True)
    msg_with_creds = msg_job_success("testuser", "12345678", "Legend Ad Account", "secretpass", "JBSWY3DPEHPK3PXP")
    assert "Username: testuser" in msg_with_creds
    assert "Password: secretpass" in msg_with_creds
    assert "2FA Key: JBSWY3DPEHPK3PXP" in msg_with_creds
    assert "Ad Account ID: 12345678" in msg_with_creds


def test_failure_message_formatting():
    msg = msg_job_failed("testuser", "A82F31", "Login failed")
    assert "❌ AUTOMATION FAILED" in msg
    assert "Account: testuser" in msg
    assert "Job: #A82F31" in msg
    assert "Reason: Login failed" in msg


def test_verification_required_message():
    msg = msg_verification_required("testuser")
    assert "⚠️ ADDITIONAL VERIFICATION REQUIRED" in msg
    assert "Account: testuser" in msg
    assert "manual security verification" in msg


def test_status_report_formatting():
    running = [{"username": "user1", "step_detail": "Step 9/12: Entering ad account name"}]
    queued = [{"username": "user2", "position": 1}]
    report = msg_status_report(running, queued)
    assert "Running: 1" in report
    assert "Queued: 1" in report
    assert "🟢 user1 — Step 9/12: Entering ad account name" in report
    assert "🟡 user2 — Queued" in report


def test_classify_error():
    assert classify_error("Checkpoint required") == "Additional verification required"
    assert classify_error("Invalid password") == "Invalid credentials"
    assert classify_error("Wrong 2FA code") == "Invalid 2FA"
    assert classify_error("Login timed out") == "Automation timed out"
    assert classify_error("Browser disconnected") == "Browser crashed"


# ==============================================================================
# 2. Permissions and Roles Tests
# ==============================================================================
def test_permissions_owner_vs_normal(monkeypatch):
    monkeypatch.setattr("bot.permissions.has_pro_access", lambda user_id: False)
    monkeypatch.setattr("bot.permissions.has_ultimate_access", lambda user_id: False)
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "ULTIMATE_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "PRO_MAX_PARALLEL_JOBS", 1)
    monkeypatch.setattr(config, "NORMAL_MAX_PARALLEL_JOBS", 1)

    owner_id = 5232576810
    normal_id = 999999999

    assert is_owner(owner_id) is True
    assert is_pro_user(owner_id) is True
    assert is_ultimate_user(owner_id) is True
    assert get_user_max_parallel_jobs(owner_id) == 2

    assert is_owner(normal_id) is False
    assert is_pro_user(normal_id) is False
    assert is_ultimate_user(normal_id) is False
    assert get_user_max_parallel_jobs(normal_id) == 1


# ==============================================================================
# 3. Security and Log Scrubbing Tests
# ==============================================================================
def test_sanitize_text_redacts_secrets(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ_1234567")
    os.environ["TELEGRAM_BOT_TOKEN"] = "123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ_1234567"

    sample_log = "User logged in with password=MySecretPass and token=123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ_1234567 and 2fa=JBSWY3DPEHPK3PXP"
    clean = sanitize_text(sample_log)

    assert "MySecretPass" not in clean
    assert "123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ_1234567" not in clean
    assert "JBSWY3DPEHPK3PXP" not in clean
    assert "[REDACTED]" in clean or "[REDACTED_BOT_TOKEN]" in clean


def test_job_discard_credentials():
    creds = InstagramCredentials(username="myuser", password="mypassword", totp_secret="JBSWY3DPEHPK3PXP")
    job = Job(
        job_id="A1B2C3",
        user_id=123,
        chat_id=456,
        username="myuser",
        credentials=creds,
        password_backup="mypassword",
        totp_secret_backup="JBSWY3DPEHPK3PXP",
    )
    job.discard_credentials()
    assert job.credentials is None
    assert job.password_backup is None
    assert job.totp_secret_backup is None


# ==============================================================================
# 4. Job Manager & Concurrency Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_job_manager_duplicate_and_limits(monkeypatch):
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "PRO_MAX_PARALLEL_JOBS", 1)
    monkeypatch.setattr(config, "NORMAL_MAX_PARALLEL_JOBS", 1)
    monkeypatch.setattr(config, "GLOBAL_MAX_PARALLEL_JOBS", 2)

    jm = JobManager()

    # Normal user submit 1 job
    job1, code1 = await jm.submit_job(user_id=111, chat_id=111, username="user_one", password="pwd")
    assert code1 == "STARTED"
    assert job1 is not None

    # Normal user submit 2nd job -> hit user quota
    job2, code2 = await jm.submit_job(user_id=111, chat_id=111, username="user_two", password="pwd")
    # user_active_counts is updated when job runs, active_jobs has 1
    # If we simulate user_active_counts[111] = 1:
    jm.user_active_counts[111] = 1
    job3, code3 = await jm.submit_job(user_id=111, chat_id=111, username="user_three", password="pwd")
    assert code3 == "USER_LIMIT"

    # Duplicate job protection
    job_dup, code_dup = await jm.submit_job(user_id=5232576810, chat_id=5232576810, username="user_one", password="pwd")
    assert code_dup == "DUPLICATE"

    # Invalid TOTP
    job_bad_totp, code_bad_totp = await jm.submit_job(user_id=5232576810, chat_id=5232576810, username="user_four", password="pwd", totp_secret="INVALID!!!")
    assert code_bad_totp == "INVALID_TOTP"


@pytest.mark.asyncio
async def test_pro_user_parallel_execution_and_queue(monkeypatch):
    """Test Owner/Ultimate user submitting 3 jobs when global limit is 2 -> 2 run in parallel, 1 queues, completes cleanly."""
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)
    monkeypatch.setattr(config, "ULTIMATE_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "GLOBAL_MAX_PARALLEL_JOBS", 2)
    monkeypatch.setattr(config, "JOB_TIMEOUT_SECONDS", 10)

    active_concurrent = 0
    max_concurrent = 0
    events = []

    class FakeEngine:
        def __init__(self, *args, **kwargs):
            self.state = AutomationState.IDLE
            self.created_account_data = {"ad_account_id": "11223344", "ad_account_name": "Legend Ad Account"}
            self.last_error = None
            self.step_detail = "Step 1"
            self.is_running = False
            self.listeners = []

        def add_state_listener(self, l):
            self.listeners.append(l)

        def remove_state_listener(self, l):
            pass

        async def start(self, dry_run=False, credentials=None):
            self.is_running = True
            self.username = credentials.username

        async def wait(self):
            nonlocal active_concurrent, max_concurrent
            active_concurrent += 1
            max_concurrent = max(max_concurrent, active_concurrent)
            events.append(("start", self.username))
            await asyncio.sleep(0.05)
            active_concurrent -= 1
            events.append(("end", self.username))
            self.state = AutomationState.DONE
            self.is_running = False

        async def stop(self):
            self.is_running = False

    class FakeSession:
        def __init__(self, *args, **kwargs):
            pass
        async def close(self):
            pass

    import bot.job_manager as jm_module
    monkeypatch.setattr(jm_module, "AutomationEngine", FakeEngine)
    monkeypatch.setattr(jm_module, "BrowserSession", FakeSession)

    jm = JobManager()
    jm.initialize()

    completed_jobs = []
    async def on_complete(job):
        completed_jobs.append(job)

    # Ultimate/Owner submits 3 jobs
    owner_id = 5232576810
    j1, c1 = await jm.submit_job(owner_id, owner_id, "acc1", "p1", callback=on_complete)
    j2, c2 = await jm.submit_job(owner_id, owner_id, "acc2", "p2", callback=on_complete)
    j3, c3 = await jm.submit_job(owner_id, owner_id, "acc3", "p3", callback=on_complete)

    assert c1 == "STARTED"
    assert c2 == "STARTED"
    assert c3 == "QUEUED"

    # Wait for all 3 jobs to complete
    for _ in range(100):
        if len(completed_jobs) == 3:
            break
        await asyncio.sleep(0.05)

    await jm.shutdown()

    assert len(completed_jobs) == 3
    assert max_concurrent == 2  # Respects GLOBAL_MAX_PARALLEL_JOBS = 2
    assert all(job.status == "SUCCESS" for job in completed_jobs)
    assert events.index(("start", "acc3")) > events.index(("end", "acc1")) or events.index(("start", "acc3")) > events.index(("end", "acc2"))


@pytest.mark.asyncio
async def test_job_cancellation():
    jm = JobManager()
    jm.initialize()

    j1, _ = await jm.submit_job(user_id=123, chat_id=123, username="cancel_user", password="p")
    cancelled = await jm.cancel_job(user_id=123, job_id=j1.job_id)
    assert j1.job_id in cancelled
    assert j1.status == "CANCELLED"
    await jm.shutdown()


@pytest.mark.asyncio
async def test_checkpoint_frees_worker_immediately(monkeypatch):
    """Ensure manual action required raises PermissionError and releases worker immediately."""
    monkeypatch.setattr(config, "GLOBAL_MAX_PARALLEL_JOBS", 1)

    class CheckpointEngine:
        def __init__(self, *args, **kwargs):
            self.state = AutomationState.MANUAL_ACTION_REQUIRED
            self.created_account_data = None
            self.last_error = "Manual Meta verification required: CAPTCHA"
            self.step_detail = "CAPTCHA"

        def add_state_listener(self, l): pass
        def remove_state_listener(self, l): pass

        async def start(self, dry_run=False, credentials=None):
            raise PermissionError("Manual Meta verification required: CAPTCHA")

        async def wait(self): pass
        async def stop(self): pass

    class FakeSession:
        def __init__(self, *args, **kwargs): pass
        async def close(self): pass

    import bot.job_manager as jm_module
    monkeypatch.setattr(jm_module, "AutomationEngine", CheckpointEngine)
    monkeypatch.setattr(jm_module, "BrowserSession", FakeSession)

    jm = JobManager()
    jm.initialize()

    completed = []
    async def on_complete(job):
        completed.append(job)

    j, _ = await jm.submit_job(123, 123, "challenge_user", "pwd", callback=on_complete)

    for _ in range(50):
        if completed:
            break
        await asyncio.sleep(0.02)

    await jm.shutdown()

    assert len(completed) == 1
    assert completed[0].status == "VERIFICATION_REQUIRED"
    assert completed[0].error_category == "Additional verification required"


# ==============================================================================
# 5. Handler Unit Tests
# ==============================================================================
@pytest.mark.asyncio
async def test_start_and_help_handlers():
    from bot.handlers import start_command, help_command

    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_user = MagicMock(id=5232576810, username="owner", first_name="Owner", last_name="")
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user)
    mock_context = MagicMock()

    await start_command(mock_update, mock_context)
    assert mock_msg.reply_text.call_count >= 1
    assert "Welcome" in mock_msg.reply_text.call_args_list[0][0][0]

    mock_msg.reply_text.reset_mock()
    await help_command(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    assert "How to Use" in mock_msg.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_text_handler_invalid_lines(monkeypatch):
    from bot.handlers import handle_text_message
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_msg.text = "line1\nline2"  # Only 2 lines
    mock_user = MagicMock(id=5232576810, username="owner", first_name="Owner", last_name="")
    mock_chat = MagicMock(id=5232576810)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user, effective_chat=mock_chat)
    mock_context = MagicMock()

    await handle_text_message(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    assert "Invalid format" in mock_msg.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_server_command_security(monkeypatch):
    from bot.handlers import server_command
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    # 1. Non-owner
    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_user = MagicMock(id=999999)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user)
    mock_context = MagicMock()

    await server_command(mock_update, mock_context)
    mock_msg.reply_text.assert_not_called()

    # 2. Owner
    mock_user.id = 5232576810
    await server_command(mock_update, mock_context)
    mock_msg.reply_text.assert_called_once()
    reply_text = mock_msg.reply_text.call_args[0][0]
    assert "SERVER STATUS" in reply_text
    assert "Running jobs" in reply_text
    assert "Process RAM" in reply_text


# ==============================================================================
# 5. Mass Fix Multi-Account Tests
# ==============================================================================
def test_parse_multi_account_credentials_blocks():
    text = (
        "user1\npass1\nJBSWY3DPEHPK3PXP\n\n"
        "user2\npass2\nJBSWY3DPEHPK3PXP\n\n"
        "@user3\npass3\nJBSWY3DPEHPK3PXP"
    )
    creds, errors = parse_multi_account_credentials(text)
    assert len(creds) == 3
    assert len(errors) == 0
    assert creds[0].username == "user1"
    assert creds[1].username == "user2"
    assert creds[2].username == "user3"


def test_parse_multi_account_credentials_continuous_lines():
    text = (
        "user1\npass1\nJBSWY3DPEHPK3PXP\n"
        "user2\npass2\nJBSWY3DPEHPK3PXP"
    )
    creds, errors = parse_multi_account_credentials(text)
    assert len(creds) == 2
    assert creds[0].username == "user1"
    assert creds[1].username == "user2"


def test_parse_multi_account_credentials_delimited():
    text = (
        "user1:pass1:JBSWY3DPEHPK3PXP\n"
        "user2|pass2|JBSWY3DPEHPK3PXP\n"
        "user3\tpass3\tJBSWY3DPEHPK3PXP"
    )
    creds, errors = parse_multi_account_credentials(text)
    assert len(creds) == 3
    assert creds[0].username == "user1"
    assert creds[1].username == "user2"
    assert creds[2].username == "user3"


def test_parse_multi_account_credentials_duplicates_and_invalid_totp():
    text = (
        "user1\npass1\nJBSWY3DPEHPK3PXP\n\n"
        "user1\npass1\nJBSWY3DPEHPK3PXP\n\n"
        "user2\npass2\nINVALID_KEY_123"
    )
    creds, errors = parse_multi_account_credentials(text)
    assert len(creds) == 1
    assert creds[0].username == "user1"
    assert any("Duplicate" in e for e in errors)
    assert any("Invalid 2FA" in e for e in errors)


def test_mass_fix_messages_and_keyboards():
    # 1. Prompt message
    prompt = msg_mass_fix_prompt()
    assert "MASS FIX" in prompt
    assert "Ultimate Plan Feature" in prompt
    assert "Parallel Processing" in prompt

    # 2. Access required message
    req = msg_mass_fix_ultimate_required()
    assert "ULTIMATE PLAN REQUIRED" in req
    assert "Mass Fix" in req

    # 3. Invalid format message
    inv = msg_mass_fix_invalid_format(["Invalid format on line 4"])
    assert "INVALID MULTI-ACCOUNT FORMAT" in inv
    assert "Invalid format on line 4" in inv

    # 4. Summary message
    account_items = [
        {"username": "user1", "status": "STARTED", "job_id": "A1B2C3"},
        {"username": "user2", "status": "STARTED", "job_id": "D4E5F6"},
        {"username": "user3", "status": "QUEUED", "job_id": "7890AB", "position": 1},
        {"username": "user4", "status": "ALREADY_CREATED"},
    ]
    summary = msg_mass_fix_summary(
        total=4, started=2, queued=1, skipped=1, account_items=account_items
    )
    assert "MASS FIX BATCH SUBMITTED" in summary
    assert "Total Accounts: 4" in summary
    assert "Started (Running): 2" in summary
    assert "Queued (Pending): 1" in summary
    assert "Skipped / Errors: 1" in summary
    assert "1. @user1 — 🟢 Running (#A1B2C3)" in summary
    assert "3. @user3 — ⏳ Queued (Pos #1) (#7890AB)" in summary
    assert "4. @user4 — ⚠️ Skipped (Already Created)" in summary

    # 5. Keyboards
    start_kb = kb_start_sections()
    callback_datas = [btn.callback_data for row in start_kb.inline_keyboard for btn in row]
    assert "select_mass_fix" in callback_datas

    reply_kb = kb_main_reply_keyboard()
    button_texts = [btn.text for row in reply_kb.keyboard for btn in row]
    assert "⚡ Mass Fix" in button_texts


@pytest.mark.asyncio
async def test_mass_fix_callback_handler(monkeypatch):
    from bot.handlers import handle_callback_query
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    # 1. Non-Ultimate user clicking select_mass_fix
    mock_query = MagicMock()
    mock_query.data = "select_mass_fix"
    mock_query.answer = AsyncMock()
    mock_query.edit_message_text = AsyncMock()
    mock_user = MagicMock(id=123456)
    mock_update = MagicMock(callback_query=mock_query, effective_user=mock_user, effective_chat=MagicMock(id=123456))
    mock_context = MagicMock()

    with patch("bot.handlers.is_ultimate_user", return_value=False):
        await handle_callback_query(mock_update, mock_context)
        mock_query.answer.assert_called_with(text="Ultimate Plan Required 🔒", show_alert=True)
        assert mock_query.edit_message_text.called

    # 2. Ultimate user clicking select_mass_fix
    mock_query.reset_mock()
    mock_context.user_data = {}
    with patch("bot.handlers.is_ultimate_user", return_value=True):
        await handle_callback_query(mock_update, mock_context)
        mock_query.answer.assert_called_with(text="Selected: Mass Fix ⚡")
        assert mock_context.user_data.get("automation_section") == "mass_fix"
        assert mock_query.edit_message_text.called


@pytest.mark.asyncio
async def test_mass_fix_reply_button_handler(monkeypatch):
    from bot.handlers import handle_text_message
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_msg.text = "⚡ Mass Fix"
    mock_user = MagicMock(id=5232576810, username="owner")
    mock_chat = MagicMock(id=5232576810)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user, effective_chat=mock_chat)
    mock_context = MagicMock(user_data={})

    with patch("bot.handlers.is_ultimate_user", return_value=True), patch("bot.handlers._check_sub", return_value=True):
        await handle_text_message(mock_update, mock_context)
        assert mock_context.user_data.get("automation_section") == "mass_fix"
        mock_msg.reply_text.assert_called_once()
        assert "MASS FIX" in mock_msg.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_mass_fix_batch_submission_handler(monkeypatch):
    from bot.handlers import handle_text_message
    monkeypatch.setattr(config, "OWNER_TELEGRAM_ID", 5232576810)

    batch_input = (
        "user1\npass1\nJBSWY3DPEHPK3PXP\n\n"
        "user2\npass2\nJBSWY3DPEHPK3PXP\n\n"
        "user3\npass3\nJBSWY3DPEHPK3PXP\n\n"
        "user4\npass4\nJBSWY3DPEHPK3PXP"
    )

    mock_msg = MagicMock()
    mock_msg.reply_text = AsyncMock()
    mock_msg.text = batch_input
    mock_user = MagicMock(id=5232576810, username="owner")
    mock_chat = MagicMock(id=5232576810)
    mock_update = MagicMock(effective_message=mock_msg, effective_user=mock_user, effective_chat=mock_chat)
    mock_context = MagicMock(user_data={"automation_section": "mass_fix"})

    submitted_jobs = []
    async def mock_submit(user_id, chat_id, username, password, totp_secret, callback):
        job = MagicMock(job_id=f"ID_{username}", username=username, position=len(submitted_jobs) + 1)
        res_code = "STARTED" if len(submitted_jobs) < 2 else "QUEUED"
        submitted_jobs.append(job)
        return job, res_code

    with patch("bot.handlers.is_ultimate_user", return_value=True), \
         patch("bot.handlers._check_sub", return_value=True), \
         patch("bot.handlers.job_manager.submit_job", side_effect=mock_submit):
        await handle_text_message(mock_update, mock_context)
        assert len(submitted_jobs) == 4
        mock_msg.reply_text.assert_called_once()
        summary_text = mock_msg.reply_text.call_args[0][0]
        assert "MASS FIX BATCH SUBMITTED" in summary_text
        assert "Total Accounts: 4" in summary_text
        assert "Started (Running): 2" in summary_text
        assert "Queued (Pending): 2" in summary_text

