"""Router absensi QR: terbitkan QR dinamis 30 detik, check-in GPS+QR+device_hash, check-out, koreksi, log, riwayat."""

from datetime import timedelta
import hashlib
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.database import as_utc, get_mongo_db, get_sql_db, to_wita_iso, utc_now
from app.models import Event, EventParticipant, EventSession, User
from app.schemas import (
    AttendanceOut,
    CheckinQrRequest,
    ManualAttendanceUpsert,
    MyAttendanceRow,
    QrTokenOut,
    VerificationLogOut,
)
from app.services.attendance_sync import (
    build_student_snapshot,
    haversine_m,
    log_verification_attempt,
)

router = APIRouter(tags=["Attendances"])
QR_TTL_SECONDS = int(os.getenv("QR_TTL_SECONDS", "30"))


def _ensure_event_access(event: Event, user: User) -> None:
    if user.role != "admin" and event.organizer_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bukan penyelenggara kegiatan ini")


def _hash_qr(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _to_attendance_out(doc: dict) -> AttendanceOut:
    gps = doc.get("gps") or {}
    qr = doc.get("qr_verification") or {}
    corr = doc.get("manual_correction") or {}
    return AttendanceOut(
        id=str(doc["_id"]),
        session_id=int(doc["session_id"]),
        event_id=int(doc["event_id"]),
        student_id=int(doc["student_id"]),
        status=doc["status"],
        check_in_at=doc.get("check_in_at"),
        check_out_at=doc.get("check_out_at"),
        qr_token_id=qr.get("qr_token_id"),
        device_hash=qr.get("device_hash"),
        checkin_distance_m=gps.get("distance_m"),
        note=corr.get("note"),
        updated_by=corr.get("updated_by"),
    )


@router.post("/sessions/{session_id}/qr", response_model=QrTokenOut, status_code=status.HTTP_201_CREATED)
def generate_qr(
    session_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> QrTokenOut:
    """Terbitkan token QR dinamis (default 30 detik); hash SHA-256 disimpan di MongoDB qr_tokens."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    event = sql_db.get(Event, session.event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)

    now = utc_now()
    if event.status != "published" or session.status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kegiatan belum published atau sesi dibatalkan")
    if now > as_utc(session.checkin_close_at):  # type: ignore[operator]
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jadwal check-in sesi sudah berakhir")

    raw_token = secrets.token_urlsafe(24)
    expires_at = now + timedelta(seconds=QR_TTL_SECONDS)
    res = mongo_db.qr_tokens.insert_one(
        {
            "session_id": int(session_id),
            "event_id": int(event.id),
            "token_hash": _hash_qr(raw_token),
            "issued_by": int(user.id),
            "expires_at": expires_at,
            "created_at": now,
        }
    )
    return QrTokenOut(
        id=str(res.inserted_id),
        session_id=session_id,
        event_id=event.id,
        qr_token=raw_token,
        expires_at=expires_at,
        ttl_seconds=QR_TTL_SECONDS,
    )


@router.post("/sessions/{session_id}/checkin", response_model=AttendanceOut, status_code=status.HTTP_201_CREATED)
def checkin(
    session_id: int,
    payload: CheckinQrRequest,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("student")),
) -> AttendanceOut:
    """Check-in mahasiswa di lokasi acara: validasi jadwal, geofence GPS, token QR, dan anti-titip device_hash."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    event = sql_db.get(Event, session.event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")

    dev_hash = payload.device_hash.strip()

    participant = (
        sql_db.query(EventParticipant)
        .filter(EventParticipant.event_id == event.id, EventParticipant.student_id == user.id)
        .first()
    )
    if participant is None:
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_not_participant",
            device_hash=dev_hash,
            reason="Mahasiswa belum terdaftar sebagai peserta kegiatan",
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Anda belum terdaftar sebagai peserta kegiatan ini")

    now = utc_now()
    geofence_ready = session.latitude is not None and session.longitude is not None and session.radius_m is not None
    in_window = as_utc(session.checkin_open_at) <= now <= as_utc(session.checkin_close_at)  # type: ignore[operator]
    if event.status != "published" or session.status != "active" or not geofence_ready or not in_window:
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_session_closed",
            device_hash=dev_hash,
            reason="Sesi belum dibuka, sudah tutup, atau kegiatan selesai",
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sesi check-in belum dibuka atau sudah ditutup")

    if mongo_db.attendances.find_one({"session_id": session_id, "student_id": user.id}) is not None:
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_duplicate",
            device_hash=dev_hash,
            reason="Mahasiswa sudah tercatat pada sesi ini",
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Anda sudah melakukan absensi pada sesi ini")

    distance_m = haversine_m(payload.latitude, payload.longitude, float(session.latitude), float(session.longitude))
    if distance_m > int(session.radius_m):  # type: ignore[arg-type]
        reason = f"Jarak {distance_m} m melebihi batas radius {session.radius_m} m"
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_out_of_radius",
            gps_distance_m=distance_m,
            device_hash=dev_hash,
            reason=reason,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    qr_doc = mongo_db.qr_tokens.find_one(
        {"session_id": session_id, "token_hash": _hash_qr(payload.qr_token.strip())}
    )
    if qr_doc is None:
        reason = "Token QR tidak valid untuk sesi ini"
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_invalid_qr",
            gps_distance_m=distance_m,
            device_hash=dev_hash,
            reason=reason,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    if as_utc(qr_doc["expires_at"]) < now:  # type: ignore[operator]
        reason = "Token QR sudah kedaluwarsa"
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_expired_qr",
            gps_distance_m=distance_m,
            device_hash=dev_hash,
            reason=reason,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    snapshot = build_student_snapshot(sql_db, user.id)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Profil akademik mahasiswa tidak ditemukan")

    att_status = "present" if now <= as_utc(session.late_after) else "late"  # type: ignore[operator]
    doc = {
        "session_id": int(session_id),
        "event_id": int(event.id),
        "student_id": int(user.id),
        "student_snapshot": snapshot,
        "status": att_status,
        "check_in_at": now,
        "check_out_at": None,
        "gps": {
            "point": {"type": "Point", "coordinates": [float(payload.longitude), float(payload.latitude)]},
            "distance_m": distance_m,
        },
        "qr_verification": {
            "qr_token_id": str(qr_doc["_id"]),
            "device_hash": dev_hash,
            "verified_at": now,
        },
        "manual_correction": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = mongo_db.attendances.insert_one(doc)
        doc["_id"] = res.inserted_id
    except DuplicateKeyError as exc:
        err_msg = str(exc)
        if "uq_att_session_device" in err_msg:
            reason = "Perangkat ini sudah digunakan mahasiswa lain pada sesi ini (anti-titip)"
            log_verification_attempt(
                mongo_db,
                session_id=session_id,
                event_id=event.id,
                student_id=user.id,
                attempt_result="rejected_device_used",
                gps_distance_m=distance_m,
                device_hash=dev_hash,
                reason=reason,
            )
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason) from exc
        log_verification_attempt(
            mongo_db,
            session_id=session_id,
            event_id=event.id,
            student_id=user.id,
            attempt_result="rejected_duplicate",
            gps_distance_m=distance_m,
            device_hash=dev_hash,
            reason="Duplikat catatan absensi pada sesi ini",
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Anda sudah tercatat hadir pada sesi ini") from exc

    log_verification_attempt(
        mongo_db,
        session_id=session_id,
        event_id=event.id,
        student_id=user.id,
        attempt_result="accepted",
        gps_distance_m=distance_m,
        device_hash=dev_hash,
        reason=None,
    )
    return _to_attendance_out(doc)


@router.patch("/sessions/{session_id}/checkout", response_model=AttendanceOut)
def checkout(
    session_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("student")),
) -> AttendanceOut:
    """Check-out otomatis ketika waktu server memasuki jendela checkout_open_at..checkout_close_at."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    if session.checkout_open_at is None or session.checkout_close_at is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sesi ini tidak memerlukan check-out")

    event = sql_db.get(Event, session.event_id)
    now = utc_now()
    in_window = as_utc(session.checkout_open_at) <= now <= as_utc(session.checkout_close_at)  # type: ignore[operator]
    if event is None or event.status != "published" or session.status != "active" or not in_window:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jendela check-out belum dibuka atau sudah ditutup")

    att = mongo_db.attendances.find_one({"session_id": session_id, "student_id": user.id})
    if att is None or att.get("check_in_at") is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Anda belum melakukan check-in pada sesi ini")
    if att.get("check_out_at") is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Anda sudah melakukan check-out pada sesi ini")

    updated = mongo_db.attendances.find_one_and_update(
        {"_id": att["_id"]},
        {"$set": {"check_out_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return _to_attendance_out(updated)  # type: ignore[arg-type]


@router.put("/sessions/{session_id}/attendances/{student_id}", response_model=AttendanceOut)
def upsert_manual_attendance(
    session_id: int,
    student_id: int,
    payload: ManualAttendanceUpsert,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> AttendanceOut:
    """Koreksi manual / upsert status kehadiran mahasiswa (bisa sebelum atau sesudah sesi selesai)."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    event = sql_db.get(Event, session.event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)

    participant = (
        sql_db.query(EventParticipant)
        .filter(EventParticipant.event_id == event.id, EventParticipant.student_id == student_id)
        .first()
    )
    if participant is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mahasiswa belum terdaftar sebagai peserta pada kegiatan ini",
        )

    snapshot = build_student_snapshot(sql_db, student_id)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profil mahasiswa tidak ditemukan")

    now = utc_now()
    note_text = (payload.note or "").strip() or f"Koreksi manual status {payload.status}"
    updated = mongo_db.attendances.find_one_and_update(
        {"session_id": session_id, "student_id": student_id},
        {
            "$set": {
                "status": payload.status,
                "manual_correction": {
                    "note": note_text,
                    "updated_by": int(user.id),
                    "updated_at": now,
                },
                "updated_at": now,
            },
            "$setOnInsert": {
                "session_id": int(session_id),
                "event_id": int(event.id),
                "student_id": int(student_id),
                "student_snapshot": snapshot,
                "check_in_at": None,
                "check_out_at": None,
                "gps": None,
                "qr_verification": None,
                "created_at": now,
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _to_attendance_out(updated)  # type: ignore[arg-type]


@router.get("/sessions/{session_id}/logs", response_model=list[VerificationLogOut])
def get_session_logs(
    session_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> list[VerificationLogOut]:
    """Daftar log percobaan verifikasi check-in (berhasil/gagal) dari MongoDB."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    event = sql_db.get(Event, session.event_id)
    _ensure_event_access(event, user)  # type: ignore[arg-type]

    docs = mongo_db.verification_logs.find({"session_id": session_id}).sort("created_at", -1).limit(200)
    return [
        VerificationLogOut(
            id=str(d["_id"]),
            session_id=int(d["session_id"]),
            event_id=int(d["event_id"]),
            student_id=int(d["student_id"]),
            attempt_result=d["attempt_result"],
            gps_distance_m=d.get("gps_distance_m"),
            device_hash=d.get("device_hash"),
            reason=d.get("reason"),
            created_at=d["created_at"],
        )
        for d in docs
    ]


@router.get("/me/attendances", response_model=list[MyAttendanceRow])
def my_attendances(
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("student")),
) -> list[MyAttendanceRow]:
    """Riwayat kehadiran pribadi mahasiswa dari MongoDB dengan waktu zona WITA."""
    docs = list(mongo_db.attendances.find({"student_id": user.id}).sort("created_at", -1))
    if not docs:
        return []

    event_ids = list({int(d["event_id"]) for d in docs})
    session_ids = list({int(d["session_id"]) for d in docs})
    events_map = {e.id: e.title for e in sql_db.query(Event).filter(Event.id.in_(event_ids)).all()}
    sessions_map = {s.id: s.title for s in sql_db.query(EventSession).filter(EventSession.id.in_(session_ids)).all()}

    rows: list[MyAttendanceRow] = []
    for d in docs:
        gps = d.get("gps") or {}
        qr = d.get("qr_verification") or {}
        corr = d.get("manual_correction") or {}
        rows.append(
            MyAttendanceRow(
                attendance_id=str(d["_id"]),
                event_id=int(d["event_id"]),
                event_title=events_map.get(int(d["event_id"]), f"Event #{d['event_id']}"),
                session_id=int(d["session_id"]),
                session_title=sessions_map.get(int(d["session_id"]), f"Sesi #{d['session_id']}"),
                status=d["status"],
                check_in_wita=to_wita_iso(d.get("check_in_at")),
                check_out_wita=to_wita_iso(d.get("check_out_at")),
                device_hash=qr.get("device_hash"),
                checkin_distance_m=gps.get("distance_m"),
                note=corr.get("note"),
            )
        )
    return rows
