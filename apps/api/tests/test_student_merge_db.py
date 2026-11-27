"""Talabalarni birlashtirish — HAQIQIY PostgreSQL'da to'liq oqim (2026-11-27).

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi —
hech qachon ishlab turgan baza emas!), aks holda o'tkazib yuboriladi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55432/t
    pytest tests/test_student_merge_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from app.models.academic import AcademicYear
from app.models.access_restriction import AccessRestriction
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.audit_log import AuditLog
from app.models.email_verification import EmailVerificationCode
from app.models.enums import (
    AssignmentStatus,
    NotificationType,
    ObjectKind,
    RestrictionMode,
    RestrictionTarget,
    Semester,
    UserRole,
)
from app.models.inquiry import Inquiry, InquiryMessage
from app.models.notification import Notification
from app.models.practice_application import PracticeApplication
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.refresh_token import RefreshToken
from app.models.student import Student
from app.models.student_daily_hours import StudentDailyHours
from app.models.user import User
from app.services import student_merge as svc
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


def _user(last: str, first: str, middle: str | None, **kw: Any) -> User:
    return User(
        username=f"u{uuid4().hex[:12]}",
        password_hash="x",
        role=UserRole.STUDENT,
        last_name=last,
        first_name=first,
        middle_name=middle,
        **kw,
    )


async def _student(db: AsyncSession, user: User) -> Student:
    db.add(user)
    await db.flush()
    s = Student(user_id=user.id, hemis_id=uuid4().hex[:12])
    db.add(s)
    await db.flush()
    return s


_AREA: dict[str, UUID] = {}


async def _base(db: AsyncSession) -> tuple[PracticeType, PracticeType, AcademicYear]:
    tag = uuid4().hex[:6]
    pt1 = PracticeType(
        code=f"P1{tag}",
        name=f"Pedagogik {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=10,
    )
    pt2 = PracticeType(
        code=f"P2{tag}", name=f"Dala {tag}", object_kind=ObjectKind.ANY, min_weeks=1, max_weeks=10
    )
    year = AcademicYear(name=f"Y{tag}", start_date=date(2026, 9, 1), end_date=date(2027, 6, 30))
    area = Area(name=f"Hudud {tag}", region="Toshkent")
    db.add_all([pt1, pt2, year, area])
    await db.flush()
    _AREA["id"] = area.id
    return pt1, pt2, year


def _asn(
    student: Student, pt: PracticeType, year: AcademicYear, st: AssignmentStatus
) -> PracticeAssignment:
    return PracticeAssignment(
        student_id=student.id,
        practice_type_id=pt.id,
        academic_year_id=year.id,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 10, 30),
        semester=Semester.FALL,
        status=st,
        area_id=_AREA["id"],
    )


async def _count(db: AsyncSession, col: Any, value: UUID) -> int:
    return int((await db.execute(select(func.count()).where(col == value))).scalar_one())


async def test_toliq_birlashtirish(db: AsyncSession) -> None:
    tag = uuid4().hex[:8]
    pt1, pt2, year = await _base(db)
    pu = _user(f"Valiyev{tag}", "Ali", "Olim o'g'li")
    su = _user(
        f"VALIYEV{tag}",
        "ali",
        "Olim  oʻgʻli",
        email=f"ali{tag}@mail.uz",
        is_email_verified=True,
        email_verified_at=datetime.now(UTC),
        phone="+998901234567",
        avatar_url=f"/api/v1/uploads/file/uploads/u/{tag}/a.jpg",
        device_id=f"dev{tag}",
    )
    p = await _student(db, pu)
    s = await _student(db, su)
    other = await _student(db, _user(f"Valiyev{tag}", "Ali", "Salim o'g'li"))  # boshqa odam

    a1 = _asn(p, pt1, year, AssignmentStatus.ACTIVE)
    a2 = _asn(s, pt2, year, AssignmentStatus.ACTIVE)
    a3 = _asn(s, pt1, year, AssignmentStatus.CANCELLED)  # bekor — to'qnashuv emas
    db.add_all([a1, a2, a3])
    await db.flush()
    db.add(AttendanceDay(assignment_id=a2.id, date=date(2026, 9, 2)))
    app = PracticeApplication(student_id=s.id)
    inq = Inquiry(student_id=s.id, subject="Savol")
    db.add_all([app, inq])
    await db.flush()
    db.add(InquiryMessage(inquiry_id=inq.id, sender_id=su.id, body="Salom"))
    d1, d2 = date(2026, 9, 5), date(2026, 9, 6)
    db.add_all(
        [
            StudentDailyHours(student_id=p.id, date=d1, required_minutes=300),
            StudentDailyHours(student_id=s.id, date=d1, required_minutes=120),  # to'qnashadi
            StudentDailyHours(student_id=s.id, date=d2, required_minutes=240),
            Notification(user_id=su.id, type=NotificationType.TASK_APPROVED, title="OK"),
            RefreshToken(
                user_id=su.id,
                token_hash=f"h{tag}",
                expires_at=datetime.now(UTC) + timedelta(days=1),
            ),
            EmailVerificationCode(
                user_id=su.id, email="x@y.uz", code="123456", expires_at=datetime.now(UTC)
            ),
            AccessRestriction(
                target_type=RestrictionTarget.USER, user_id=su.id, mode=RestrictionMode.RESTRICTED
            ),
            AuditLog(
                actor_user_id=su.id,
                actor_name=f"VALIYEV{tag} ali",
                action="login",
                entity_type="user",
                summary=f"kirdi {tag}",
            ),
        ]
    )
    await db.commit()
    # rollback obyektlarni eskirtiradi — id'lar oldindan olinadi
    pid, sid, puid, suid = p.id, s.id, pu.id, su.id
    s_hemis, a2_id = s.hemis_id, a2.id

    # 1) Topish: p va s bir guruhda, "Salim o'g'li" — yo'q
    groups = [g for g in await svc.find_duplicates(db) if tag in g["key"]]
    assert len(groups) == 1
    ids = {st["id"] for st in groups[0]["students"]}
    assert ids == {p.id, s.id} and other.id not in ids
    by_id = {st["id"]: st for st in groups[0]["students"]}
    assert by_id[s.id]["assignments"] == 2 and by_id[s.id]["applications"] == 1
    assert by_id[s.id]["inquiries"] == 1 and by_id[p.id]["assignments"] == 1

    # 2) Reja — hech narsa o'zgarmaydi
    plan = await svc.plan_merge(db, p.id, s.id)
    assert plan["can_merge"] is True and plan["conflicts"] == []
    assert plan["moves"]["practice_assignments"] == 2
    assert plan["moves"]["student_daily_hours"] == 2
    assert plan["daily_hours_dropped"] == 1
    assert plan["moves"]["notifications.user_id"] == 1
    assert "refresh_tokens.user_id" not in plan["moves"]
    assert set(plan["fills"]) >= {"email", "phone", "avatar_url", "device"}
    await db.rollback()
    assert await _count(db, PracticeAssignment.student_id, sid) == 2

    # 3) Birlashtirish
    result = await svc.merge_students(db, pid, sid)
    await db.commit()
    assert result["secondary"]["hemis_id"] == s_hemis

    assert await db.get(Student, sid) is None
    assert await db.get(User, suid) is None
    # Talabaga bog'langanlar ko'chdi
    assert await _count(db, PracticeAssignment.student_id, pid) == 3
    a2_owner = (
        await db.execute(
            select(PracticeAssignment.student_id)
            .join(AttendanceDay, AttendanceDay.assignment_id == PracticeAssignment.id)
            .where(PracticeAssignment.id == a2_id)
        )
    ).scalar_one()
    assert a2_owner == pid  # davomat biriktirish bilan birga ko'chdi
    assert await _count(db, PracticeApplication.student_id, pid) == 1
    assert await _count(db, Inquiry.student_id, pid) == 1
    hours = dict(
        (
            await db.execute(
                select(StudentDailyHours.date, StudentDailyHours.required_minutes).where(
                    StudentDailyHours.student_id == pid
                )
            )
        ).all()
    )
    assert hours == {d1: 300, d2: 240}  # to'qnashgan kunda asosiyniki qoldi
    # Hisobga bog'langanlar ko'chdi, sessiya/kod ko'chmadi (o'chdi)
    assert await _count(db, Notification.user_id, puid) == 1
    assert await _count(db, InquiryMessage.sender_id, puid) == 1
    assert await _count(db, AccessRestriction.user_id, puid) == 1
    # Audit jurnali o'zgarmas: yozuv qoladi, actor NULL, ism nusxasi saqlanadi
    audit_row = (
        await db.execute(select(AuditLog).where(AuditLog.summary == f"kirdi {tag}"))
    ).scalar_one()
    assert audit_row.actor_user_id is None and audit_row.actor_name == f"VALIYEV{tag} ali"
    assert await _count(db, RefreshToken.user_id, puid) == 0
    assert await _count(db, RefreshToken.user_id, suid) == 0
    assert await _count(db, EmailVerificationCode.user_id, puid) == 0
    # Bo'sh maydonlar to'ldirildi
    await db.refresh(pu)
    assert pu.email == f"ali{tag}@mail.uz" and pu.is_email_verified is True
    assert pu.phone == "+998901234567" and pu.avatar_url and pu.device_id == f"dev{tag}"
    # Endi dublikat yo'q
    assert [g for g in await svc.find_duplicates(db) if tag in g["key"]] == []


async def test_bir_xil_amaliyot_bolsa_birlashtirilmaydi(db: AsyncSession) -> None:
    tag = uuid4().hex[:8]
    pt1, _pt2, year = await _base(db)
    p = await _student(db, _user(f"Karimov{tag}", "Bek", None))
    s = await _student(db, _user(f"Karimov{tag}", "Bek", ""))
    db.add_all(
        [
            _asn(p, pt1, year, AssignmentStatus.ACTIVE),
            _asn(s, pt1, year, AssignmentStatus.COMPLETED),
        ]
    )
    await db.commit()
    pid, sid, pt1_name = p.id, s.id, pt1.name

    plan = await svc.plan_merge(db, pid, sid)
    assert plan["can_merge"] is False and len(plan["conflicts"]) == 1
    assert pt1_name in plan["conflicts"][0]
    with pytest.raises(HTTPException) as e:
        await svc.merge_students(db, pid, sid)
    assert e.value.status_code == 409
    await db.rollback()
    assert await db.get(Student, sid) is not None
    assert await _count(db, PracticeAssignment.student_id, sid) == 1


async def test_ismi_boshqa_talaba_birlashtirilmaydi(db: AsyncSession) -> None:
    tag = uuid4().hex[:8]
    p = await _student(db, _user(f"A{tag}", "Bek", None))
    s = await _student(db, _user(f"B{tag}", "Bek", None))
    await db.commit()
    with pytest.raises(HTTPException) as e:
        await svc.plan_merge(db, p.id, s.id)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        await svc.plan_merge(db, p.id, p.id)
    assert e.value.status_code == 400


async def test_endpoint_audit_bilan_bitta_tranzaksiyada(db: AsyncSession) -> None:
    from app.api.v1 import student_merge as merge_api
    from app.schemas.student_merge import StudentMergeRequest

    tag = uuid4().hex[:8]
    admin = User(
        username=f"root{tag}",
        password_hash="x",
        role=UserRole.SUPER_ADMIN,
        first_name="Root",
        last_name="Admin",
    )
    db.add(admin)
    p = await _student(db, _user(f"Tosh{tag}", "Bek", None))
    s = await _student(db, _user(f"Tosh{tag}", "Bek", None))
    await db.commit()
    pid, sid, s_hemis = p.id, s.id, s.hemis_id

    dry = await merge_api.merge(
        StudentMergeRequest(primary_id=pid, secondary_id=sid, dry_run=True),
        None,
        db,
        admin,  # type: ignore[arg-type]
    )
    assert dry.can_merge and dry.done is False
    assert await db.get(Student, sid) is not None

    out = await merge_api.merge(
        StudentMergeRequest(primary_id=pid, secondary_id=sid),
        None,
        db,
        admin,  # type: ignore[arg-type]
    )
    assert out.done is True
    row = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "merge", AuditLog.entity_id == pid)
        )
    ).scalar_one()
    assert row.metadata_json["secondary"]["hemis_id"] == s_hemis
    assert await db.get(Student, sid) is None
