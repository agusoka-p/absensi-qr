"""Router kegiatan, sesi otomatis (lokasi & jadwal), pendaftaran mandiri, dan laporan kehadiran."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_roles
from app.database import as_utc, get_mongo_db, get_sql_db, utc_now
from app.models import (
    Event,
    EventParticipant,
    EventSession,
    Faculty,
    Organizer,
    Student,
    StudyProgram,
    User,
)
from app.schemas import (
    EventCreate,
    EventDetailOut,
    EventOut,
    EventReportOut,
    EventUpdate,
    ParticipantOut,
    SessionCreate,
    SessionOut,
    StudentReportRow,
    UnmarkedRow,
)
from app.services.attendance_sync import (
    clear_event_session_locations,
    finalize_session_absents,
    lazy_finalize_event_sessions,
)

router = APIRouter(tags=["Events"])


def _ensure_event_access(event: Event, user: User) -> None:
    if user.role != "admin" and event.organizer_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bukan penyelenggara kegiatan ini")


def _active_campus_student_count(sql_db: Session) -> int:
    return (
        sql_db.query(func.count(Student.user_id))
        .join(User, User.id == Student.user_id)
        .filter(User.role == "student", User.status == "active")
        .scalar()
        or 0
    )


def _participant_count(sql_db: Session, event_id: int) -> int:
    return (
        sql_db.query(func.count(EventParticipant.student_id))
        .filter(EventParticipant.event_id == event_id)
        .scalar()
        or 0
    )


def _org_name(sql_db: Session, organizer_id: int) -> str | None:
    org = sql_db.get(Organizer, organizer_id)
    return org.organization_name if org else None


def _to_event_out(
    event: Event, participant_count: int, max_participants: int, organization_name: str | None
) -> EventOut:
    return EventOut(
        id=event.id,
        title=event.title,
        description=event.description,
        organizer_id=event.organizer_id,
        organization_name=organization_name,
        status=event.status,
        participant_count=participant_count,
        max_participants=max_participants,
        created_at=as_utc(event.created_at),  # type: ignore[arg-type]
    )


def _to_session_out(event: Event, s: EventSession) -> SessionOut:
    now = utc_now()
    ci_open = as_utc(s.checkin_open_at)
    ci_close = as_utc(s.checkin_close_at)
    co_open = as_utc(s.checkout_open_at)
    co_close = as_utc(s.checkout_close_at)

    can_run = event.status == "published" and s.status == "active"
    geofence_active = s.latitude is not None and s.longitude is not None and s.radius_m is not None
    is_checkin_open = bool(can_run and geofence_active and ci_open <= now <= ci_close)
    has_checkout = co_open is not None and co_close is not None
    is_checkout_open = bool(can_run and has_checkout and co_open <= now <= co_close)

    return SessionOut(
        id=s.id,
        event_id=s.event_id,
        title=s.title,
        location_name=s.location_name,
        latitude=float(s.latitude) if s.latitude is not None else None,
        longitude=float(s.longitude) if s.longitude is not None else None,
        radius_m=s.radius_m,
        checkin_open_at=ci_open,  # type: ignore[arg-type]
        late_after=as_utc(s.late_after),  # type: ignore[arg-type]
        checkin_close_at=ci_close,  # type: ignore[arg-type]
        checkout_open_at=co_open,
        checkout_close_at=co_close,
        status=s.status,
        is_finalized=s.is_finalized,
        is_checkin_open=is_checkin_open,
        is_checkout_open=is_checkout_open,
        has_checkout=has_checkout,
        geofence_active=geofence_active,
    )


@router.get("/events", response_model=list[EventOut])
def list_events(
    status_filter: str | None = Query(default=None, alias="status"),
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(get_current_user),
) -> list[EventOut]:
    """Daftar kegiatan kampus dengan kapasitas dinamis dari total mahasiswa aktif."""
    q = sql_db.query(Event).order_by(Event.id.desc())
    if status_filter:
        q = q.filter(Event.status == status_filter)
    events = q.all()
    if not events:
        return []

    max_students = _active_campus_student_count(sql_db)
    event_ids = [e.id for e in events]
    counts = dict(
        sql_db.query(EventParticipant.event_id, func.count(EventParticipant.student_id))
        .filter(EventParticipant.event_id.in_(event_ids))
        .group_by(EventParticipant.event_id)
        .all()
    )
    org_ids = list({e.organizer_id for e in events})
    orgs = {
        o.user_id: o.organization_name
        for o in sql_db.query(Organizer).filter(Organizer.user_id.in_(org_ids)).all()
    }
    return [
        _to_event_out(e, int(counts.get(e.id, 0)), max_students, orgs.get(e.organizer_id))
        for e in events
    ]


@router.get("/events/{event_id}", response_model=EventDetailOut)
def get_event(
    event_id: int,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(get_current_user),
) -> EventDetailOut:
    """Detail kegiatan beserta daftar sesi, lokasi geofence, dan status jadwal otomatis."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    sessions = (
        sql_db.query(EventSession)
        .filter(EventSession.event_id == event_id)
        .order_by(EventSession.checkin_open_at.asc())
        .all()
    )
    base = _to_event_out(
        event,
        _participant_count(sql_db, event_id),
        _active_campus_student_count(sql_db),
        _org_name(sql_db, event.organizer_id),
    )
    return EventDetailOut(**base.model_dump(), sessions=[_to_session_out(event, s) for s in sessions])


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventCreate,
    sql_db: Session = Depends(get_sql_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> EventOut:
    """Buat kegiatan baru dengan status awal draft."""
    event = Event(
        title=payload.title.strip(),
        description=payload.description,
        organizer_id=user.id,
        status="draft",
    )
    sql_db.add(event)
    sql_db.commit()
    sql_db.refresh(event)
    return _to_event_out(event, 0, _active_campus_student_count(sql_db), _org_name(sql_db, user.id))


@router.put("/events/{event_id}", response_model=EventOut)
def update_event(
    event_id: int,
    payload: EventUpdate,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> EventOut:
    """Ubah data/status kegiatan; jika completed, finalisasi auto-absent dan hapus koordinat lokasi."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)

    if payload.title is not None:
        event.title = payload.title.strip()
    if payload.description is not None:
        event.description = payload.description
    if payload.status is not None:
        event.status = payload.status
    sql_db.commit()

    if event.status == "completed":
        sessions = (
            sql_db.query(EventSession)
            .filter(EventSession.event_id == event_id, EventSession.status == "active")
            .all()
        )
        for s in sessions:
            if not s.is_finalized:
                finalize_session_absents(sql_db, mongo_db, s)
        clear_event_session_locations(sql_db, event_id)

    sql_db.refresh(event)
    return _to_event_out(
        event,
        _participant_count(sql_db, event_id),
        _active_campus_student_count(sql_db),
        _org_name(sql_db, event.organizer_id),
    )


@router.delete("/events/{event_id}")
def delete_event(
    event_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> dict:
    """Hapus kegiatan jika belum memiliki catatan kehadiran di MongoDB."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)

    att_count = mongo_db.attendances.count_documents({"event_id": event_id}, limit=1)
    if att_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Kegiatan tidak dapat dihapus karena sudah memiliki catatan absensi di MongoDB",
        )

    sql_db.query(EventParticipant).filter(EventParticipant.event_id == event_id).delete(synchronize_session=False)
    sql_db.query(EventSession).filter(EventSession.event_id == event_id).delete(synchronize_session=False)
    sql_db.delete(event)
    sql_db.commit()
    return {"deleted": True, "event_id": event_id}


@router.post("/events/{event_id}/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    event_id: int,
    payload: SessionCreate,
    sql_db: Session = Depends(get_sql_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> SessionOut:
    """Tambah sesi absensi beserta lokasi geofence dan jadwal otomatis check-in/check-out."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)
    if event.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kegiatan sudah selesai atau dibatalkan")

    session = EventSession(
        event_id=event_id,
        title=payload.title.strip(),
        location_name=payload.location_name.strip(),
        latitude=payload.latitude,
        longitude=payload.longitude,
        radius_m=payload.radius_m,
        checkin_open_at=as_utc(payload.checkin_open_at).replace(tzinfo=None),  # type: ignore[union-attr]
        late_after=as_utc(payload.late_after).replace(tzinfo=None),  # type: ignore[union-attr]
        checkin_close_at=as_utc(payload.checkin_close_at).replace(tzinfo=None),  # type: ignore[union-attr]
        checkout_open_at=(
            as_utc(payload.checkout_open_at).replace(tzinfo=None)  # type: ignore[union-attr]
            if payload.checkout_open_at is not None
            else None
        ),
        checkout_close_at=(
            as_utc(payload.checkout_close_at).replace(tzinfo=None)  # type: ignore[union-attr]
            if payload.checkout_close_at is not None
            else None
        ),
        status="active",
        is_finalized=False,
    )
    sql_db.add(session)
    sql_db.commit()
    sql_db.refresh(session)
    return _to_session_out(event, session)


@router.patch("/sessions/{session_id}/cancel", response_model=SessionOut)
def cancel_session(
    session_id: int,
    sql_db: Session = Depends(get_sql_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> SessionOut:
    """Batalkan sesi absensi secara manual apabila acara batal dilaksanakan."""
    session = sql_db.get(EventSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesi tidak ditemukan")
    event = sql_db.get(Event, session.event_id)
    _ensure_event_access(event, user)  # type: ignore[arg-type]

    session.status = "cancelled"
    sql_db.commit()
    sql_db.refresh(session)
    return _to_session_out(event, session)  # type: ignore[arg-type]


@router.post("/events/{event_id}/participants", response_model=ParticipantOut, status_code=status.HTTP_201_CREATED)
def register_participant(
    event_id: int,
    sql_db: Session = Depends(get_sql_db),
    user: User = Depends(require_roles("student")),
) -> ParticipantOut:
    """Pendaftaran mandiri mahasiswa ke kegiatan published."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    if event.status != "published":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kegiatan belum dipublikasikan atau sudah ditutup")

    student = sql_db.get(Student, user.id)
    if student is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Profil mahasiswa belum terdaftar")

    participant = EventParticipant(event_id=event_id, student_id=user.id)
    sql_db.add(participant)
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Anda sudah terdaftar pada kegiatan ini") from exc
    sql_db.refresh(participant)
    return ParticipantOut(
        event_id=event_id,
        student_id=user.id,
        nim=student.nim,
        full_name=user.full_name,
        registered_at=as_utc(participant.registered_at),  # type: ignore[arg-type]
    )


@router.get("/events/{event_id}/report", response_model=EventReportOut)
def get_event_report(
    event_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    user: User = Depends(require_roles("organizer", "admin")),
) -> EventReportOut:
    """Rekap kehadiran kegiatan dari MongoDB + daftar belum absen (memicu lazy finalize sesi lewat)."""
    event = sql_db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kegiatan tidak ditemukan")
    _ensure_event_access(event, user)

    lazy_finalize_event_sessions(sql_db, mongo_db, event_id)

    sessions = (
        sql_db.query(EventSession)
        .filter(EventSession.event_id == event_id, EventSession.status == "active")
        .order_by(EventSession.checkin_open_at.asc())
        .all()
    )
    participants = (
        sql_db.query(Student, User, StudyProgram, Faculty)
        .join(EventParticipant, EventParticipant.student_id == Student.user_id)
        .join(User, User.id == Student.user_id)
        .join(StudyProgram, StudyProgram.id == Student.study_program_id)
        .join(Faculty, Faculty.id == StudyProgram.faculty_id)
        .filter(EventParticipant.event_id == event_id)
        .order_by(Student.nim.asc())
        .all()
    )

    att_docs = list(mongo_db.attendances.find({"event_id": event_id}))
    att_map = {(int(d["session_id"]), int(d["student_id"])): d["status"] for d in att_docs}

    total_sessions = len(sessions)
    student_rows: list[StudentReportRow] = []
    unmarked: list[UnmarkedRow] = []

    for student, u, prodi, faculty in participants:
        counts = {"present": 0, "late": 0, "excused": 0, "absent": 0}
        for s in sessions:
            st = att_map.get((s.id, student.user_id))
            if st is None:
                unmarked.append(
                    UnmarkedRow(
                        session_id=s.id,
                        session_title=s.title,
                        student_id=student.user_id,
                        nim=student.nim,
                        full_name=u.full_name,
                    )
                )
            elif st in counts:
                counts[st] += 1

        attended = counts["present"] + counts["late"] + counts["excused"]
        pct = round((attended / total_sessions) * 100.0, 2) if total_sessions > 0 else 0.0
        student_rows.append(
            StudentReportRow(
                student_id=student.user_id,
                nim=student.nim,
                full_name=u.full_name,
                faculty_code=faculty.code,
                study_program_code=prodi.code,
                semester=int(student.semester),
                present_count=counts["present"],
                late_count=counts["late"],
                excused_count=counts["excused"],
                absent_count=counts["absent"],
                attendance_percentage=pct,
            )
        )

    return EventReportOut(
        event_id=event_id,
        title=event.title,
        total_sessions=total_sessions,
        total_participants=len(participants),
        students=student_rows,
        unmarked=unmarked,
    )
