"""Koneksi SQLAlchemy (MySQL UTC) dan PyMongo (MongoDB UTC) untuk layanan polyglot QR."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.database import Database
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://root@127.0.0.1:3306/db_absenqr_sql?charset=utf8mb4",
)
MONGO_URI = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "db_absenqr_nosql")
WITA_TZ = timezone(timedelta(hours=8))

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"init_command": "SET time_zone = '+00:00'"},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

mongo_client = MongoClient(MONGO_URI, tz_aware=True, serverSelectionTimeoutMS=3000)
mongo_database = mongo_client[MONGO_DB_NAME]


class Base(DeclarativeBase):
    """Base class ORM SQLAlchemy."""


def utc_now() -> datetime:
    """Waktu server saat ini (aware UTC) dengan presisi milidetik."""
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def as_utc(dt: datetime | None) -> datetime | None:
    """Pastikan datetime bertipe aware UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def to_wita_iso(dt: datetime | None) -> str | None:
    """Konversi datetime UTC ke string ISO-8601 zona WITA (Asia/Makassar)."""
    utc_dt = as_utc(dt)
    return utc_dt.astimezone(WITA_TZ).isoformat() if utc_dt is not None else None


def get_sql_db() -> Generator[Session, None, None]:
    """Dependency sesi MySQL per request HTTP."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_mongo_db() -> Database:
    """Dependency database MongoDB."""
    return mongo_database
