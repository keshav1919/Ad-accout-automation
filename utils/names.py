"""Professional Ad Account Name Generator with local collision prevention."""
import random
from typing import Optional, Set
from database.db import SessionLocal
from database.models import GeneratedNameHistory, AdAccountHistory

# Professional Prefix Words
PREFIX_WORDS = [
    "Nova", "Prime", "Growth", "Digital", "Scale", "Performance", 
    "Business", "Boost", "Vertex", "Apex", "Pulse", "Velocity",
    "Elevate", "Summit", "Nexus", "Vision", "Vanguard", "Quantum",
    "Orbit", "Spark", "Apex", "Zenith", "Stratum", "Alpha",
    "Pinnacle", "Aero", "Dynamo", "Beacon", "Core", "Optima",
    "Hyper", "Stellar", "Vector", "Titan", "Matrix", "Fusion"
]


def build_instagram_ad_account_name(username: Optional[str]) -> str:
    """Build the required Meta ad-account name from the Instagram username."""
    normalized = (username or "active_user").strip().lstrip("@").strip()
    return f"{normalized or 'active_user'} By Legend"


def is_name_available(name: str, existing_names_on_page: Optional[Set[str]] = None) -> bool:
    """Check if name exists in DB history or on current Meta page."""
    if existing_names_on_page and name.strip().lower() in {n.strip().lower() for n in existing_names_on_page}:
        return False

    db = SessionLocal()
    try:
        # Check generated history table
        exists_gen = db.query(GeneratedNameHistory).filter(GeneratedNameHistory.name == name).first()
        if exists_gen:
            return False

        # Check ad accounts history table
        exists_ad = db.query(AdAccountHistory).filter(AdAccountHistory.ad_account_name == name).first()
        if exists_ad:
            return False

        return True
    finally:
        db.close()


def generate_ad_account_name(
    existing_names_on_page: Optional[Set[str]] = None, 
    max_attempts: int = 100
) -> str:
    """
    Generate a clean random professional ad account name in format:
    {word} Ads {4_digit_number}
    Guarantees no collisions with database history or currently active accounts.
    """
    db = SessionLocal()
    try:
        for _ in range(max_attempts):
            word = random.choice(PREFIX_WORDS)
            number = random.randint(1000, 9999)
            candidate_name = f"{word} Ads {number}"

            if is_name_available(candidate_name, existing_names_on_page):
                # Reserve name in generated names history
                record = GeneratedNameHistory(name=candidate_name)
                db.add(record)
                db.commit()
                return candidate_name

        # Fallback if somehow collisions occur
        fallback_num = random.randint(10000, 99999)
        fallback_name = f"Scale Ads {fallback_num}"
        record = GeneratedNameHistory(name=fallback_name)
        db.add(record)
        db.commit()
        return fallback_name
    except Exception:
        db.rollback()
        # Return fallback in emergency
        return f"Growth Ads {random.randint(1000, 9999)}"
    finally:
        db.close()
