"""Unit tests for duplicate creation prevention and recovery verification."""
import pytest
from utils.names import is_name_available
from database.db import init_db, SessionLocal
from database.models import AdAccountHistory, GeneratedNameHistory


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    db = SessionLocal()
    try:
        db.query(AdAccountHistory).filter(AdAccountHistory.ad_account_name == "Boost Ads 5194").delete()
        db.commit()
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.query(AdAccountHistory).filter(AdAccountHistory.ad_account_name == "Boost Ads 5194").delete()
        db.commit()
    finally:
        db.close()


def test_duplicate_prevention_against_existing_accounts():
    """Verify that an existing ad account name in history blocks duplicate generation."""
    db = SessionLocal()
    try:
        # Insert existing ad account
        existing_name = "Boost Ads 5194"
        account = AdAccountHistory(
            instagram_username="my_instagram",
            ad_account_name=existing_name,
            ad_account_id="555444333222",
            status="SUCCESS",
        )
        db.add(account)
        db.commit()

        # is_name_available must return False
        assert not is_name_available(existing_name)

        # Different name is available
        assert is_name_available("Boost Ads 9991")
    finally:
        db.close()


def test_duplicate_prevention_against_page_names():
    """Verify that names scraped from the live Meta page block duplicate generation."""
    page_names = {"Apex Ads 1111", "Prime Ads 2222", "Matrix Ads 3333"}
    
    assert not is_name_available("Apex Ads 1111", existing_names_on_page=page_names)
    assert not is_name_available("prime ads 2222", existing_names_on_page=page_names) # case insensitive
    assert is_name_available("Matrix Ads 4444", existing_names_on_page=page_names)
