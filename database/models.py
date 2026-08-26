"""SQLAlchemy models for history, state tracking, and unique name records."""
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, BigInteger, String, DateTime, Text, Boolean
from .db import Base


class AdAccountHistory(Base):
    """Stores all ad accounts created or verified through the automation."""
    __tablename__ = "ad_account_history"

    id = Column(Integer, primary_key=True, index=True)
    instagram_username = Column(String(100), nullable=True, default="unknown")
    business_name = Column(String(200), nullable=True, default="Personal/Business Portfolio")
    business_id = Column(String(100), nullable=True)
    ad_account_name = Column(String(200), nullable=False, index=True)
    ad_account_id = Column(String(100), nullable=True, index=True)
    currency = Column(String(20), nullable=False, default="Meta default")
    timezone = Column(String(50), nullable=False, default="Meta default")
    status = Column(String(50), nullable=False, default="SUCCESS")
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    def to_dict(self):
        """Serialize model to dictionary."""
        return {
            "id": self.id,
            "instagram_username": self.instagram_username,
            "business_name": self.business_name,
            "business_id": self.business_id,
            "ad_account_name": self.ad_account_name,
            "ad_account_id": self.ad_account_id or "Pending / Not Captured",
            "currency": self.currency,
            "timezone": self.timezone,
            "status": self.status,
            "details": self.details,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }


class AutomationRunState(Base):
    """Stores the latest state of the automation state machine for crash recovery and persistence."""
    __tablename__ = "automation_run_state"

    id = Column(Integer, primary_key=True, default=1)
    current_state = Column(String(100), nullable=False, default="IDLE")
    step_detail = Column(String(255), nullable=True, default="Ready to start")
    instagram_username = Column(String(100), nullable=True)
    business_name = Column(String(200), nullable=True)
    last_error = Column(Text, nullable=True)
    is_running = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "current_state": self.current_state,
            "step_detail": self.step_detail,
            "instagram_username": self.instagram_username,
            "business_name": self.business_name,
            "last_error": self.last_error,
            "is_running": self.is_running,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }


class GeneratedNameHistory(Base):
    """Keeps a persistent log of generated ad account names to avoid collisions."""
    __tablename__ = "generated_name_history"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class TelegramUser(Base):
    """Tracks registered Telegram users for broadcasting and analytics."""
    __tablename__ = "telegram_users"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(BigInteger, unique=True, index=True, nullable=False)
    username = Column(String(100), nullable=True)
    first_name = Column(String(150), nullable=True)
    last_name = Column(String(150), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    free_success_count = Column(Integer, default=0, nullable=False)
    joined_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    last_active_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "is_active": self.is_active,
            "free_success_count": self.free_success_count,
            "joined_at": self.joined_at.strftime("%Y-%m-%d %H:%M:%S") if self.joined_at else "",
            "last_active_at": self.last_active_at.strftime("%Y-%m-%d %H:%M:%S") if self.last_active_at else "",
        }


class ProUser(Base):
    """Stores persistent Pro and Ultimate plan grants with optional expiration for Telegram users."""
    __tablename__ = "pro_users"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(BigInteger, unique=True, index=True, nullable=False)
    plan_type = Column(String(50), nullable=False, default="PRO")  # "PRO" or "ULTIMATE"
    granted_by = Column(BigInteger, nullable=False)
    granted_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=True)  # None = Lifetime / permanent

    @property
    def is_expired(self) -> bool:
        """Check if plan grant has expired."""
        if self.expires_at is None:
            return False
        # Normalize to UTC comparison
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp <= datetime.now(timezone.utc)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "plan_type": self.plan_type,
            "granted_by": self.granted_by,
            "granted_at": self.granted_at.strftime("%Y-%m-%d %H:%M:%S") if self.granted_at else "",
            "expires_at": self.expires_at.strftime("%Y-%m-%d %H:%M:%S") if self.expires_at else "Lifetime",
            "is_expired": self.is_expired,
        }

