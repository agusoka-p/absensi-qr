"""Router CRUD Master Data (fakultas, program studi, dan akun pengguna) khusus Admin."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user, hash_password, require_roles
from app.database import get_mongo_db, get_sql_db
from app.models import Faculty, Organizer, Student, StudyProgram, User
from app.schemas import (
    FacultyCreate,
    FacultyOut,
    FacultyUpdate,
    OrganizerAccountCreate,
    OrganizerProfileOut,
    StudentAccountCreate,
    StudentProfileOut,
    StudyProgramCreate,
    StudyProgramOut,
    StudyProgramUpdate,
    UserDetailOut,
    UserMasterUpdate,
)

router = APIRouter(tags=["Master Data"])


def _to_user_detail(
    user: User,
    student: Student | None = None,
    organizer: Organizer | None = None,
) -> UserDetailOut:
    return UserDetailOut(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        status=user.status,
        created_at=user.created_at,
        student_profile=(
            StudentProfileOut(
                nim=student.nim,
                study_program_id=student.study_program_id,
                semester=student.semester,
                entry_year=student.entry_year,
                phone=student.phone,
            )
            if student is not None
            else None
        ),
        organizer_profile=(
            OrganizerProfileOut(
                organization_name=organizer.organization_name,
                organization_type=organizer.organization_type,
                phone=organizer.phone,
            )
            if organizer is not None
            else None
        ),
    )


@router.get("/faculties", response_model=list[FacultyOut])
def list_faculties(
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(get_current_user),
) -> list[FacultyOut]:
    rows = sql_db.query(Faculty).order_by(Faculty.id.asc()).all()
    return [FacultyOut(id=f.id, code=f.code, name=f.name, created_at=f.created_at) for f in rows]


@router.post("/faculties", response_model=FacultyOut, status_code=status.HTTP_201_CREATED)
def create_faculty(
    payload: FacultyCreate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> FacultyOut:
    faculty = Faculty(code=payload.code.strip().upper(), name=payload.name.strip())
    sql_db.add(faculty)
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Kode atau nama fakultas sudah terdaftar") from exc
    sql_db.refresh(faculty)
    return FacultyOut(id=faculty.id, code=faculty.code, name=faculty.name, created_at=faculty.created_at)


@router.put("/faculties/{faculty_id}", response_model=FacultyOut)
def update_faculty(
    faculty_id: int,
    payload: FacultyUpdate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> FacultyOut:
    faculty = sql_db.get(Faculty, faculty_id)
    if faculty is None:
        raise HTTPException(status_code=404, detail="Fakultas tidak ditemukan")
    if payload.code is not None:
        faculty.code = payload.code.strip().upper()
    if payload.name is not None:
        faculty.name = payload.name.strip()
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Kode atau nama fakultas sudah terdaftar") from exc
    sql_db.refresh(faculty)
    return FacultyOut(id=faculty.id, code=faculty.code, name=faculty.name, created_at=faculty.created_at)


@router.delete("/faculties/{faculty_id}")
def delete_faculty(
    faculty_id: int,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> dict:
    faculty = sql_db.get(Faculty, faculty_id)
    if faculty is None:
        raise HTTPException(status_code=404, detail="Fakultas tidak ditemukan")
    sql_db.delete(faculty)
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Fakultas masih dipakai oleh program studi") from exc
    return {"deleted_faculty_id": faculty_id, "status": "deleted"}


@router.get("/study-programs", response_model=list[StudyProgramOut])
def list_study_programs(
    faculty_id: int | None = Query(default=None),
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(get_current_user),
) -> list[StudyProgramOut]:
    query = sql_db.query(StudyProgram, Faculty).join(Faculty, StudyProgram.faculty_id == Faculty.id)
    if faculty_id is not None:
        query = query.filter(StudyProgram.faculty_id == faculty_id)
    rows = query.order_by(StudyProgram.id.asc()).all()
    return [
        StudyProgramOut(
            id=sp.id,
            faculty_id=sp.faculty_id,
            faculty_code=fac.code,
            faculty_name=fac.name,
            code=sp.code,
            name=sp.name,
            created_at=sp.created_at,
        )
        for sp, fac in rows
    ]


@router.post("/study-programs", response_model=StudyProgramOut, status_code=status.HTTP_201_CREATED)
def create_study_program(
    payload: StudyProgramCreate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> StudyProgramOut:
    faculty = sql_db.get(Faculty, payload.faculty_id)
    if faculty is None:
        raise HTTPException(status_code=404, detail="Fakultas tidak ditemukan")
    prodi = StudyProgram(
        faculty_id=payload.faculty_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
    )
    sql_db.add(prodi)
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Kode atau nama program studi sudah terdaftar") from exc
    sql_db.refresh(prodi)
    return StudyProgramOut(
        id=prodi.id,
        faculty_id=prodi.faculty_id,
        faculty_code=faculty.code,
        faculty_name=faculty.name,
        code=prodi.code,
        name=prodi.name,
        created_at=prodi.created_at,
    )


@router.put("/study-programs/{prodi_id}", response_model=StudyProgramOut)
def update_study_program(
    prodi_id: int,
    payload: StudyProgramUpdate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> StudyProgramOut:
    prodi = sql_db.get(StudyProgram, prodi_id)
    if prodi is None:
        raise HTTPException(status_code=404, detail="Program studi tidak ditemukan")
    if payload.faculty_id is not None:
        if sql_db.get(Faculty, payload.faculty_id) is None:
            raise HTTPException(status_code=404, detail="Fakultas tidak ditemukan")
        prodi.faculty_id = payload.faculty_id
    if payload.code is not None:
        prodi.code = payload.code.strip().upper()
    if payload.name is not None:
        prodi.name = payload.name.strip()
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Kode atau nama program studi sudah terdaftar") from exc
    sql_db.refresh(prodi)
    faculty = sql_db.get(Faculty, prodi.faculty_id)
    return StudyProgramOut(
        id=prodi.id,
        faculty_id=prodi.faculty_id,
        faculty_code=faculty.code if faculty else "",
        faculty_name=faculty.name if faculty else "",
        code=prodi.code,
        name=prodi.name,
        created_at=prodi.created_at,
    )


@router.delete("/study-programs/{prodi_id}")
def delete_study_program(
    prodi_id: int,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> dict:
    prodi = sql_db.get(StudyProgram, prodi_id)
    if prodi is None:
        raise HTTPException(status_code=404, detail="Program studi tidak ditemukan")
    sql_db.delete(prodi)
    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Program studi masih dipakai oleh data mahasiswa") from exc
    return {"deleted_study_program_id": prodi_id, "status": "deleted"}


@router.get("/users", response_model=list[UserDetailOut])
def list_users(
    role: Literal["admin", "organizer", "student"] | None = Query(default=None),
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> list[UserDetailOut]:
    query = sql_db.query(User)
    if role is not None:
        query = query.filter(User.role == role)
    users = query.order_by(User.id.asc()).all()

    student_map = {s.user_id: s for s in sql_db.query(Student).all()}
    organizer_map = {o.user_id: o for o in sql_db.query(Organizer).all()}
    return [
        _to_user_detail(u, student=student_map.get(u.id), organizer=organizer_map.get(u.id))
        for u in users
    ]


@router.post("/students", response_model=UserDetailOut, status_code=status.HTTP_201_CREATED)
def create_student_account(
    payload: StudentAccountCreate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> UserDetailOut:
    if sql_db.get(StudyProgram, payload.study_program_id) is None:
        raise HTTPException(status_code=404, detail="Program studi tidak ditemukan")

    user = User(
        full_name=payload.full_name.strip(),
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
        role="student",
        status="active",
    )
    sql_db.add(user)
    try:
        sql_db.flush()
        student = Student(
            user_id=user.id,
            nim=payload.nim.strip(),
            study_program_id=payload.study_program_id,
            semester=payload.semester,
            entry_year=payload.entry_year,
            phone=payload.phone.strip() if payload.phone else None,
        )
        sql_db.add(student)
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Email atau NIM sudah terdaftar") from exc
    sql_db.refresh(user)
    sql_db.refresh(student)
    return _to_user_detail(user, student=student)


@router.post("/organizers", response_model=UserDetailOut, status_code=status.HTTP_201_CREATED)
def create_organizer_account(
    payload: OrganizerAccountCreate,
    sql_db: Session = Depends(get_sql_db),
    _: User = Depends(require_roles("admin")),
) -> UserDetailOut:
    user = User(
        full_name=payload.full_name.strip(),
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
        role="organizer",
        status="active",
    )
    sql_db.add(user)
    try:
        sql_db.flush()
        organizer = Organizer(
            user_id=user.id,
            organization_name=payload.organization_name.strip(),
            organization_type=payload.organization_type,
            phone=payload.phone.strip() if payload.phone else None,
        )
        sql_db.add(organizer)
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Email sudah terdaftar") from exc
    sql_db.refresh(user)
    sql_db.refresh(organizer)
    return _to_user_detail(user, organizer=organizer)


@router.put("/users/{user_id}", response_model=UserDetailOut)
def update_user_account(
    user_id: int,
    payload: UserMasterUpdate,
    sql_db: Session = Depends(get_sql_db),
    admin: User = Depends(require_roles("admin")),
) -> UserDetailOut:
    user = sql_db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    if user.id == admin.id and payload.status is not None and payload.status != "active":
        raise HTTPException(status_code=400, detail="Admin tidak dapat menonaktifkan akun sendiri")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.email is not None:
        user.email = payload.email.strip().lower()
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    if payload.status is not None:
        user.status = payload.status

    student = sql_db.get(Student, user.id) if user.role == "student" else None
    organizer = sql_db.get(Organizer, user.id) if user.role == "organizer" else None

    if student is not None:
        if payload.study_program_id is not None:
            if sql_db.get(StudyProgram, payload.study_program_id) is None:
                raise HTTPException(status_code=404, detail="Program studi tidak ditemukan")
            student.study_program_id = payload.study_program_id
        if payload.semester is not None:
            student.semester = payload.semester
        if payload.entry_year is not None:
            student.entry_year = payload.entry_year
        if payload.phone is not None:
            student.phone = payload.phone.strip() or None

    if organizer is not None:
        if payload.organization_name is not None:
            organizer.organization_name = payload.organization_name.strip()
        if payload.organization_type is not None:
            organizer.organization_type = payload.organization_type
        if payload.phone is not None:
            organizer.phone = payload.phone.strip() or None

    try:
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(status_code=409, detail="Email sudah dipakai pengguna lain") from exc

    sql_db.refresh(user)
    if student is not None:
        sql_db.refresh(student)
    if organizer is not None:
        sql_db.refresh(organizer)
    return _to_user_detail(user, student=student, organizer=organizer)


@router.delete("/users/{user_id}")
def delete_user_account(
    user_id: int,
    sql_db: Session = Depends(get_sql_db),
    mongo_db: Database = Depends(get_mongo_db),
    admin: User = Depends(require_roles("admin")),
) -> dict:
    user = sql_db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Admin tidak dapat menghapus akun sendiri")

    if user.role == "student" and mongo_db.attendances.count_documents({"student_id": user.id}) > 0:
        raise HTTPException(
            status_code=409,
            detail="Mahasiswa sudah memiliki catatan absensi di MongoDB sehingga tidak dapat dihapus",
        )

    student = sql_db.get(Student, user.id)
    if student is not None:
        sql_db.delete(student)
    organizer = sql_db.get(Organizer, user.id)
    if organizer is not None:
        sql_db.delete(organizer)

    role_deleted = user.role
    try:
        sql_db.flush()
        sql_db.delete(user)
        sql_db.commit()
    except IntegrityError as exc:
        sql_db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Akun masih terhubung dengan kegiatan atau kepesertaan",
        ) from exc

    return {"deleted_user_id": user_id, "role": role_deleted, "status": "deleted"}
