"""Helper sinkronisasi MySQL <-> MongoDB: Haversine, snapshot, auto-absent, pembersihan lokasi, dan log."""

from datetime import datetime
from math import asin, cos, radians, sin, sqrt

from pymongo.database import Database
from pymongo.errors import BulkWriteError
from sqlalchemy.orm import Session

from app.database import as_utc, utc_now
from app.models import EventParticipant, EventSession, Faculty, Student, StudyProgram, User


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Hitung jarak dua koordinat geografis dalam meter."""
    r = 6_371_000.0
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return round(2 * r * asin(sqrt(a)), 2)


def session_end_time(s: EventSession) -> datetime:
    """Batas waktu akhir efektif sebuah sesi (checkout_close_at jika ada, else checkin_close_at)."""
    return as_utc(s.checkout_close_at or s.checkin_close_at)  # type: ignore[return-value]


def build_student_snapshot(sql_db: Session, student_id: int) -> dict | None:
    """Ambil snapshot identitas akademik mahasiswa dari MySQL untuk disimpan ke MongoDB."""
    row = (
        sql_db.query(Student, User, StudyProgram, Faculty)
        .join(User, User.id == Student.user_id)
        .join(StudyProgram, StudyProgram.id == Student.study_program_id)
        .join(Faculty, Faculty.id == StudyProgram.faculty_id)
        .filter(Student.user_id == student_id)
        .first()
    )
    if row is None:
        return None
    student, user, prodi, faculty = row
    return {
        "nim": student.nim,
        "full_name": user.full_name,
        "study_program_code": prodi.code,
        "faculty_code": faculty.code,
        "semester": int(student.semester),
    }


def log_verification_attempt(
    mongo_db: Database,
    *,
    session_id: int,
    event_id: int,
    student_id: int,
    attempt_result: str,
    gps_distance_m: float | None = None,
    device_hash: str | None = None,
    reason: str | None = None,
) -> None:
    """Catat setiap percobaan check-in ke collection verification_logs di MongoDB."""
    mongo_db.verification_logs.insert_one(
        {
            "session_id": int(session_id),
            "event_id": int(event_id),
            "student_id": int(student_id),
            "attempt_result": attempt_result,
            "gps_distance_m": round(float(gps_distance_m), 2) if gps_distance_m is not None else None,
            "device_hash": device_hash,
            "reason": reason,
            "created_at": utc_now(),
        }
    )


def finalize_session_absents(sql_db: Session, mongo_db: Database, session: EventSession) -> int:
    """Isi status absent secara idempoten untuk peserta terdaftar yang belum punya catatan di sesi."""
    if session.is_finalized:
        return 0

    rows = (
        sql_db.query(Student, User, StudyProgram, Faculty)
        .join(EventParticipant, EventParticipant.student_id == Student.user_id)
        .join(User, User.id == Student.user_id)
        .join(StudyProgram, StudyProgram.id == Student.study_program_id)
        .join(Faculty, Faculty.id == StudyProgram.faculty_id)
        .filter(EventParticipant.event_id == session.event_id)
        .all()
    )

    inserted = 0
    if rows:
        now = utc_now()
        docs = [
            {
                "session_id": int(session.id),
                "event_id": int(session.event_id),
                "student_id": int(student.user_id),
                "student_snapshot": {
                    "nim": student.nim,
                    "full_name": user.full_name,
                    "study_program_code": prodi.code,
                    "faculty_code": faculty.code,
                    "semester": int(student.semester),
                },
                "status": "absent",
                "check_in_at": None,
                "check_out_at": None,
                "gps": None,
                "qr_verification": None,
                "manual_correction": None,
                "created_at": now,
                "updated_at": now,
            }
            for student, user, prodi, faculty in rows
        ]
        try:
            res = mongo_db.attendances.insert_many(docs, ordered=False)
            inserted = len(res.inserted_ids)
        except BulkWriteError as exc:
            write_errors = exc.details.get("writeErrors", [])
            non_dup = [err for err in write_errors if err.get("code") != 11000]
            if non_dup:
                raise
            inserted = int(exc.details.get("nInserted", 0))

    session.is_finalized = True
    sql_db.commit()
    return inserted


def lazy_finalize_event_sessions(sql_db: Session, mongo_db: Database, event_id: int) -> None:
    """Finalisasi otomatis seluruh sesi aktif yang sudah melewati batas waktu akhirnya."""
    now = utc_now()
    sessions = (
        sql_db.query(EventSession)
        .filter(
            EventSession.event_id == event_id,
            EventSession.status == "active",
            EventSession.is_finalized.is_(False),
        )
        .all()
    )
    for s in sessions:
        if session_end_time(s) <= now:
            finalize_session_absents(sql_db, mongo_db, s)


def clear_event_session_locations(sql_db: Session, event_id: int) -> None:
    """Hapus titik koordinat geofence (NULL) ketika event dinyatakan selesai."""
    sessions = sql_db.query(EventSession).filter(EventSession.event_id == event_id).all()
    for s in sessions:
        s.latitude = None
        s.longitude = None
        s.radius_m = None
    sql_db.commit()
