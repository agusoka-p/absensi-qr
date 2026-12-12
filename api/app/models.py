"""Model ORM SQLAlchemy 2.0 untuk 8 tabel MySQL (db_absenqr_sql)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(Enum("admin", "organizer", "student"), nullable=False)
    status: Mapped[str] = mapped_column(Enum("active", "inactive", "suspended"), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Faculty(Base):
    __tablename__ = "faculties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class StudyProgram(Base):
    __tablename__ = "study_programs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculties.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Student(Base):
    __tablename__ = "students"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    nim: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    study_program_id: Mapped[int] = mapped_column(ForeignKey("study_programs.id"), nullable=False)
    semester: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    entry_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Organizer(Base):
    __tablename__ = "organizers"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    organization_name: Mapped[str] = mapped_column(String(150), nullable=False)
    organization_type: Mapped[str] = mapped_column(
        Enum("bem", "hmj", "ukm", "fakultas", "kampus", "lainnya"), nullable=False
    )
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("draft", "published", "completed", "cancelled"), nullable=False, default="draft"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EventSession(Base):
    __tablename__ = "event_sessions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    location_name: Mapped[str] = mapped_column(String(150), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    radius_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checkin_open_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False)
    late_after: Mapped[datetime] = mapped_column(DateTime(3), nullable=False)
    checkin_close_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False)
    checkout_open_at: Mapped[datetime | None] = mapped_column(DateTime(3), nullable=True)
    checkout_close_at: Mapped[datetime | None] = mapped_column(DateTime(3), nullable=True)
    status: Mapped[str] = mapped_column(Enum("active", "cancelled"), nullable=False, default="active")
    is_finalized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(3), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EventParticipant(Base):
    __tablename__ = "event_participants"

    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime(3), nullable=False, server_default=func.now())
