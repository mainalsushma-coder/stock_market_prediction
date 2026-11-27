
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Find the backend directory
BASE_DIR = Path(__file__).resolve().parents[2]

# Database file location
DATABASE_URL = f"sqlite:///{BASE_DIR / 'stockiq.db'}"

# Create database engine
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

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
