"""Centralized Selector Repository for Meta Business Suite & Instagram.
Contains resilient fallback strategies grouped by UI phase.
"""

# ==============================================================================
# 1. Instagram Session Verification Selectors
# ==============================================================================
INSTAGRAM_LOGGED_IN_INDICATORS = [
    {"role": "link", "name": "Profile"},
    {"role": "link", "name": "Direct"},
    {"role": "link", "name": "Messages"},
    {"role": "link", "name": "Home"},
    {"role": "link", "name": "Search"},
    {"role": "link", "name": "Explore"},
    {"role": "link", "name": "Reels"},
    {"role": "button", "name": "Settings"},
    "svg[aria-label='Direct']",
    "svg[aria-label='New post']",
    "svg[aria-label='Home']",
    "a[href*='/direct/inbox/']",
    "a[href*='/accounts/edit/']",
    "img[alt*='profile picture']",
    "span:has-text('Log out')",
]

INSTAGRAM_LOGIN_PROMPT_INDICATORS = [
    {"role": "button", "name": "Log In"},
    {"role": "button", "name": "Log in"},
    "input[name='username']",
    "input[name='email']",
    "input[name='password']",
    "input[name='pass']",
    "button[type='submit']:has-text('Log in')",
    "span:has-text('Don\'t have an account?')",
]

# Instagram currently serves two login-form variants. The classic form uses
# username/password; the newer Meta-styled form uses email/pass.
INSTAGRAM_USERNAME_INPUT = (
    "input[name='email'], input[name='username'], input[autocomplete~='username']"
)
INSTAGRAM_PASSWORD_INPUT = (
    "input[name='pass'], input[name='password'], input[autocomplete='current-password']"
)
INSTAGRAM_2FA_INPUT = (
    "input[name='verificationCode'], input[name='security_code'], input[name='code'], "
    "input[autocomplete='one-time-code'], "
    "input[type='text'][autocomplete='off'][tabindex='0']:not([name='email']):not([name='username'])"
)

# ==============================================================================
# 2. Meta Business Suite Landing & Authentication Selectors
# ==============================================================================
META_URLS = [
    "https://business.facebook.com/",
    "https://business.facebook.com/latest/home",
    "https://business.facebook.com/settings",
]

META_CONTINUE_BUTTONS = [
    {"role": "button", "name": "Continue with Instagram"},
    {"role": "button", "name": "Continue using Instagram"},
    {"role": "button", "name": "Log In with Instagram"},
    {"role": "button", "name": "Log in with Instagram"},
    {"role": "button", "name": "Continue as"},
    {"role": "button", "name": "Get Started"},
    {"role": "button", "name": "Get started"},
    {"role": "button", "name": "Continue"},
    {"role": "button", "name": "Next"},
    "button:has-text('Continue with Instagram')",
    "a:has-text('Continue with Instagram')",
    "button:has-text('Continue as')",
    "a:has-text('Continue as')",
    "div[role='button']:has-text('Continue with Instagram')",
]

# ==============================================================================
# 3. Account Selection & Business Onboarding Selectors
# ==============================================================================
ACCOUNT_SELECTION_ITEMS = [
    {"role": "radio"},
    {"role": "checkbox"},
    "div[role='radio']",
    "div[role='button']:has-text('@')",
    "div[role='listitem']",
    "div:has-text('Instagram account')",
]

BUSINESS_SETUP_BUTTONS = [
    {"role": "button", "name": "Create business portfolio"},
    {"role": "button", "name": "Create a business account"},
    {"role": "button", "name": "Create Portfolio"},
    {"role": "button", "name": "Set up business"},
    {"role": "button", "name": "Get Started"},
    {"role": "button", "name": "Continue"},
    {"role": "button", "name": "Next"},
    {"role": "button", "name": "Confirm"},
    "button:has-text('Create business portfolio')",
    "button:has-text('Create portfolio')",
    "button:has-text('Set up business')",
]

BUSINESS_PORTFOLIO_SELECTORS = [
    "div[role='heading']:has-text('Business portfolio')",
    "span:has-text('Business Portfolio')",
    "div:has-text('Business account')",
    "button[aria-label*='Business portfolio']",
    "button[aria-label*='Business account']",
]

# ==============================================================================
# 4. Navigation to Settings & Ad Accounts
# ==============================================================================
SETTINGS_NAV_BUTTONS = [
    {"role": "link", "name": "Settings"},
    {"role": "link", "name": "Business settings"},
    {"role": "link", "name": "All tools"},
    {"role": "button", "name": "Settings"},
    {"role": "button", "name": "Business settings"},
    {"role": "button", "name": "All tools"},
    "a[href*='/settings']",
    "a[href*='/business-settings']",
    "a[aria-label='Settings']",
    "a[aria-label='Business settings']",
    "svg[aria-label='Settings']",
    "span:has-text('Settings')",
    "div[role='button']:has-text('Settings')",
]

ACCOUNTS_MENU_ITEMS = [
    {"role": "button", "name": "Accounts"},
    {"role": "treeitem", "name": "Accounts"},
    "div[role='button']:has-text('Accounts')",
    "span:has-text('Accounts')",
    "div:has-text('Accounts')",
]

AD_ACCOUNTS_NAV_ITEMS = [
    {"role": "link", "name": "Ad accounts"},
    {"role": "link", "name": "Ad Accounts"},
    {"role": "treeitem", "name": "Ad accounts"},
    {"role": "treeitem", "name": "Ad Accounts"},
    {"role": "button", "name": "Ad accounts"},
    {"role": "button", "name": "Ad Accounts"},
    {"role": "tab", "name": "Ad accounts"},
    "a[href*='/ad_accounts']",
    "a[href*='/ad-accounts']",
    "span:has-text('Ad accounts')",
    "span:has-text('Ad Accounts')",
    "div:has-text('Ad accounts')",
    "div:has-text('Advertising accounts')",
]

# ==============================================================================
# 5. Ad Account Creation Dialog & Triggers
# ==============================================================================
ADD_AD_ACCOUNT_BUTTONS = [
    "[role='button'][data-surface*='add-asset-by-asset-type']",
    {"role": "button", "name": "Add"},
    {"role": "button", "name": "Create"},
    {"role": "button", "name": "Create ad account"},
    {"role": "button", "name": "Create a new ad account"},
    {"role": "button", "name": "New ad account"},
    {"role": "button", "name": "Add an ad account"},
    "button:has-text('Add')",
    "button:has-text('Create')",
    "button:has-text('Create Ad Account')",
    "button:has-text('Create a new ad account')",
    "div[role='button']:has-text('Add')",
    "div[role='button']:has-text('Create')",
]

CREATE_NEW_ACCOUNT_MENU_OPTIONS = [
    {"role": "menuitem", "name": "Create a new ad account"},
    {"role": "menuitem", "name": "Create new ad account"},
    {"role": "option", "name": "Create a new ad account"},
    {"role": "button", "name": "Create a new ad account"},
    "div[role='menuitem']:has-text('Create a new ad account')",
    "span:has-text('Create a new ad account')",
    "div:has-text('Create a new ad account')",
    "li:has-text('Create a new ad account')",
]

# ==============================================================================
# 6. Form Field Selectors
# ==============================================================================
AD_ACCOUNT_NAME_INPUTS = [
    {"label": "Ad account name"},
    {"label": "Account name"},
    {"placeholder": "Ad account name"},
    {"placeholder": "Account name"},
    "input[name='adAccountName']",
    "input[name='name']",
    "input[aria-label='Ad account name']",
    "input[aria-label='Account name']",
    "input[type='text'][placeholder*='account name' i]",
    "div[role='dialog'] input[type='text']",
]

TIMEZONE_DROPDOWNS = [
    {"label": "Time zone"},
    {"label": "Timezone"},
    {"role": "combobox", "name": "Time zone"},
    {"role": "combobox", "name": "Timezone"},
    "div[aria-label*='Time zone' i]",
    "div[aria-label*='Timezone' i]",
    "button:has-text('GMT')",
    "div:has-text('Time zone')",
]

TIMEZONE_TARGET_OPTIONS = [
    "Asia/Kolkata",
    "Kolkata",
    "(GMT+05:30) India Standard Time",
    "GMT+05:30",
    "India Standard Time",
    "Asia/Calcutta",
]

CURRENCY_DROPDOWNS = [
    {"label": "Currency"},
    {"role": "combobox", "name": "Currency"},
    "div[aria-label*='Currency' i]",
    "button:has-text('Currency')",
    "button:has-text('INR')",
    "button:has-text('Indian Rupee')",
    "div:has-text('Currency')",
]

CURRENCY_TARGET_OPTIONS = [
    "INR - Indian Rupee",
    "INR",
    "Indian Rupee",
    "Indian rupee (INR)",
    "INR (₹)",
]

CATEGORY_DROPDOWNS = [
    {"label": "Category"},
    {"label": "Business category"},
    {"role": "combobox", "name": "Category"},
    "div[aria-label*='Category' i]",
    "div:has-text('Category')",
]

CATEGORY_TARGET_OPTIONS = [
    "Advertising/Marketing",
    "Digital Creator",
    "Business Service",
    "Professional Service",
    "Marketing",
    "E-commerce",
    "General",
]

# ==============================================================================
# 7. Form Submission & Confirmation Buttons
# ==============================================================================
SUBMIT_FORM_BUTTONS = [
    {"role": "button", "name": "Create"},
    {"role": "button", "name": "Create Ad Account"},
    {"role": "button", "name": "Create ad account"},
    {"role": "button", "name": "Confirm"},
    {"role": "button", "name": "Next"},
    {"role": "button", "name": "Done"},
    {"role": "button", "name": "Save"},
    "button[type='submit']",
    "div[role='dialog'] button:has-text('Create')",
    "div[role='dialog'] button:has-text('Next')",
    "div[role='dialog'] button:has-text('Confirm')",
]

AD_ACCOUNT_USAGE_NEXT_BUTTON = (
    "[role='button'][data-surface*='settings-create-adaccount-usage-next-button']"
)

AD_ACCOUNT_DETAILS_NEXT_BUTTON = (
    "[role='button'][data-surface*='settings-create-adaccount-info-next-button']"
)

AD_ACCOUNT_CONFIRM_BUTTON = (
    "[role='button'][data-surface*='add-asset-confirm-button']"
)

AD_ACCOUNT_TERMS_CHECKBOX = "div[role='dialog'] input[type='checkbox']"

# ==============================================================================
# 8. Success Verification & ID Extraction Selectors
# ==============================================================================
SUCCESS_INDICATORS = [
    "div:has-text('Ad account created')",
    "div:has-text('Account created successfully')",
    "div:has-text('was created')",
    "div:has-text('Add payment info')",
    "div:has-text('Assign people and set permissions')",
    "div:has-text('Payment method')",
    "span:has-text('ID:')",
    "span:has-text('Act. ')",
    "span:has-text('Account ID:')",
    "div[role='dialog']:has-text('created')",
]

AD_ACCOUNT_ID_PATTERNS = [
    r"ID:\s*(\d{8,25})",
    r"Account\s*ID:\s*(\d{8,25})",
    r"act_(\d{8,25})",
    r"(\b\d{12,18}\b)",
]

# ==============================================================================
# 9. Cookie Consent & Overlay Selectors (Strict Decline / Essential Only)
# ==============================================================================
COOKIE_DECLINE_PATTERNS = [
    r"^\s*decline\s+(?:optional\s+)?cookies?\s*$",
    r"^\s*only\s+allow\s+essential\s+cookies?\s*$",
    r"^\s*decline\s+optional\s*$",
    r"^\s*decline\s+cookies?\s*$",
    r"^\s*decline\s*$",
    r"^\s*reject\s+(?:optional\s+)?cookies?\s*$",
    r"^\s*reject\s+all\s*$",
    r"^\s*reject\s+cookies?\s*$",
    r"^\s*reject\s*$",
    r"^\s*block\s+cookies?\s*$",
    r"^\s*essential\s+cookies?\s+only\s*$",
    r"^\s*only\s+essential\s+cookies?\s*$",
    r"^\s*essential\s+only\s*$",
    r"^\s*refuse\s+(?:optional\s+)?cookies?\s*$",
    r"^\s*don'?t\s+allow\s+optional\s+cookies?\s*$",
    r"^\s*use\s+essential\s+cookies?\s+only\s*$",
    r"^\s*allow\s+the\s+use\s+of\s+essential\s+cookies?\s+only\s*$",
    r"^\s*opt\s+out\s+of\s+optional\s+cookies?\s*$",
]

COOKIE_DECLINE_SELECTORS = [
    "button[data-cookiebanner='decline_button']",
    "button[data-cookiebanner='essential_button']",
    "[data-testid='cookie-policy-dialog-decline-button']",
    "[data-testid='cookie-policy-manage-dialog-decline-button']",
    "[data-testid='cookie-policy-manage-dialog-accept-essential-button']",
    "[data-testid='cookie-banner-decline-button']",
    "button:has-text('Decline optional cookies')",
    "button:has-text('Only allow essential cookies')",
    "button:has-text('Decline cookies')",
    "button:has-text('Reject all')",
    "button:has-text('Reject optional cookies')",
    "button:has-text('Only essential cookies')",
    "button:has-text('Essential cookies only')",
    "div[role='dialog'] button:has-text('Decline')",
    "div[role='dialog'] button:has-text('essential')",
    "div[role='dialog'] button:has-text('Reject')",
    "div[role='dialog'] button:has-text('Block')",
    "div[role='button']:has-text('Decline optional cookies')",
    "div[role='button']:has-text('Only allow essential cookies')",
    "div[role='button']:has-text('Decline cookies')",
    "div[role='button']:has-text('Decline')",
    "div[role='button']:has-text('Reject all')",
    "button[aria-label*='Decline' i]",
    "button[aria-label*='essential' i]",
]

INSTAGRAM_POST_LOGIN_DISMISS_PATTERNS = [
    r"^\s*not\s+now\s*$",
    r"^\s*cancel\s*$",
]
