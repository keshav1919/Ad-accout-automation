"""User database operations for tracking Telegram users, broadcast recipients, and analytics."""
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple, Any
from sqlalchemy.orm import Session

from database.db import get_db
from database.models import TelegramUser, AdAccountHistory, ProUser
from utils.logger import log_event


def register_or_update_user(
    user_id: int,
    username: Optional[str] = None,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
) -> TelegramUser:
    """Register a new Telegram user or update their last_active timestamp and profile info."""
    db: Session = next(get_db())
    try:
        user = db.query(TelegramUser).filter(TelegramUser.user_id == user_id).first()
        now = datetime.now(timezone.utc)
        if not user:
            user = TelegramUser(
                user_id=user_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                is_active=True,
                joined_at=now,
                last_active_at=now,
            )
            db.add(user)
            log_event("info", f"Registered new bot user: {user_id} (@{username or 'no_user'})")
        else:
            user.username = username or user.username
            user.first_name = first_name or user.first_name
            user.last_name = last_name or user.last_name
            user.is_active = True
            user.last_active_at = now

        db.commit()
        db.refresh(user)
        return user
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to register/update user {user_id}: {exc}")
        raise
    finally:
        db.close()


def get_all_active_users() -> List[TelegramUser]:
    """Retrieve all users who have not blocked the bot for broadcasting."""
    db: Session = next(get_db())
    try:
        return db.query(TelegramUser).filter(TelegramUser.is_active == True).all()
    finally:
        db.close()


def get_all_users() -> List[TelegramUser]:
    """Retrieve all registered users."""
    db: Session = next(get_db())
    try:
        return db.query(TelegramUser).all()
    finally:
        db.close()


def mark_user_blocked(user_id: int):
    """Mark a user as having blocked the bot."""
    db: Session = next(get_db())
    try:
        user = db.query(TelegramUser).filter(TelegramUser.user_id == user_id).first()
        if user:
            user.is_active = False
            db.commit()
            log_event("info", f"User {user_id} marked as inactive/blocked bot.")
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to mark user {user_id} as blocked: {exc}")
    finally:
        db.close()


def grant_user_plan(
    user_id: int,
    granted_by: int,
    plan_type: str = "PRO",
    duration_hours: Optional[float] = None,
) -> Tuple[bool, Optional[datetime]]:
    """
    Grant or update persistent plan access (PRO or ULTIMATE) with optional auto-expiry.
    Returns (is_new_record, expires_at_datetime).
    """
    db: Session = next(get_db())
    try:
        norm_plan = (plan_type or "PRO").strip().upper()
        if norm_plan not in ("PRO", "ULTIMATE"):
            norm_plan = "PRO"

        now = datetime.now(timezone.utc)
        expires_at = None
        if duration_hours is not None and duration_hours > 0:
            expires_at = now + timedelta(hours=float(duration_hours))

        existing = db.query(ProUser).filter(ProUser.user_id == user_id).first()
        if existing:
            existing.plan_type = norm_plan
            existing.granted_by = granted_by
            existing.granted_at = now
            existing.expires_at = expires_at
            db.commit()
            db.refresh(existing)
            log_event("info", f"User {user_id} plan updated to {norm_plan} by {granted_by} (Expires: {expires_at}).")
            return False, expires_at

        new_grant = ProUser(
            user_id=user_id,
            plan_type=norm_plan,
            granted_by=granted_by,
            granted_at=now,
            expires_at=expires_at,
        )
        db.add(new_grant)
        db.commit()
        db.refresh(new_grant)
        log_event("info", f"User {user_id} granted new {norm_plan} plan by {granted_by} (Expires: {expires_at}).")
        return True, expires_at
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to grant plan to user {user_id}: {exc}")
        raise
    finally:
        db.close()


def grant_pro_access(user_id: int, granted_by: int, duration_hours: Optional[float] = None) -> bool:
    """Grant persistent Pro access with optional duration."""
    grant_user_plan(user_id, granted_by, plan_type="PRO", duration_hours=duration_hours)
    return True


def grant_ultimate_access(user_id: int, granted_by: int, duration_hours: Optional[float] = None) -> bool:
    """Grant persistent Ultimate access with optional duration."""
    grant_user_plan(user_id, granted_by, plan_type="ULTIMATE", duration_hours=duration_hours)
    return True


def revoke_user_plan(user_id: int) -> bool:
    """Revoke any active plan for a user. Return True when a grant was removed."""
    db: Session = next(get_db())
    try:
        grant = db.query(ProUser).filter(ProUser.user_id == user_id).first()
        if not grant:
            return False

        db.delete(grant)
        db.commit()
        log_event("info", f"Plan access was revoked for user {user_id}.")
        return True
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to revoke plan access for user {user_id}: {exc}")
        raise
    finally:
        db.close()


def revoke_pro_access(user_id: int) -> bool:
    """Revoke Pro or Ultimate access for a user."""
    return revoke_user_plan(user_id)


def revoke_ultimate_access(user_id: int) -> bool:
    """Revoke Ultimate access for a user."""
    return revoke_user_plan(user_id)


def get_user_plan(user_id: int) -> Optional[Dict]:
    """
    Retrieve active plan details for a user.
    If the plan has expired, automatically revokes it and returns None.
    """
    db: Session = next(get_db())
    try:
        grant = db.query(ProUser).filter(ProUser.user_id == user_id).first()
        if not grant:
            return None

        if grant.is_expired:
            db.delete(grant)
            db.commit()
            log_event("info", f"User {user_id} plan ({grant.plan_type}) expired and was removed.")
            return None

        return {
            "plan_type": grant.plan_type or "PRO",
            "granted_by": grant.granted_by,
            "granted_at": grant.granted_at,
            "expires_at": grant.expires_at,
            "is_active": True,
        }
    finally:
        db.close()


def has_pro_access(user_id: int) -> bool:
    """Return whether a user has an active Pro or Ultimate grant."""
    plan = get_user_plan(user_id)
    return plan is not None


def has_ultimate_access(user_id: int) -> bool:
    """Return whether a user has an active Ultimate grant."""
    plan = get_user_plan(user_id)
    return plan is not None and plan.get("plan_type", "").upper() == "ULTIMATE"


def cleanup_expired_plans() -> int:
    """Clean up any expired plan records across the database."""
    db: Session = next(get_db())
    try:
        now = datetime.now(timezone.utc)
        grants = db.query(ProUser).filter(ProUser.expires_at.isnot(None)).all()
        expired_count = 0
        for g in grants:
            if g.is_expired:
                db.delete(g)
                expired_count += 1
        if expired_count > 0:
            db.commit()
            log_event("info", f"Cleaned up {expired_count} expired plan grants.")
        return expired_count
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to cleanup expired plans: {exc}")
        return 0
    finally:
        db.close()



def get_user_analytics() -> Dict:
    """Calculate comprehensive user and bot analytics."""
    db: Session = next(get_db())
    try:
        total_users = db.query(TelegramUser).count()
        active_users = db.query(TelegramUser).filter(TelegramUser.is_active == True).count()
        blocked_users = total_users - active_users

        # 24h and 7d active users
        now = datetime.now(timezone.utc)
        since_24h = now - timedelta(hours=24)
        since_7d = now - timedelta(days=7)

        active_24h = db.query(TelegramUser).filter(
            TelegramUser.is_active == True,
            TelegramUser.last_active_at >= since_24h
        ).count()

        active_7d = db.query(TelegramUser).filter(
            TelegramUser.is_active == True,
            TelegramUser.last_active_at >= since_7d
        ).count()

        # Total created ad accounts
        total_ad_accounts = db.query(AdAccountHistory).filter(AdAccountHistory.status == "SUCCESS").count()

        return {
            "total_users": total_users,
            "active_users": active_users,
            "blocked_users": blocked_users,
            "active_24h": active_24h,
            "active_7d": active_7d,
            "total_ad_accounts": total_ad_accounts,
        }
    finally:
        db.close()


def get_existing_ad_account_for_instagram_user(username: str) -> Optional[AdAccountHistory]:
    """Check if an Instagram username already has a successfully created Ad Account."""
    if not username:
        return None
    clean_user = username.strip().lstrip("@").lower()
    db: Session = next(get_db())
    try:
        from sqlalchemy import func
        return db.query(AdAccountHistory).filter(
            func.lower(AdAccountHistory.instagram_username) == clean_user,
            AdAccountHistory.status == "SUCCESS"
        ).order_by(AdAccountHistory.created_at.desc()).first()
    finally:
        db.close()


def get_user_free_success_count(user_id: int) -> int:
    """Retrieve how many successful ad accounts a user has created on free trial."""
    if user_id is None:
        return 0
    db: Session = next(get_db())
    try:
        user = db.query(TelegramUser).filter(TelegramUser.user_id == int(user_id)).first()
        if user and user.free_success_count is not None:
            return int(user.free_success_count)
        return 0
    finally:
        db.close()


def increment_user_free_success(user_id: int) -> int:
    """Increment user's free success count by 1 and return the new total."""
    if user_id is None:
        return 0
    db: Session = next(get_db())
    try:
        now = datetime.now(timezone.utc)
        user = db.query(TelegramUser).filter(TelegramUser.user_id == int(user_id)).first()
        if not user:
            user = TelegramUser(
                user_id=int(user_id),
                is_active=True,
                free_success_count=1,
                joined_at=now,
                last_active_at=now,
            )
            db.add(user)
            new_count = 1
        else:
            current = int(user.free_success_count or 0)
            new_count = current + 1
            user.free_success_count = new_count
            user.last_active_at = now

        db.commit()
        log_event("info", f"User {user_id} free ad account success count incremented to {new_count}.")
        return new_count
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to increment free success count for user {user_id}: {exc}")
        return 0
    finally:
        db.close()


def reset_user_free_success(user_id: int) -> bool:
    """Reset user's free success count back to 0 (Admin reset)."""
    if user_id is None:
        return False
    db: Session = next(get_db())
    try:
        user = db.query(TelegramUser).filter(TelegramUser.user_id == int(user_id)).first()
        if user:
            user.free_success_count = 0
            db.commit()
            log_event("info", f"User {user_id} free success count reset to 0.")
            return True
        return False
    except Exception as exc:
        db.rollback()
        log_event("error", f"Failed to reset free success count for user {user_id}: {exc}")
        return False
    finally:
        db.close()


def has_free_trials_left(user_id: int, limit: int = 3) -> bool:
    """Check whether a user has free trial creations remaining."""
    return get_user_free_success_count(user_id) < limit

