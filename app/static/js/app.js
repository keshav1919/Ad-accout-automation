/**
 * Client-side Controller & Real-Time WebSocket Manager for Meta Business Automation
 */

const STATE_ORDER = [
    "CHECK_INSTAGRAM",
    "OPEN_META",
    "META_AUTH",
    "ACCOUNT_SELECTION",
    "BUSINESS_SETUP",
    "OPEN_SETTINGS",
    "OPEN_AD_ACCOUNTS",
    "START_CREATE",
    "FILL_ACCOUNT",
    "VERIFY_FORM",
    "SUBMIT",
    "VERIFY_SUCCESS"
];

let ws = null;
let reconnectTimer = null;
let currentSuccessData = null;

// Initialize when DOM ready
document.addEventListener("DOMContentLoaded", () => {
    bindAccountProcessButtons();
    initWebSocket();
    pollStatus();
});

function bindAccountProcessButtons() {
    document.addEventListener("click", (event) => {
        const target = event.target instanceof Element ? event.target : null;
        const processButton = target?.closest(".process-account-btn");
        if (!processButton) return;

        event.preventDefault();
        handleProcessAccount(processButton);
    });
}

// ==============================================================================
// WebSocket Connection
// ==============================================================================
function initWebSocket() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    if (ws) {
        try { ws.close(); } catch (e) {}
    }

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        updateWsIndicator(true);
        if (reconnectTimer) {
            clearTimeout(reconnectTimer);
            reconnectTimer = null;
        }
    };

    ws.onmessage = (event) => {
        try {
            const msg = JSON.parse(event.data);
            if (msg.type === "STATE_UPDATE") {
                updateUIState(msg.data);
            } else if (msg.type === "BATCH_UPDATE") {
                updateBatchUI(msg.data);
            } else if (msg.type === "LOG_EVENT") {
                appendLog(msg.data);
            }
        } catch (e) {
            console.error("Error processing WS message:", e);
        }
    };

    ws.onclose = () => {
        updateWsIndicator(false);
        if (!reconnectTimer) {
            reconnectTimer = setTimeout(initWebSocket, 2000);
        }
    };

    ws.onerror = () => {
        updateWsIndicator(false);
    };
}

function updateWsIndicator(isConnected) {
    const indicator = document.getElementById("ws-indicator");
    const statusText = document.getElementById("ws-status-text");
    if (!indicator || !statusText) return;

    if (isConnected) {
        indicator.classList.remove("disconnected");
        statusText.innerText = "Connected";
    } else {
        indicator.classList.add("disconnected");
        statusText.innerText = "Reconnecting...";
    }
}

// ==============================================================================
// UI State Updates
// ==============================================================================
function updateUIState(data) {
    if (!data) return;

    // 1. Chrome Status Badge
    const chromeBadge = document.getElementById("chrome-status-badge");
    const chromeText = document.getElementById("chrome-status-text");
    if (chromeBadge && chromeText) {
        if (data.is_running || data.browser_ready) {
            chromeBadge.className = "status-badge status-ready";
            chromeText.innerText = "🟢 Ready";
        } else {
            chromeBadge.className = "status-badge";
            chromeText.innerText = "⚪ Idle";
        }
    }

    // 2. Instagram Status Badge & Username
    const igBadge = document.getElementById("instagram-status-badge");
    const igText = document.getElementById("instagram-status-text");
    const igUser = document.getElementById("instagram-username-text");
    if (igBadge && igText) {
        if (data.instagram_logged_in) {
            igBadge.className = "status-badge status-logged-in";
            igText.innerText = "🟢 Logged In";
            if (igUser) igUser.innerText = `@${data.instagram_username}`;
        } else if (data.state === "CHECK_INSTAGRAM" || data.state === "MANUAL_ACTION_REQUIRED") {
            igBadge.className = "status-badge status-warning";
            igText.innerText = "🟡 Login Required";
        } else {
            igBadge.className = "status-badge";
            igText.innerText = "⚪ Unchecked";
        }
    }

    // 3. Meta Business Name
    if (igBadge && igText && !data.instagram_logged_in && !data.is_running) {
        igBadge.className = "status-badge";
        igText.innerText = "Logged Out";
        if (igUser && data.instagram_username && data.instagram_username !== "unknown") {
            igUser.innerText = `@${data.instagram_username} (logged out)`;
        }
    }

    const metaText = document.getElementById("meta-business-text");
    if (metaText && data.business_name) {
        metaText.innerText = data.business_name;
    }

    // 4. Automation State Badge & Detail
    const stateBadge = document.getElementById("automation-state-badge");
    const stateText = document.getElementById("automation-state-text");
    const stepDetail = document.getElementById("step-detail-text");
    if (stateBadge && stateText) {
        stateText.innerText = data.state;
        if (data.state === "DONE") {
            stateBadge.className = "status-badge status-success";
        } else if (data.state === "FAILED") {
            stateBadge.className = "status-badge status-danger";
        } else if (data.state === "MANUAL_ACTION_REQUIRED") {
            stateBadge.className = "status-badge status-manual";
        } else if (data.is_running) {
            stateBadge.className = "status-badge status-running";
        } else {
            stateBadge.className = "status-badge";
        }
    }
    if (stepDetail && data.step_detail) {
        stepDetail.innerText = data.step_detail;
    }

    // 5. Button States
    const btnStart = document.getElementById("btn-start");
    const btnStop = document.getElementById("btn-stop");
    const btnRetry = document.getElementById("btn-retry");
    if (btnStart && btnStop) {
        btnStart.disabled = data.is_running;
        btnStop.disabled = !data.is_running;
        if (btnRetry) btnRetry.disabled = data.is_running;
    }

    // 6. Manual Action Banner
    const manualBanner = document.getElementById("manual-action-banner");
    const manualMsg = document.getElementById("manual-action-msg");
    if (manualBanner) {
        if (data.state === "MANUAL_ACTION_REQUIRED") {
            manualBanner.style.display = "flex";
            if (manualMsg && data.step_detail) manualMsg.innerText = data.step_detail;
        } else {
            manualBanner.style.display = "none";
        }
    }

    // 7. Stepper Progression
    updateStepper(data.state);

    // 8. Success Result Card
    const successCard = document.getElementById("success-card");
    if (successCard) {
        if (data.created_account || (data.state === "DONE" && data.ad_account_name)) {
            currentSuccessData = data.created_account || {
                ad_account_name: data.ad_account_name,
                ad_account_id: "Captured in Meta Suite",
            };
            document.getElementById("success-ig-username").innerText = `@${data.instagram_username || 'active_user'}`;
            document.getElementById("success-business-name").innerText = data.business_name || 'Portfolio';
            document.getElementById("success-ad-account-name").innerText = currentSuccessData.ad_account_name || data.ad_account_name || 'New Ad Account';
            document.getElementById("success-ad-account-id").innerText = currentSuccessData.ad_account_id || 'Captured';
            const defaults = document.getElementById("success-account-defaults");
            if (defaults) {
                defaults.innerText = `${currentSuccessData.currency || 'Random Meta option'} / ${currentSuccessData.timezone || 'Random Meta option'}`;
            }
            document.getElementById("success-timestamp").innerText = new Date().toLocaleString();
            successCard.style.display = "block";
        } else if (data.is_running && data.state === "CHECK_INSTAGRAM") {
            successCard.style.display = "none";
        }
    }
}

function updateStepper(currentState) {
    const currentIndex = STATE_ORDER.indexOf(currentState);

    STATE_ORDER.forEach((stepName, idx) => {
        const stepEl = document.getElementById(`step-${stepName}`);
        if (!stepEl) return;

        stepEl.classList.remove("active", "completed", "error");

        if (currentState === "DONE") {
            stepEl.classList.add("completed");
        } else if (currentState === "FAILED") {
            if (idx === currentIndex) {
                stepEl.classList.add("error");
            } else if (idx < currentIndex) {
                stepEl.classList.add("completed");
            }
        } else if (idx === currentIndex) {
            stepEl.classList.add("active");
        } else if (currentIndex > -1 && idx < currentIndex) {
            stepEl.classList.add("completed");
        }
    });
}

// ==============================================================================
// Terminal Logs
// ==============================================================================
function appendLog(logData) {
    const terminal = document.getElementById("terminal-logs");
    if (!terminal) return;

    const level = (logData.level || "INFO").toLowerCase();
    const time = logData.timestamp ? logData.timestamp.split(" ")[1] : new Date().toLocaleTimeString();
    const step = logData.step ? `[${logData.step}]` : "";
    const msg = logData.message || "";

    const logRow = document.createElement("div");
    logRow.className = `log-line log-${level}`;

    logRow.innerHTML = `
        <span class="log-time">[${time}]</span>
        ${step ? `<span class="log-step">${step}</span>` : ""}
        <span class="log-msg">${escapeHtml(msg)}</span>
    `;

    terminal.appendChild(logRow);

    const autoscroll = document.getElementById("autoscroll-checkbox");
    if (autoscroll && autoscroll.checked) {
        terminal.scrollTop = terminal.scrollHeight;
    }
}

function clearLogs() {
    const terminal = document.getElementById("terminal-logs");
    if (terminal) {
        terminal.innerHTML = "";
    }
}

function escapeHtml(text) {
    const div = document.createElement("div");
    div.innerText = text;
    return div.innerHTML;
}

// ==============================================================================
// User Actions API Callers
// ==============================================================================
async function handleStartAutomation() {
    const dryRun = document.getElementById("dry-run-toggle")?.checked || false;
    const payload = getLoginPayload(dryRun);
    if (!payload) return;
    try {
        const response = await fetch("/api/automation/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const res = await response.json();
        if (!response.ok) throw new Error(res.detail || res.message || "Request failed");
        clearSensitiveLoginFields();
        console.log("Start automation response:", res);
    } catch (e) {
        alert("Failed to start automation: " + e.message);
    }
}

async function handleStopAutomation() {
    try {
        await fetch("/api/automation/stop", { method: "POST" });
    } catch (e) {
        console.error("Stop error:", e);
    }
}

async function handleRetryAutomation() {
    const dryRun = document.getElementById("dry-run-toggle")?.checked || false;
    const payload = getLoginPayload(dryRun);
    if (!payload) return;
    try {
        const response = await fetch("/api/automation/retry", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const res = await response.json();
        if (!response.ok) throw new Error(res.detail || res.message || "Request failed");
        clearSensitiveLoginFields();
    } catch (e) {
        alert("Failed to retry: " + e.message);
    }
}

function getLoginPayload(dryRun) {
    const rows = Array.from(document.querySelectorAll(".account-login-row"));
    const accounts = [];
    for (let index = 0; index < rows.length; index++) {
        const row = rows[index];
        const username = row.querySelector(".account-username")?.value.trim() || "";
        const password = row.querySelector(".account-password")?.value || "";
        const secret = row.querySelector(".account-2fa-secret")?.value.trim() || "";
        if (!username && !password && !secret) continue;
        if (!username || !password) {
            alert(`Enter both username and password for Account ${index + 1}.`);
            return null;
        }
        accounts.push({
            instagram_username: username,
            instagram_password: password,
            instagram_2fa_secret: secret || null,
        });
    }
    if (accounts.length === 0) {
        alert("Enter details for at least one Instagram account.");
        return null;
    }
    const uniqueUsernames = new Set(accounts.map(account => account.instagram_username.toLowerCase()));
    if (uniqueUsernames.size !== accounts.length) {
        alert("Each Instagram username can appear only once in a batch.");
        return null;
    }
    return {
        dry_run: dryRun,
        accounts,
    };
}

function clearSensitiveLoginFields() {
    document.querySelectorAll(".account-password, .account-2fa-secret").forEach(input => {
        input.value = "";
    });
}

async function handleProcessAccount(button) {
    const row = button?.closest(".account-login-row");
    if (!row) return;
    const accountNumber = Array.from(document.querySelectorAll(".account-login-row")).indexOf(row) + 1;
    const username = row.querySelector(".account-username")?.value.trim() || "";
    const password = row.querySelector(".account-password")?.value || "";
    const secret = row.querySelector(".account-2fa-secret")?.value.trim() || "";
    if (!username || !password) {
        alert(`Enter both username and password for Account ${accountNumber}.`);
        return;
    }

    const dryRun = document.getElementById("dry-run-toggle")?.checked || false;
    const originalButtonText = button.innerText;
    button.disabled = true;
    button.innerText = "Starting...";
    try {
        const response = await fetch("/api/automation/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                dry_run: dryRun,
                accounts: [{
                    instagram_username: username,
                    instagram_password: password,
                    instagram_2fa_secret: secret || null,
                }],
            }),
        });
        const result = await response.json();
        if (!response.ok || result.status === "already_running") {
            throw new Error(result.detail || result.message || "Request failed");
        }
        const passwordInput = row.querySelector(".account-password");
        const secretInput = row.querySelector(".account-2fa-secret");
        if (passwordInput) passwordInput.value = "";
        if (secretInput) secretInput.value = "";
        const statusResponse = await fetch("/api/status");
        if (statusResponse.ok) {
            const statusData = await statusResponse.json();
            updateBatchUI(statusData.batch);
        }
    } catch (error) {
        button.disabled = false;
        button.innerText = originalButtonText;
        alert("Failed to process account: " + error.message);
    }
}

function addAccountRow() {
    const container = document.getElementById("account-inputs");
    if (!container) return;
    const count = container.querySelectorAll(".account-login-row").length;
    if (count >= 5) {
        alert("A batch can contain a maximum of five accounts.");
        return;
    }

    const row = document.createElement("div");
    row.className = "account-login-row";
    row.innerHTML = `
        <div class="account-row-header">
            <span class="account-row-title">Account ${count + 1}</span>
            <div class="account-row-actions">
                <button type="button" class="process-account-btn">Process this account</button>
                <button type="button" class="remove-account-btn" onclick="removeAccountRow(this)" title="Remove account">×</button>
            </div>
        </div>
        <div class="credentials-grid">
            <label class="form-field"><span>Instagram username</span><input class="account-username" type="text" autocomplete="off" placeholder="username" spellcheck="false"></label>
            <label class="form-field"><span>Instagram password</span><input class="account-password" type="password" autocomplete="off" placeholder="Password"></label>
            <label class="form-field"><span>Authenticator 2FA key</span><input class="account-2fa-secret" type="password" autocomplete="off" placeholder="Base32 setup key (optional)"></label>
        </div>`;
    container.appendChild(row);
    renumberAccountRows();
}

function removeAccountRow(button) {
    const rows = document.querySelectorAll(".account-login-row");
    if (rows.length <= 1) {
        alert("At least one account input must remain.");
        return;
    }
    const row = button?.closest(".account-login-row");
    if (row) row.remove();
    renumberAccountRows();
}

function renumberAccountRows() {
    const rows = Array.from(document.querySelectorAll(".account-login-row"));
    rows.forEach((row, index) => {
        row.dataset.accountIndex = String(index + 1);
        const title = row.querySelector(".account-row-title");
        if (title) title.innerText = `Account ${index + 1}`;
    });
    const addButton = document.getElementById("btn-add-account");
    if (addButton) addButton.disabled = rows.length >= 5;
}

function updateBatchUI(batch) {
    if (!batch) return;
    const card = document.getElementById("batch-status-card");
    const grid = document.getElementById("batch-jobs-grid");
    const summary = document.getElementById("batch-summary-text");
    if (!card || !grid || !summary) return;

    if (!batch.total) {
        card.style.display = "none";
        return;
    }
    card.style.display = "block";
    const counts = batch.counts || {};
    summary.innerText = `${batch.finished}/${batch.total} finished · ${counts.RUNNING || 0} running · ${counts.QUEUED || 0} queued`;
    grid.innerHTML = (batch.jobs || []).map(job => {
        const statusClass = String(job.status || "QUEUED").toLowerCase();
        const detail = job.error || job.step_detail || "Waiting for an available slot";
        return `<div class="batch-job batch-job-${statusClass}">
            <div class="batch-job-heading">
                <span class="batch-job-account">Account ${job.job_id}: @${escapeHtml(job.username)}</span>
                <span class="batch-job-status">${escapeHtml(job.status)}</span>
            </div>
            <div class="batch-job-detail">${escapeHtml(detail)}</div>
        </div>`;
    }).join("");

    const btnStart = document.getElementById("btn-start");
    const btnStop = document.getElementById("btn-stop");
    const btnRetry = document.getElementById("btn-retry");
    const btnAdd = document.getElementById("btn-add-account");
    if (btnStart) btnStart.disabled = batch.is_running;
    if (btnStop) btnStop.disabled = !batch.is_running;
    if (btnRetry) btnRetry.disabled = batch.is_running;
    if (btnAdd) btnAdd.disabled = batch.is_running || document.querySelectorAll(".account-login-row").length >= 5;
    document.querySelectorAll(".account-login-row input, .remove-account-btn, .process-account-btn").forEach(control => {
        control.disabled = batch.is_running;
    });
    if (!batch.is_running) {
        document.querySelectorAll(".process-account-btn").forEach(processButton => {
            processButton.innerText = "Process this account";
        });
    }

    const stateText = document.getElementById("automation-state-text");
    const stepDetail = document.getElementById("step-detail-text");
    const stateBadge = document.getElementById("automation-state-badge");
    const hasFailures = (counts.FAILED || 0) > 0;
    if (stateText) stateText.innerText = batch.is_running ? "BATCH RUNNING" : (hasFailures ? "BATCH FINISHED" : "BATCH COMPLETE");
    if (stepDetail) stepDetail.innerText = summary.innerText;
    if (stateBadge) stateBadge.className = `status-badge ${batch.is_running ? 'status-running' : (hasFailures ? 'status-danger' : 'status-success')}`;
}

async function openBrowserTarget(target) {
    const endpointMap = {
        "instagram": "/api/browser/open-instagram",
        "meta": "/api/browser/open-meta",
        "ad-accounts": "/api/browser/open-ad-accounts",
    };
    const endpoint = endpointMap[target];
    if (endpoint) {
        try {
            await fetch(endpoint, { method: "POST" });
        } catch (e) {
            console.error("Navigation error:", e);
        }
    }
}

async function pollStatus() {
    try {
        const response = await fetch("/api/status");
        if (response.ok) {
            const data = await response.json();
            updateUIState(data);
            updateBatchUI(data.batch);
        }
    } catch (e) {
        // Handled by WS
    }
}

// ==============================================================================
// Helpers
// ==============================================================================
function copySuccessId() {
    const idElem = document.getElementById("success-ad-account-id");
    if (idElem) {
        navigator.clipboard.writeText(idElem.innerText.trim());
        alert("Ad Account ID copied to clipboard!");
    }
}

function copyText(text, btnElem) {
    navigator.clipboard.writeText(text);
    if (btnElem) {
        const orig = btnElem.innerText;
        btnElem.innerText = "Copied!";
        setTimeout(() => { btnElem.innerText = orig; }, 1500);
    }
}
