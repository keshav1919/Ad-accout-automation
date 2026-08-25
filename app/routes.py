"""API and Web page routes."""
from typing import List, Optional
from fastapi import APIRouter, Request, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.db import get_db, SessionLocal
from database.models import AdAccountHistory, AutomationRunState
from automation.engine import automation_engine
from automation.batch import MAX_BATCH_ACCOUNTS, batch_manager
from automation.instagram import InstagramCredentials
from browser.session import browser_session
from .server import templates, ws_manager

router = APIRouter()


class AccountLoginRequest(BaseModel):
    instagram_username: str
    instagram_password: str
    instagram_2fa_secret: Optional[str] = None


class StartAutomationRequest(BaseModel):
    dry_run: Optional[bool] = False
    accounts: Optional[List[AccountLoginRequest]] = None
    instagram_username: Optional[str] = None
    instagram_password: Optional[str] = None
    instagram_2fa_secret: Optional[str] = None


def _credentials_from_payload(payload: Optional[StartAutomationRequest]) -> Optional[InstagramCredentials]:
    """Build one-run credentials without saving them to the database or environment."""
    if not payload:
        return None
    username = (payload.instagram_username or "").strip()
    password = payload.instagram_password or ""
    secret = (payload.instagram_2fa_secret or "").strip() or None
    if not username and not password and not secret:
        return None
    if not username or not password:
        raise HTTPException(status_code=422, detail="Instagram username and password are required.")
    return InstagramCredentials(username=username, password=password, totp_secret=secret)


def _credentials_list_from_payload(payload: Optional[StartAutomationRequest]) -> List[InstagramCredentials]:
    if not payload:
        raise HTTPException(status_code=422, detail="At least one Instagram account is required.")
    if payload.accounts is not None:
        if not 1 <= len(payload.accounts) <= MAX_BATCH_ACCOUNTS:
            raise HTTPException(
                status_code=422,
                detail=f"Enter between 1 and {MAX_BATCH_ACCOUNTS} Instagram accounts.",
            )
        credentials = []
        for index, account in enumerate(payload.accounts, start=1):
            username = account.instagram_username.strip()
            password = account.instagram_password
            secret = (account.instagram_2fa_secret or "").strip() or None
            if not username or not password:
                raise HTTPException(
                    status_code=422,
                    detail=f"Username and password are required for account {index}.",
                )
            credentials.append(InstagramCredentials(username, password, secret))
        return credentials

    single = _credentials_from_payload(payload)
    if not single:
        raise HTTPException(status_code=422, detail="At least one Instagram account is required.")
    return [single]


# ==============================================================================
# Web Page HTML Routes
# ==============================================================================
@router.get("/", response_class=HTMLResponse)
async def index_page(request: Request):
    """Main local automation control dashboard."""
    status = automation_engine.get_status()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"status": status, "batch": batch_manager.get_status()},
    )


@router.get("/history", response_class=HTMLResponse)
async def history_page(request: Request, db: Session = Depends(get_db)):
    """Created Ad Accounts history management page."""
    records = db.query(AdAccountHistory).order_by(AdAccountHistory.created_at.desc()).all()
    history_list = [r.to_dict() for r in records]
    return templates.TemplateResponse(
        request=request,
        name="history.html",
        context={"records": history_list},
    )


# ==============================================================================
# Automation Control API Endpoints
# ==============================================================================
@router.get("/api/status")
async def get_system_status():
    """Get current status of automation, Chrome, Instagram and Meta."""
    status = automation_engine.get_status()
    status["batch"] = batch_manager.get_status()
    return status


@router.post("/api/automation/start")
async def start_automation(payload: StartAutomationRequest = None):
    """Start the automated Meta Business Suite workflow."""
    dry_run = payload.dry_run if payload else False
    if automation_engine.is_running or batch_manager.is_running:
        return JSONResponse({"status": "already_running", "message": "Automation is already running."})

    try:
        credentials = _credentials_list_from_payload(payload)
        await batch_manager.start(credentials, dry_run=dry_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({
        "status": "started",
        "dry_run": dry_run,
        "accounts": len(credentials),
        "max_parallel": 2,
        "message": "Batch automation started successfully.",
    })


@router.post("/api/automation/stop")
async def stop_automation():
    """Stop currently active automation execution."""
    await batch_manager.stop()
    await automation_engine.stop()
    return JSONResponse({"status": "stopped", "message": "Automation execution stopped."})


@router.post("/api/automation/retry")
async def retry_automation(payload: StartAutomationRequest = None):
    """Retry automation flow."""
    try:
        credentials = _credentials_list_from_payload(payload)
        dry_run = payload.dry_run if payload else None
        if batch_manager.is_running:
            raise HTTPException(status_code=409, detail="A batch is already running.")
        await batch_manager.start(credentials, dry_run=bool(dry_run))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({"status": "retried", "message": "Automation retry initiated."})


# ==============================================================================
# Quick Browser Launcher Endpoints
# ==============================================================================
@router.post("/api/browser/open-instagram")
async def open_instagram():
    """Open or focus Chrome to Instagram."""
    await browser_session.navigate_to("https://www.instagram.com/")
    return JSONResponse({"status": "ok", "message": "Navigated to Instagram."})


@router.post("/api/browser/open-meta")
async def open_meta():
    """Open or focus Chrome to Meta Business Suite."""
    await browser_session.navigate_to("https://business.facebook.com/latest/home")
    return JSONResponse({"status": "ok", "message": "Navigated to Meta Business Suite."})


@router.post("/api/browser/open-ad-accounts")
async def open_ad_accounts():
    """Open or focus Chrome to Ad Accounts page."""
    await browser_session.navigate_to("https://business.facebook.com/latest/settings/ad_accounts")
    return JSONResponse({"status": "ok", "message": "Navigated to Ad Accounts."})


# ==============================================================================
# History REST API Endpoints
# ==============================================================================
@router.get("/api/history")
async def get_history_api(db: Session = Depends(get_db)):
    """Fetch all history records as JSON."""
    records = db.query(AdAccountHistory).order_by(AdAccountHistory.created_at.desc()).all()
    return [r.to_dict() for r in records]


@router.delete("/api/history/{record_id}")
async def delete_history_record(record_id: int, db: Session = Depends(get_db)):
    """Delete a local history record."""
    record = db.query(AdAccountHistory).filter(AdAccountHistory.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    
    db.delete(record)
    db.commit()
    return JSONResponse({"status": "deleted", "id": record_id})


# ==============================================================================
# WebSocket Endpoint for Live Logs & State Updates
# ==============================================================================
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep-alive receive
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
