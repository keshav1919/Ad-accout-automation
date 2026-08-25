"""Unit tests for random name generator and uniqueness guarantee."""
import re
import pytest
from utils.names import build_instagram_ad_account_name, generate_ad_account_name, is_name_available


def test_build_instagram_ad_account_name():
    assert build_instagram_ad_account_name("goose.342345") == "goose.342345 By Legend"
    assert build_instagram_ad_account_name("@swam.325637") == "swam.325637 By Legend"
from database.db import init_db, SessionLocal
from database.models import GeneratedNameHistory, AdAccountHistory


@pytest.fixture(autouse=True)
def setup_database():
    """Ensure database tables exist and clean test names before/after each test."""
    init_db()
    db = SessionLocal()
    try:
        db.query(GeneratedNameHistory).filter(GeneratedNameHistory.name.like("Test%")).delete()
        db.query(GeneratedNameHistory).filter(GeneratedNameHistory.name == "Nova Ads 9999").delete()
        db.commit()
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.query(GeneratedNameHistory).filter(GeneratedNameHistory.name.like("Test%")).delete()
        db.query(GeneratedNameHistory).filter(GeneratedNameHistory.name == "Nova Ads 9999").delete()
        db.commit()
    finally:
        db.close()


def test_name_format():
    """Verify generated name strictly matches format: {word} Ads {4_digit_number}"""
    name = generate_ad_account_name()
    pattern = r"^[A-Z][a-z]+ Ads \d{4,5}$"
    assert re.match(pattern, name), f"Name '{name}' does not match expected format."


def test_name_collision_prevention():
    """Verify that previously used names are not regenerated."""
    db = SessionLocal()
    try:
        # Pre-seed a name in generated history
        test_name = "Nova Ads 9999"
        db.add(GeneratedNameHistory(name=test_name))
        db.commit()

        # Check availability
        assert not is_name_available(test_name)

        # Check page existing names set
        page_names = {"Prime Ads 8888", "Scale Ads 7777"}
        assert not is_name_available("Prime Ads 8888", page_names)
        assert is_name_available("Growth Ads 1234", page_names)
    finally:
        db.close()


def test_batch_uniqueness():
    """Generate 20 names and verify all are distinct."""
    names = [generate_ad_account_name() for _ in range(20)]
    assert len(names) == len(set(names)), "Generated names contain duplicates."
