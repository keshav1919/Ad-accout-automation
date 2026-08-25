"""Unit tests for SQLite database operations and models."""
from datetime import datetime, timezone
import pytest
from database.db import init_db, SessionLocal
from database.models import AdAccountHistory, AutomationRunState


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


def test_ad_account_history_crud():
    """Test creating, reading, and deleting AdAccountHistory records."""
    db = SessionLocal()
    try:
        # Create
        record = AdAccountHistory(
            instagram_username="test_creator",
            business_name="Test Business Ltd",
            business_id="1234567890",
            ad_account_name="Nova Ads 1001",
            ad_account_id="987654321012",
            currency="INR",
            timezone="Asia/Kolkata",
            status="SUCCESS",
            created_at=datetime.now(timezone.utc),
        )
        db.add(record)
        db.commit()

        # Read
        fetched = db.query(AdAccountHistory).filter(AdAccountHistory.ad_account_name == "Nova Ads 1001").first()
        assert fetched is not None
        assert fetched.instagram_username == "test_creator"
        assert fetched.currency == "INR"

        # Dict serialization
        d = fetched.to_dict()
        assert d["ad_account_name"] == "Nova Ads 1001"
        assert d["ad_account_id"] == "987654321012"

        # Delete
        db.delete(fetched)
        db.commit()
        assert db.query(AdAccountHistory).filter(AdAccountHistory.ad_account_name == "Nova Ads 1001").first() is None
    finally:
        db.close()


def test_automation_run_state_persistence():
    """Test updating and querying the singleton AutomationRunState."""
    db = SessionLocal()
    try:
        state_record = db.query(AutomationRunState).filter(AutomationRunState.id == 1).first()
        if not state_record:
            state_record = AutomationRunState(id=1, current_state="IDLE")
            db.add(state_record)

        state_record.current_state = "OPEN_SETTINGS"
        state_record.step_detail = "Testing settings step"
        db.commit()

        re_fetched = db.query(AutomationRunState).filter(AutomationRunState.id == 1).first()
        assert re_fetched.current_state == "OPEN_SETTINGS"
        assert re_fetched.step_detail == "Testing settings step"
    finally:
        db.close()
