"""Skema request dan response Pydantic v2 untuk 30 endpoint RESTful API QR."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.database import as_utc


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=1, max_length=128)


class UserSummary(BaseModel):
    id: int
    full_name: str
    email: str
    role: Literal["admin", "organizer", "student"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserSummary


class EventCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = None


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = None
    status: Literal["draft", "published", "completed", "cancelled"] | None = None


class EventOut(BaseModel):
    id: int
    title: str
    description: str | None
    organizer_id: int
    organization_name: str | None = None
    status: str
    participant_count: int
    max_participants: int
    created_at: datetime


class SessionCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    location_name: str = Field(min_length=2, max_length=150)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: int = Field(ge=5, le=5000)
    checkin_open_at: datetime
    late_after: datetime
    checkin_close_at: datetime
    checkout_open_at: datetime | None = None
    checkout_close_at: datetime | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> "SessionCreate":
        ci_open = as_utc(self.checkin_open_at)
        late = as_utc(self.late_after)
        ci_close = as_utc(self.checkin_close_at)
        if not (ci_open <= late <= ci_close and ci_open < ci_close):
            raise ValueError("Urutan jadwal wajib: checkin_open_at <= late_after <= checkin_close_at dan open < close")

        if (self.checkout_open_at is None) != (self.checkout_close_at is None):
            raise ValueError("checkout_open_at dan checkout_close_at harus diisi berpasangan atau kosong keduanya")

        if self.checkout_open_at is not None and self.checkout_close_at is not None:
            co_open = as_utc(self.checkout_open_at)
            co_close = as_utc(self.checkout_close_at)
            if not (ci_close <= co_open < co_close):
                raise ValueError("Jadwal check-out wajib: checkin_close_at <= checkout_open_at < checkout_close_at")
        return self


class SessionOut(BaseModel):
    id: int
    event_id: int
    title: str
    location_name: str
    latitude: float | None
    longitude: float | None
    radius_m: int | None
    checkin_open_at: datetime
    late_after: datetime
    checkin_close_at: datetime
    checkout_open_at: datetime | None
    checkout_close_at: datetime | None
    status: str
    is_finalized: bool
    is_checkin_open: bool
    is_checkout_open: bool
    has_checkout: bool
    geofence_active: bool


class EventDetailOut(EventOut):
    sessions: list[SessionOut]


class ParticipantOut(BaseModel):
    event_id: int
    student_id: int
    nim: str
    full_name: str
    registered_at: datetime


class QrTokenOut(BaseModel):
    id: str
    session_id: int
    event_id: int
    qr_token: str
    expires_at: datetime
    ttl_seconds: int


class CheckinQrRequest(BaseModel):
    qr_token: str = Field(min_length=8, max_length=128)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    device_hash: str = Field(min_length=8, max_length=64)


class AttendanceOut(BaseModel):
    id: str
    session_id: int
    event_id: int
    student_id: int
    status: str
    check_in_at: datetime | None
    check_out_at: datetime | None
    qr_token_id: str | None = None
    device_hash: str | None = None
    checkin_distance_m: float | None = None
    note: str | None = None


class FacultyCreate(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=3, max_length=150)


class FacultyUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=20)
    name: str | None = Field(default=None, min_length=3, max_length=150)


class FacultyOut(BaseModel):
    id: int
    code: str
    name: str
    created_at: datetime


class StudyProgramCreate(BaseModel):
    faculty_id: int = Field(ge=1)
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=3, max_length=150)


class StudyProgramUpdate(BaseModel):
    faculty_id: int | None = Field(default=None, ge=1)
    code: str | None = Field(default=None, min_length=2, max_length=20)
    name: str | None = Field(default=None, min_length=3, max_length=150)


class StudyProgramOut(BaseModel):
    id: int
    faculty_id: int
    faculty_code: str
    faculty_name: str
    code: str
    name: str
    created_at: datetime


class StudentProfileOut(BaseModel):
    nim: str
    study_program_id: int
    semester: int
    entry_year: int
    phone: str | None


class OrganizerProfileOut(BaseModel):
    organization_name: str
    organization_type: str
    phone: str | None


class UserDetailOut(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    status: str
    created_at: datetime
    student_profile: StudentProfileOut | None = None
    organizer_profile: OrganizerProfileOut | None = None


class StudentAccountCreate(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=6, max_length=128)
    nim: str = Field(min_length=4, max_length=30)
    study_program_id: int = Field(ge=1)
    semester: int = Field(ge=1, le=14)
    entry_year: int = Field(ge=2000, le=2100)
    phone: str | None = Field(default=None, max_length=20)


class OrganizerAccountCreate(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=6, max_length=128)
    organization_name: str = Field(min_length=2, max_length=150)
    organization_type: Literal["bem", "hmj", "ukm", "fakultas", "kampus", "lainnya"]
    phone: str | None = Field(default=None, max_length=20)


class UserMasterUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=3, max_length=150)
    email: str | None = Field(default=None, min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    status: Literal["active", "inactive", "suspended"] | None = None
    study_program_id: int | None = Field(default=None, ge=1)
    semester: int | None = Field(default=None, ge=1, le=14)
    entry_year: int | None = Field(default=None, ge=2000, le=2100)
    organization_name: str | None = Field(default=None, min_length=2, max_length=150)
    organization_type: Literal["bem", "hmj", "ukm", "fakultas", "kampus", "lainnya"] | None = None
    phone: str | None = Field(default=None, max_length=20)
    updated_by: int | None = None


class ManualAttendanceUpsert(BaseModel):
    status: Literal["present", "late", "excused", "absent"]
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_excused_note(self) -> "ManualAttendanceUpsert":
        if self.status == "excused" and (self.note is None or not self.note.strip()):
            raise ValueError("Status excused wajib disertai alasan pada field note")
        return self


class VerificationLogOut(BaseModel):
    id: str
    session_id: int
    event_id: int
    student_id: int
    attempt_result: str
    gps_distance_m: float | None = None
    device_hash: str | None = None
    reason: str | None = None
    created_at: datetime


class StudentReportRow(BaseModel):
    student_id: int
    nim: str
    full_name: str
    faculty_code: str
    study_program_code: str
    semester: int
    present_count: int
    late_count: int
    excused_count: int
    absent_count: int
    attendance_percentage: float


class UnmarkedRow(BaseModel):
    session_id: int
    session_title: str
    student_id: int
    nim: str
    full_name: str


class EventReportOut(BaseModel):
    event_id: int
    title: str
    total_sessions: int
    total_participants: int
    students: list[StudentReportRow]
    unmarked: list[UnmarkedRow]


class MyAttendanceRow(BaseModel):
    attendance_id: str
    event_id: int
    event_title: str
    session_id: int
    session_title: str
    status: str
    check_in_wita: str | None
    check_out_wita: str | None
    device_hash: str | None = None
    checkin_distance_m: float | None = None
    note: str | None = None


class FacultyCreate(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=3, max_length=150)


class FacultyUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=20)
    name: str | None = Field(default=None, min_length=3, max_length=150)


class FacultyOut(BaseModel):
    id: int
    code: str
    name: str
    created_at: datetime


class StudyProgramCreate(BaseModel):
    faculty_id: int = Field(ge=1)
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=3, max_length=150)


class StudyProgramUpdate(BaseModel):
    faculty_id: int | None = Field(default=None, ge=1)
    code: str | None = Field(default=None, min_length=2, max_length=20)
    name: str | None = Field(default=None, min_length=3, max_length=150)


class StudyProgramOut(BaseModel):
    id: int
    faculty_id: int
    faculty_code: str
    faculty_name: str
    code: str
    name: str
    created_at: datetime


class StudentProfileOut(BaseModel):
    nim: str
    study_program_id: int
    semester: int
    entry_year: int
    phone: str | None


class OrganizerProfileOut(BaseModel):
    organization_name: str
    organization_type: str
    phone: str | None


class UserDetailOut(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    status: str
    created_at: datetime
    student_profile: StudentProfileOut | None = None
    organizer_profile: OrganizerProfileOut | None = None


class StudentAccountCreate(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=6, max_length=128)
    nim: str = Field(min_length=4, max_length=30)
    study_program_id: int = Field(ge=1)
    semester: int = Field(ge=1, le=14)
    entry_year: int = Field(ge=2000, le=2100)
    phone: str | None = Field(default=None, max_length=20)


class OrganizerAccountCreate(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=6, max_length=128)
    organization_name: str = Field(min_length=2, max_length=150)
    organization_type: Literal["bem", "hmj", "ukm", "fakultas", "kampus", "lainnya"]
    phone: str | None = Field(default=None, max_length=20)


class UserMasterUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=3, max_length=150)
    email: str | None = Field(default=None, min_length=5, max_length=150, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    status: Literal["active", "inactive", "suspended"] | None = None
    study_program_id: int | None = Field(default=None, ge=1)
    semester: int | None = Field(default=None, ge=1, le=14)
    entry_year: int | None = Field(default=None, ge=2000, le=2100)
    organization_name: str | None = Field(default=None, min_length=2, max_length=150)
    organization_type: Literal["bem", "hmj", "ukm", "fakultas", "kampus", "lainnya"] | None = None
    phone: str | None = Field(default=None, max_length=20)
