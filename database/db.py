"""SQLite Database Connection & Session Management."""
import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

# Resolve database URL
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_DB_PATH = DATA_DIR / "automation.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH.as_posix()}")

# Ensure sqlite connect args work cleanly with multi-threading
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


from sqlalchemy import text


def init_db():
    """Create all database tables if they do not exist, and migrate missing columns."""
    Base.metadata.create_all(bind=engine)
    # Check and add missing columns if upgrading an existing SQLite database
    try:
        with engine.connect() as conn:
            # pro_users table migrations
            res = conn.execute(text("PRAGMA table_info(pro_users)")).fetchall()
            col_names = [col[1] for col in res] if res else []
            if col_names:
                if "plan_type" not in col_names:
                    conn.execute(text("ALTER TABLE pro_users ADD COLUMN plan_type VARCHAR(50) DEFAULT 'PRO'"))
                    conn.commit()
                if "expires_at" not in col_names:
                    conn.execute(text("ALTER TABLE pro_users ADD COLUMN expires_at DATETIME"))
                    conn.commit()

            # telegram_users table migrations
            res_users = conn.execute(text("PRAGMA table_info(telegram_users)")).fetchall()
            user_col_names = [col[1] for col in res_users] if res_users else []
            if user_col_names:
                if "free_success_count" not in user_col_names:
                    conn.execute(text("ALTER TABLE telegram_users ADD COLUMN free_success_count INTEGER DEFAULT 0"))
                    conn.commit()
    except Exception:
        pass



def get_db():
    """Dependency generator for database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
