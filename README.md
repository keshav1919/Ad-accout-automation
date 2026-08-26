# Meta Business Suite Ad Account Automation System

A local Windows automation application built with **Playwright**, **FastAPI**, **SQLite/SQLAlchemy**, and a real-time dashboard. It signs in to Instagram for one run, automates Meta Business Suite onboarding, and logs the automation browser out afterward.

---

## Key Features

- **Separate Automation Browser Profile**: Uses `data/chrome-profile/`, not your normal Chrome profile. Each run clears this profile's Meta/Instagram session before login and after completion.
- **One-Run Secrets**: The password and optional authenticator key are held only for the active run; they are not written to SQLite, `.env`, or logs. The username is saved with successful account history.
- **Local 2FA Generation**: RFC 6238 authenticator codes are calculated on your computer. No public 2FA website receives the secret.
- **One-to-Five Account Batch Queue**: Run a single Instagram account or enter up to five. Two isolated browser profiles run concurrently, and the next pair starts after the current pair finishes.
- **Smart Security Challenge Recovery**: Detects CAPTCHA, 2FA, password confirmation, or checkpoints without crashing. Pauses the state machine, alerts you on the dashboard, and automatically resumes once verified.
- **12-Step Resilient State Machine**:
  1. `CHECK_INSTAGRAM` (Multi-indicator login verification)
  2. `OPEN_META` (Intelligent navigation to Meta Business Suite)
  3. `META_AUTH` (One-click Continue with Instagram)
  4. `ACCOUNT_SELECTION` (Target account matching)
  5. `BUSINESS_SETUP` (Portfolio onboarding & metadata extraction)
  6. `OPEN_SETTINGS` (Navigation to Business Settings)
  7. `OPEN_AD_ACCOUNTS` (Ad Accounts section navigation)
  8. `START_CREATE` (Triggering creation modal)
  9. `FILL_ACCOUNT` (Name `<Instagram username> By Legend`, random Currency and random Timezone)
  10. `VERIFY_FORM` (Strict pre-submit validation)
  11. `SUBMIT` (Submission with `DRY_RUN` support)
  12. `VERIFY_SUCCESS` (Strong verification & Ad Account ID capture)
- **Duplicate Creation Protection**: Automatically prevents name collisions against database history and live accounts. On timeout, inspects accounts before retrying to avoid duplicate creations.
- **Live Real-time Dashboard**: WebSocket-streamed UI on `http://127.0.0.1:8787` with status badges, stepper progression, and terminal logs.
- **Persistent History**: View, copy Ad Account IDs, and manage created accounts stored in local SQLite database (`data/automation.db`).

---

## Project Structure

```
ad-account-automation/
├── main.py                     # Server entrypoint
├── start.bat                   # 1-click Windows startup script
├── requirements.txt            # Python dependencies
├── .env.example                # Sample environment variables
├── .env                        # Local environment configuration
├── README.md                   # Documentation
│
├── app/
│   ├── server.py               # FastAPI app & WebSocket manager
│   ├── routes.py               # REST API & HTML template routes
│   ├── templates/
│   │   ├── base.html           # Base semantic HTML layout
│   │   ├── index.html          # Interactive control dashboard
│   │   └── history.html        # Ad Account history table
│   └── static/
│       ├── css/style.css       # Custom design system
│       └── js/app.js           # Real-time WebSocket client
│
├── browser/
│   ├── chrome.py               # Persistent Chrome context launcher
│   ├── session.py              # Browser lifecycle singleton
│   └── helpers.py              # Multi-fallback DOM helpers
│
├── automation/
│   ├── engine.py               # State Machine orchestrator
│   ├── states.py               # State definitions & descriptions
│   ├── selectors.py            # Centralized selector repository
│   ├── instagram.py            # Instagram login verification
│   ├── meta_login.py           # Meta auth & account selection
│   ├── business.py             # Business Portfolio onboarding
│   ├── navigation.py           # Intelligent navigation helpers
│   ├── ad_accounts.py          # Ad Accounts actions & scraping
│   ├── form_helpers.py         # Form filling & pre-submit validation
│   ├── verification.py         # Success verification & ID extraction
│   └── recovery.py             # Smart retry & dialog cleaners
│
├── database/
│   ├── db.py                   # SQLite connection & session maker
│   └── models.py               # SQLAlchemy models (History, State, Names)
│
├── utils/
│   ├── names.py                # Collision-free name generator
│   ├── logger.py               # Redacting structured logger
│   └── screenshots.py          # Safe error screenshot capturer
│
├── tests/                      # Automated unit test suite
│   ├── test_names.py
│   ├── test_states.py
│   ├── test_db.py
│   ├── test_selectors.py
│   └── test_duplicate_protection.py
│
├── data/
│   └── chrome-profile/         # Persistent Chrome user profile
│
└── logs/
    ├── automation.log          # Application log file
    └── screenshots/            # Error screenshots
```

---

## Quick Start (Windows)

### 1. One-Click Launch
Double-click `start.bat`.

The script will automatically:
1. Check for Python 3.12+
2. Create and activate `.venv`
3. Install required packages from `requirements.txt`
4. Install Playwright Chrome channel dependencies
5. Start the local server on `http://127.0.0.1:8787`
6. Open your default browser directly to the dashboard

### 2. Manual Launch (Command Prompt / PowerShell)
```powershell
# Create & activate virtual environment
python -m venv .venv
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
playwright install chrome

# Start server
python main.py
```

---

## How to Use

1. Enter details in the single account row shown by default. Use **Add more account details** for up to five accounts.
2. Click **Process this account** on one row, or **Process All Accounts** for every completed row. Batch runs use a maximum of two accounts at once.
3. Complete a CAPTCHA or identity checkpoint in the automation browser only if Instagram requests one.
4. The system will automatically:
   - Verify your Instagram login
   - Open Meta Business Suite
   - Continue with your Instagram account
   - Confirm Business Portfolio onboarding
   - Navigate to Ad Accounts
   - Fill the ad account name as `<Instagram username> By Legend` and choose a random available Currency and Timezone
   - Create and verify the ad account
   - Extract and display the new **Ad Account ID**
   - Save the record into your local history!
   - Log out and clear Meta/Instagram website data from the separate automation profile

### Multi-Tier Plan & Free Trial Management

Every user starts with a **Free Trial of 3 successful Ad Account creations**:
- **🆓 Free Trial**: New users can create up to **3 Ad Accounts successfully for free**. Once 3 successful creations are reached, the user must buy / upgrade to Pro or Ultimate.
- **⭐ Pro Plan**: 1 automation at a time (1-by-1). Queuing is disabled (must wait for active job to finish before sending the next account).
- **👑 Ultimate Plan**: 2 automations simultaneously in parallel + Unlimited Queuing (no limit on queue length) + Billing Details Screenshot Evidence + Exclusive Access to **FB Add**.

### 🔗 FB Add Feature (Ultimate & Admin Only)

The **FB Add** feature connects a Facebook Ad Account to Instagram via the Instagram post Boost interface:
1. **Selection**: Choose "🔗 FB Add" from the `/start` menu (exclusive to Ultimate users and Owner/Admin).
2. **Serial Queue**: Executes serially on a dedicated single-worker queue with an isolated browser profile (`data/fb-add-profile`).
3. **Facebook Session Persistence**: Uses `FB_ADD_FACEBOOK_USERNAME` and `FB_ADD_FACEBOOK_PASSWORD` on first run to establish Facebook session (`c_user` cookie), then reuses the session indefinitely without re-logging in.
4. **Instagram Isolation**: Strict domain-filtered cookie clear (`(^|\.)instagram\.com$`) and CDP storage cleanup after every job ensures Facebook data is never deleted.
5. **Boost Post Automation**: Navigates to `@username`, discovers latest post (`/p/`, `/reel/`, `/tv/`), clicks Boost Post, completes the "Use a Facebook ad account for Instagram ads" dialog, and clicks "Continue as" in the authorization window.

The configured bot owner can grant, revoke, or reset plans and trials:

```text
/addpro <user_id> [hours]       # Grant Pro plan (e.g. /addpro 123456789 12)
/addultimate <user_id> [hours]  # Grant Ultimate plan (e.g. /addultimate 74839023 24)
/removepro <user_id>            # Revoke Pro plan
/removeultimate <user_id>       # Revoke Ultimate plan
/resetfree <user_id>            # Reset a user's free trial count to 0
/plan or /myplan                # Check active plan / free trial status & remaining creations
```

- **⏱ Auto-Expiry**: When hours are specified (e.g. `12` or `24`), the plan automatically expires after the elapsed time.
- **🎉 Automatic Congratulations DM**: When a plan is granted, the user receives an instant congratulation notification detailing their plan benefits and instructions.
- **🛡️ Meta Login Auto-Close**: If an automation gets stuck or encounters an issue during Meta login (`OPEN_META`, `META_AUTH`, `ACCOUNT_SELECTION`), it automatically times out, closes the Chrome browser cleanly, and releases the worker slot.

Users who exhaust their 3 free trial creations receive a **Contact Admin** button using `ADMIN_CONTACT_URL`.

---

## Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `HOST` | `127.0.0.1` | Local server host address |
| `PORT` | `8787` | Local server port |
| `DEBUG` | `true` | Enables verbose step and selector logging |
| `CHROME_USER_DATA_DIR` | `data/chrome-profile` | Path to persistent Chrome user profile |
| `CHROME_CHANNEL` | `chrome` | Browser channel (`chrome` or `chromium`) |
| `HEADLESS` | `false` | Run browser visibly (keep false) |
| `DRY_RUN` | `false` | Navigates & fills form, skips final Create button |
| `FB_ADD_FACEBOOK_USERNAME` | | Facebook username for FB Add |
| `FB_ADD_FACEBOOK_PASSWORD` | | Facebook password for FB Add |
| `FB_ADD_FACEBOOK_2FA_KEY` | | Facebook 2FA Base32 key for FB Add |
| `FB_ADD_PROFILE_DIR` | `data/fb-add-profile` | Dedicated persistent profile for FB Add |
| `FB_ADD_POPUP_TIMEOUT_SECONDS` | `20` | Timeout waiting for FB Add boost dialog |
| `FB_ADD_PROCESS_TIMEOUT_SECONDS` | `120` | Timeout waiting for FB Add process to complete |

---

## Running Tests

Run the automated test suite with pytest:
```bash
pytest -v
```
