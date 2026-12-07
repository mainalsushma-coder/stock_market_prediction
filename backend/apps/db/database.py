
from pathlib import Path
import os

from sqlalchemy import create_engine
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

# Find the backend directory
BASE_DIR = Path(__file__).resolve().parents[2]

# Keep local development self-contained while allowing deployments and tests to
# select a database without editing application code.
DATABASE_URL = os.getenv("STOCKIQ_DATABASE_URL", f"sqlite:///{BASE_DIR / 'stockiq.db'}")

_connect_args = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite:"):
    _connect_args = {
        "pool_pre_ping": True,
        "connect_args": {"check_same_thread": False, "timeout": 30},
    }

engine = create_engine(DATABASE_URL, **_connect_args)


if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def _configure_sqlite_connection(connection, _record):
        """Enforce declared foreign keys and wait briefly for concurrent writers."""
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

# Create session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


# Provide database sessions to FastAPI
def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
