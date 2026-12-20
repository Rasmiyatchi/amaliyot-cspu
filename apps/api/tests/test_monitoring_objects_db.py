"""Monitoring — «Obyektlar holati» (TZ «Monitoring kengaytirish» 3.3) — HAQIQIY PostgreSQL'da.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST bazasi):

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_monitoring_objects_db.py

Obyektlar ko'rsatkichlari BARCHA faol tashkilotlar bo'yicha, test bazasi esa umumiy (boshqa
testlar tashkilot qoldiradi). Shuning uchun har test `_isolate` bilan boshqa tashkilot va
hududlarni nofaol qiladi — COMMIT qilinmaydi, sessiya yopilganda hammasi qaytadi.
Shu sabab bu yerda foydalanuvchilar ham faqat `flush` qilinadi.
"""

import io
import os
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import organizations as organizations_api
from app.api.v1.reports import XLSX_MIME
from app.core.clock import today_uzb
from app.db.session import get_db
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.audit_log import AuditLog
from app.models.contract import Contract
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    ContractStatus,
    ContractTemplate,
    ObjectKind,
    OrganizationKind,
    Semester,
    UserRole,
)
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.user import User
from app.services import monitoring_stats as mon
from app.services import organization as org_svc
from app.services import organization_quality as oq
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from test_monitoring_tasks_db import _client, _rf

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

_seq = iter(range(1, 1_000_000))


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
        await session.rollback()
    await engine.dispose()


async def _isolate(db: AsyncSession) -> None:
    """Boshqa testlarning tashkilot/hududlarini (commit'siz) nofaol qilish."""
    await db.execute(update(Organization).values(is_active=False))
    await db.execute(update(Area).values(is_active=False))


async def _base(db: AsyncSession) -> dict[str, Any]:
    """Yangi yil, ikki fakultet (har birida guruh) va amaliyot turi."""
    tag = uuid4().hex[:6]
    today = today_uzb()
    year = AcademicYear(
        name=f"O{tag}", start_date=today - timedelta(days=120), end_date=today + timedelta(days=120)
    )
    faculty, other = Faculty(name=f"Fakultet {tag}"), Faculty(name=f"Boshqa {tag}")
    pt = PracticeType(
        code=f"O{tag}",
        name=f"Amaliyot {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=30,
        grading_rules={},
    )
    db.add_all([year, faculty, other, pt])
    await db.flush()
    d1 = Direction(faculty_id=faculty.id, code=f"{tag}a", name=f"Yo'nalish {tag}")
    d2 = Direction(faculty_id=other.id, code=f"{tag}b", name=f"Yo'nalish 2 {tag}")
    db.add_all([d1, d2])
    await db.flush()
    g1 = Group(direction_id=d1.id, academic_year_id=year.id, name=f"G{tag}a", course=3)
    g2 = Group(direction_id=d2.id, academic_year_id=year.id, name=f"G{tag}b", course=3)
    db.add_all([g1, g2])
    await db.flush()
    return {
        "tag": tag,
        "today": today,
        "year": year,
        "faculty": faculty,
        "other": other,
        "pt": pt,
        "group": g1,
        "other_group": g2,
    }


async def _org(db: AsyncSession, name: str | None = None, **kw: Any) -> Organization:
    """To'liq ma'lumotli faol tashkilot (sinov uchun keraklisini `kw` bilan buzamiz)."""
    n = next(_seq)
    values: dict[str, Any] = {
        "name": name or f"Tashkilot {uuid4().hex[:8]}",
        "kind": OrganizationKind.SCHOOL,
        "director_full_name": "Direktor",
        "region": "Toshkent viloyati",
        "district": f"Tuman {uuid4().hex[:6]}",
        "address_line": "Ko'cha",
        "phone": "+998901234567",
        "inn": f"{300000000 + n}",
        "bank_name": "Bank",
        "bank_account": "20208000000000000001",
        "bank_mfo": "00001",
        "capacity": 10,
        "geo_lat": 41.0,
        "geo_lng": 69.0,
        "geo_radius_m": 100,
        "is_active": True,
    }
    values.update(kw)
    org = Organization(**values)
    db.add(org)
    await db.flush()
    return org


async def _user(db: AsyncSession, role: UserRole, **kw: Any) -> User:
    user = User(
        username=f"o{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Test",
        last_name="Foydalanuvchi",
        is_active=True,
        **kw,
    )
    db.add(user)
    await db.flush()
    return user


async def _student(db: AsyncSession, group: Group) -> Student:
    user = await _user(db, UserRole.STUDENT)
    student = Student(user_id=user.id, hemis_id=uuid4().hex[:12], group_id=group.id)
    db.add(student)
    await db.flush()
    return student


async def _assign(
    db: AsyncSession,
    b: dict[str, Any],
    org: Organization | None = None,
    *,
    area: Area | None = None,
    student: Student | None = None,
    group: Group | None = None,
    status: AssignmentStatus = AssignmentStatus.ACTIVE,
    archived: bool = False,
    semester: Semester = Semester.FALL,
    green: int = 0,
) -> PracticeAssignment:
    """Biriktirish (10 kun oldin boshlangan) + o'tgan `green` kun yashil davomat."""
    today: date = b["today"]
    group = group or b["group"]
    student = student or await _student(db, group)
    a = PracticeAssignment(
        student_id=student.id,
        practice_type_id=b["pt"].id,
        academic_year_id=b["year"].id,
        organization_id=org.id if org else None,
        area_id=area.id if area else None,
        group_id=group.id,
        course=3,
        start_date=today - timedelta(days=10),
        end_date=today + timedelta(days=30),
        semester=semester,
        required_weekdays=[1, 2, 3, 4, 5, 6, 7],
        status=status,
        is_archived=archived,
    )
    db.add(a)
    await db.flush()
    for i in range(1, green + 1):
        db.add(
            AttendanceDay(
                assignment_id=a.id,
                date=today - timedelta(days=i),
                status=AttendanceDayStatus.GREEN,
            )
        )
    await db.flush()
    return a


async def _students_at(db: AsyncSession, b: dict[str, Any], org: Organization, n: int) -> None:
    for _ in range(n):
        await _assign(db, b, org)


def _row(rows: list[dict[str, Any]], org: Organization) -> dict[str, Any]:
    return next(r for r in rows if r["organization_id"] == org.id)


# ─── Sof qoidalar ─────────────────────────────────────────────────────────────


def test_bandlik_chegaralari() -> None:
    assert mon.occupancy_key(0, 10) == "empty"
    assert mon.occupancy_key(0, 0) == "empty"  # talabasi yo'q — bo'sh (sig'imdan qat'i nazar)
    assert mon.occupancy_key(3, 0) == "unset"
    assert mon.occupancy_key(3, None) == "unset"
    assert mon.occupancy_key(1, 200) == "p1_49"  # 0,5% ham «1–49%»
    assert mon.occupancy_key(49, 100) == "p1_49"
    assert mon.occupancy_key(50, 100) == "p50_79"
    assert mon.occupancy_key(79, 100) == "p50_79"
    assert mon.occupancy_key(80, 100) == "p80_99"
    assert mon.occupancy_key(99, 100) == "p80_99"
    assert mon.occupancy_key(100, 100) == "full"
    assert mon.occupancy_key(12, 10) == "full"


def test_dublikat_kaliti() -> None:
    a = oq.duplicate_key("48-maktab", "Chirchiq", "Toshkent")
    assert oq.duplicate_key(" 48 - Maktab ", "chirchiq", "Toshkent vil.") == a
    assert oq.duplicate_key("O'g'il bola", "Bo'ka", "X") == oq.duplicate_key(
        "Oʻgʻil  bola", "Boʻka", "Y"
    )
    assert oq.duplicate_key("48-maktab", "Yangiyo'l", "Toshkent") != a
    # Tuman ko'rsatilmagan — viloyat solishtiriladi
    assert oq.duplicate_key("1-maktab", None, "Toshkent") == oq.duplicate_key(
        "1-maktab", "  ", "toshkent"
    )
    assert oq.duplicate_key("1-maktab", None, "Toshkent") != oq.duplicate_key(
        "1-maktab", None, "Samarqand"
    )


# ─── Xizmat ───────────────────────────────────────────────────────────────────


async def test_bosh_baza_nollar(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    data = await mon.objects_overview(db, _rf(b["year"].id))
    assert set(data["cards"].values()) == {0}
    assert {o["count"] for o in data["occupancy"]} == {0}
    quality = data["quality"]
    assert quality["no_geo"] == quality["large_radius"] == quality["duplicates"] == 0
    assert quality["incomplete_requisites"] == quality["duplicate_groups"] == 0
    assert set(quality["missing_requisites"].values()) == {0}
    assert data["low_attendance"] == [] and data["low_attendance_total"] == 0
    assert data["regions"] == [] and data["kinds"] == [] and data["contracts_ending"] == []
    items = await mon.object_items(db, _rf(b["year"].id), key="all")
    assert items["total"] == 0 and items["items"] == []


async def test_kartalar_bandlik_va_qamrov(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    half = await _org(db, capacity=10)
    full = await _org(db, capacity=2)
    low = await _org(db, capacity=100)
    high = await _org(db, capacity=10)
    unset = await _org(db, capacity=0)
    empty = await _org(db, capacity=10)
    inactive = await _org(db, capacity=10, is_active=False)

    await _students_at(db, b, half, 4)
    # Bir talabaning ikki semestri — bitta talaba
    twice = await _student(db, b["group"])
    await _assign(db, b, half, student=twice, semester=Semester.FALL)
    await _assign(db, b, half, student=twice, semester=Semester.SPRING)
    # Qamrovdan tashqari: bekor qilingan, arxivlangan, qoralama
    await _assign(db, b, half, status=AssignmentStatus.CANCELLED)
    await _assign(db, b, half, archived=True)
    await _assign(db, b, half, status=AssignmentStatus.DRAFT)
    await _assign(db, b, empty, status=AssignmentStatus.CANCELLED)
    # Yakunlangan ham qamrovda
    await _assign(db, b, full)
    await _assign(db, b, full, status=AssignmentStatus.COMPLETED)
    await _students_at(db, b, low, 1)
    await _students_at(db, b, high, 8)
    await _students_at(db, b, unset, 1)
    await _students_at(db, b, inactive, 3)

    rf = _rf(b["year"].id)
    data = await mon.objects_overview(db, rf)
    assert data["cards"] == {
        "organizations": 6,
        "with_students": 5,
        "empty": 1,
        "full": 1,
        "areas": 0,
        "areas_with_students": 0,
        "students": 5 + 2 + 1 + 8 + 1,
    }
    assert {o["key"]: o["count"] for o in data["occupancy"]} == dict.fromkeys(mon.OCCUPANCY_KEYS, 1)

    rows = (await mon.object_items(db, rf, key="all", page_size=100))["items"]
    assert len(rows) == 6
    assert (_row(rows, half)["students"], _row(rows, half)["occupancy_percent"]) == (5, 50)
    assert _row(rows, unset)["occupancy_percent"] is None
    assert _row(rows, full)["occupancy"] == "full"
    assert not any(k.startswith("_") for k in rows[0])
    # Talabalar soni bo'yicha kamayish tartibida
    assert rows[0]["organization_id"] == high.id

    # Har guruh/karta bosilganda ro'yxat soni kartadagi bilan bir xil
    expected: dict[mon.ObjectItemKey, int] = {
        "with_students": 5,
        "empty": 1,
        "full": 1,
        "p50_79": 1,
    }
    for key, count in expected.items():
        page = await mon.object_items(db, rf, key=key)
        assert page["total"] == count, key
    assert (await mon.object_items(db, rf, key="empty"))["items"][0]["organization_id"] == empty.id

    # Boshqa yil — talabalar yo'q, tashkilotlar esa o'sha
    other_year = AcademicYear(
        name=f"Y{b['tag']}", start_date=b["today"], end_date=b["today"] + timedelta(days=9)
    )
    db.add(other_year)
    await db.flush()
    other = await mon.objects_overview(db, _rf(other_year.id))
    assert other["cards"]["organizations"] == 6 and other["cards"]["with_students"] == 0


async def test_hududlar_qamrovda_va_fakultet(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    area = Area(name=f"Hudud {b['tag']}", region="Toshkent viloyati")
    idle_area = Area(name=f"Hudud 2 {b['tag']}", region="Toshkent viloyati")
    db.add_all([area, idle_area])
    await db.flush()
    org = await _org(db)
    await _assign(db, b, area=area)
    await _assign(db, b, org, group=b["other_group"])

    data = await mon.objects_overview(db, _rf(b["year"].id))
    assert (data["cards"]["areas"], data["cards"]["areas_with_students"]) == (2, 1)
    assert data["cards"]["with_students"] == 1

    own = await mon.objects_overview(db, _rf(b["year"].id, faculty_id=b["faculty"].id))
    assert own["cards"]["areas_with_students"] == 1
    assert own["cards"]["with_students"] == 0  # tashkilotdagi talaba boshqa fakultetdan
    assert own["cards"]["organizations"] == 1


async def test_sifat_bandlari(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    no_geo = await _org(db, geo_lat=None, geo_lng=None)
    no_geo_idle = await _org(db, geo_lat=None, geo_lng=None)  # talabasi yo'q — hisoblanmaydi
    half_geo = await _org(db, geo_lng=None)
    wide = await _org(db, geo_radius_m=301)
    border = await _org(db, geo_radius_m=300)
    no_inn = await _org(db, inn=None)
    blank_bank = await _org(db, bank_name="  ", bank_mfo="")
    dup_a = await _org(db, "48-maktab", district="Chirchiq")
    dup_b = await _org(db, " 48 - Maktab", district="chirchiq")
    not_dup = await _org(db, "48-maktab", district="Yangiyo'l")
    await _students_at(db, b, no_geo, 1)
    await _students_at(db, b, half_geo, 2)
    # Bekor qilingan biriktirish qamrovda emas — joylashuvsiz bo'lsa ham hisoblanmaydi
    await _assign(db, b, no_geo_idle, status=AssignmentStatus.CANCELLED)

    rf = _rf(b["year"].id)
    data = await mon.objects_overview(db, rf)
    q = data["quality"]
    assert q["no_geo"] == 2
    assert q["large_radius"] == 1
    assert q["incomplete_requisites"] == 2
    assert q["missing_requisites"] == {
        "inn": 1,
        "bank_name": 1,
        "bank_account": 0,
        "bank_mfo": 1,
        "director_full_name": 0,
    }
    assert (q["duplicates"], q["duplicate_groups"]) == (2, 1)

    def ids(page: dict[str, Any]) -> set[UUID]:
        return {r["organization_id"] for r in page["items"]}

    assert ids(await mon.object_items(db, rf, key="no_geo")) == {no_geo.id, half_geo.id}
    assert ids(await mon.object_items(db, rf, key="large_radius")) == {wide.id}
    assert ids(await mon.object_items(db, rf, key="incomplete_requisites")) == {
        no_inn.id,
        blank_bank.id,
    }
    dups = await mon.object_items(db, rf, key="duplicates")
    assert ids(dups) == {dup_a.id, dup_b.id}
    row = next(r for r in dups["items"] if r["organization_id"] == dup_a.id)
    assert row["issues"] == ["duplicates"] and row["missing_requisites"] == []
    blank = await mon.object_items(db, rf, key="incomplete_requisites")
    assert next(r for r in blank["items"] if r["organization_id"] == blank_bank.id)[
        "missing_requisites"
    ] == ["bank_name", "bank_mfo"]
    assert border.id not in ids(await mon.object_items(db, rf, key="large_radius"))
    assert not_dup.id not in ids(dups)


async def test_davomat_eng_past(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    good, bad, small = await _org(db), await _org(db), await _org(db)
    for _ in range(3):
        await _assign(db, b, good, green=10)  # 11 kundan 10 — 91%
        await _assign(db, b, bad, green=5)  # 11 kundan 5 — 45%
    for _ in range(2):
        await _assign(db, b, small, green=1)  # 2 talaba — ro'yxatga kirmaydi
    # Davomati hisoblanmagan (hali boshlanmagan) talaba chegaraga sanalmaydi
    later = await _assign(db, b, small)
    later.start_date = b["today"] + timedelta(days=3)
    await db.flush()

    rf = _rf(b["year"].id)
    data = await mon.objects_overview(db, rf)
    assert [r["organization_id"] for r in data["low_attendance"]] == [bad.id, good.id]
    assert [r["attendance_percent"] for r in data["low_attendance"]] == [45, 91]
    assert data["low_attendance_total"] == 2
    assert data["thresholds"]["min_attendance_students"] == 3
    page = await mon.object_items(db, rf, key="low_attendance")
    assert [r["organization_id"] for r in page["items"]] == [bad.id, good.id]
    small_row = _row((await mon.object_items(db, rf, page_size=100))["items"], small)
    assert (small_row["students"], small_row["attendance_students"]) == (3, 2)


async def test_hudud_va_tur_jadvali(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    a1 = await _org(db, region="Toshkent viloyati", district="Chirchiq")
    a2 = await _org(db, region="Toshkent viloyati", district="Chirchiq", kind=OrganizationKind.MTT)
    a3 = await _org(db, region="Toshkent viloyati", district=None)
    s1 = await _org(db, region="Samarqand viloyati", district="Urgut", kind=OrganizationKind.MTT)
    nowhere = await _org(db, region="  ", district=None, kind=OrganizationKind.OTHER)
    await _students_at(db, b, a1, 3)
    await _students_at(db, b, s1, 1)

    rf = _rf(b["year"].id)
    data = await mon.objects_overview(db, rf)
    tash, samar, blank = data["regions"]
    assert (tash["region"], tash["organizations"], tash["students"], tash["empty"]) == (
        "Toshkent viloyati",
        3,
        3,
        2,
    )
    assert [
        (d["district"], d["organizations"], d["students"], d["empty"]) for d in tash["districts"]
    ] == [
        ("Chirchiq", 2, 3, 1),
        (None, 1, 0, 1),
    ]
    assert (samar["region"], samar["students"]) == ("Samarqand viloyati", 1)
    # Viloyati ko'rsatilmagan — oxirida, bo'sh satr bilan
    assert (blank["region"], blank["organizations"], blank["empty"]) == ("", 1, 1)
    assert {k["kind"]: (k["organizations"], k["students"], k["empty"]) for k in data["kinds"]} == {
        "school": (2, 3, 1),
        "mtt": (2, 1, 1),
        "other": (1, 0, 1),
    }

    def ids(page: dict[str, Any]) -> set[UUID]:
        return {r["organization_id"] for r in page["items"]}

    region = "Toshkent viloyati"
    assert ids(await mon.object_items(db, rf, region=region)) == {a1.id, a2.id, a3.id}
    assert ids(await mon.object_items(db, rf, region=region, district="Chirchiq")) == {
        a1.id,
        a2.id,
    }
    assert ids(await mon.object_items(db, rf, region=region, district=mon.NOT_SPECIFIED)) == {a3.id}
    assert ids(await mon.object_items(db, rf, key="empty", region=region)) == {a2.id, a3.id}
    assert ids(await mon.object_items(db, rf, kind="mtt")) == {a2.id, s1.id}
    assert ids(await mon.object_items(db, rf, region=mon.NOT_SPECIFIED)) == {nowhere.id}


async def test_shartnomalar_30_kun(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    today: date = b["today"]
    creator = await _user(db, UserRole.SUPER_ADMIN)
    own_org, other_org = await _org(db), await _org(db)
    await _assign(db, b, own_org)
    await _assign(db, b, other_org, group=b["other_group"])
    other_year = AcademicYear(
        name=f"S{b['tag']}", start_date=today, end_date=today + timedelta(days=200)
    )
    db.add(other_year)
    await db.flush()

    def contract(
        org: Organization, ends_in: int, status: ContractStatus, *, year: UUID | None = None
    ) -> Contract:
        return Contract(
            number=f"T-{uuid4().hex[:10]}",
            template_ref=ContractTemplate.FOUR_PLUS_TWO,
            organization_id=org.id,
            academic_year_id=year or b["year"].id,
            practice_type_id=b["pt"].id,
            created_by_id=creator.id,
            students=[{"full_name": "x"}, {"full_name": "y"}],
            start_date=today - timedelta(days=60),
            end_date=today + timedelta(days=ends_in),
            status=status,
            qr_token=uuid4().hex,
        )

    soon = contract(own_org, 10, ContractStatus.GENERATED)
    today_ends = contract(other_org, 0, ContractStatus.ACTIVE)
    db.add_all(
        [
            soon,
            today_ends,
            contract(own_org, 31, ContractStatus.ACTIVE),  # 30 kundan keyin
            contract(own_org, 5, ContractStatus.REVOKED),
            contract(own_org, -1, ContractStatus.ACTIVE),  # kecha tugagan
            contract(own_org, 3, ContractStatus.DRAFT),
            contract(own_org, 7, ContractStatus.ACTIVE, year=other_year.id),
        ]
    )
    await db.flush()

    data = await mon.objects_overview(db, _rf(b["year"].id))
    ending = data["contracts_ending"]
    assert [c["contract_id"] for c in ending] == [today_ends.id, soon.id]
    assert [c["days_left"] for c in ending] == [0, 10]
    assert ending[1]["status"] == "generated" and ending[1]["students"] == 2
    assert ending[1]["organization_name"] == own_org.name

    own = await mon.objects_overview(db, _rf(b["year"].id, faculty_id=b["faculty"].id))
    assert [c["contract_id"] for c in own["contracts_ending"]] == [soon.id]


async def test_fakultet_admini_boshqa_fakultetni_kormaydi(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    org = await _org(db)
    await _students_at(db, b, org, 2)  # b["faculty"] talabalari
    url = "/api/v1/stats/monitoring/objects"
    params = {"academic_year_id": str(b["year"].id), "faculty_id": str(b["faculty"].id)}

    stranger = await _user(db, UserRole.ADMIN, faculty_id=b["other"].id, permissions=["monitoring"])
    async with _client(db, stranger) as c:
        r = await c.get(url, params=params)
    assert r.status_code == 200
    assert r.json()["cards"]["with_students"] == 0 and r.json()["cards"]["students"] == 0
    async with _client(db, stranger) as c:
        r = await c.get(f"{url}/items", params={**params, "key": "with_students"})
    assert r.status_code == 200 and r.json()["total"] == 0

    owner = await _user(db, UserRole.ADMIN, faculty_id=b["faculty"].id, permissions=["monitoring"])
    async with _client(db, owner) as c:
        r = await c.get(url, params={**params, "faculty_id": str(b["other"].id)})
    assert r.status_code == 200 and r.json()["cards"]["students"] == 2


async def test_huquqlar(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    params = {"academic_year_id": str(b["year"].id)}
    for role, perms in (
        (UserRole.ADMIN, ["students"]),
        (UserRole.SUPERVISOR, []),
        (UserRole.STUDENT, []),
    ):
        user = await _user(db, role, permissions=perms)
        async with _client(db, user) as c:
            for path in ("", "/items", "/excel"):
                r = await c.get(f"/api/v1/stats/monitoring/objects{path}", params=params)
                assert r.status_code == 403, (role, path)
    admin = await _user(db, UserRole.ADMIN, permissions=["monitoring"])
    async with _client(db, admin) as c:
        r = await c.get("/api/v1/stats/monitoring/objects/items", params={"key": "nope"})
    assert r.status_code == 422


async def test_http_royxat_va_excel(db: AsyncSession) -> None:
    import openpyxl

    await _isolate(db)
    b = await _base(db)
    org = await _org(db, district="Chirchiq", geo_lat=None, geo_lng=None)
    await _students_at(db, b, org, 2)
    admin = await _user(db, UserRole.SUPER_ADMIN)
    params = {"academic_year_id": str(b["year"].id)}
    async with _client(db, admin) as c:
        overview = await c.get("/api/v1/stats/monitoring/objects", params=params)
        items = await c.get(
            "/api/v1/stats/monitoring/objects/items",
            params={
                **params,
                "key": "no_geo",
                "region": "Toshkent viloyati",
                "district": "Chirchiq",
            },
        )
        excel = await c.get("/api/v1/stats/monitoring/objects/excel", params=params)
    assert overview.status_code == 200 and overview.json()["quality"]["no_geo"] == 1
    assert items.status_code == 200
    assert [r["organization_id"] for r in items.json()["items"]] == [str(org.id)]
    assert excel.status_code == 200 and excel.headers["content-type"].startswith(XLSX_MIME)
    wb = openpyxl.load_workbook(io.BytesIO(excel.content))
    assert wb.sheetnames == ["Holat", "Tashkilotlar", "Hududlar", "Shartnomalar"]
    labels = [row[1] for row in wb["Holat"].iter_rows(values_only=True)]
    assert "Talabasi bor, xaritada joylashuvi yo'q" in labels
    names = [row[1] for row in wb["Tashkilotlar"].iter_rows(values_only=True)]
    assert org.name in names


async def test_katalog_issue_filtri(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    active_no_geo = await _org(db, geo_lat=None, geo_lng=None)
    draft_no_geo = await _org(db, geo_lat=None, geo_lng=None)
    done_no_geo = await _org(db, geo_lat=None, geo_lng=None)
    wide = await _org(db, geo_radius_m=500)
    no_mfo = await _org(db, bank_mfo=None)
    dup_a = await _org(db, "7-maktab", district="Urgut")
    dup_b = await _org(db, "7 - MAKTAB", district="Urgut")
    await _org(db, "7-maktab", district="Urgut", is_active=False)  # nofaol — hisobga olinmaydi
    await _assign(db, b, active_no_geo)
    await _assign(db, b, draft_no_geo, status=AssignmentStatus.DRAFT)
    await _assign(db, b, done_no_geo, status=AssignmentStatus.COMPLETED)

    app = FastAPI()
    app.include_router(organizations_api.router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    admin = await _user(db, UserRole.SUPER_ADMIN)
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: admin
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:

        async def ids(issue: str) -> set[str]:
            r = await c.get("/api/v1/organizations", params={"issue": issue, "page_size": 200})
            assert r.status_code == 200, r.text
            return {o["id"] for o in r.json()["items"]}

        # Katalogda «talabasi bor» — jadvaldagi «biriktirilgan» soni (qoralama yoki faol)
        assert await ids("no_geo") == {str(active_no_geo.id), str(draft_no_geo.id)}
        assert await ids("large_radius") == {str(wide.id)}
        assert await ids("incomplete_requisites") == {str(no_mfo.id)}
        assert await ids("duplicates") == {str(dup_a.id), str(dup_b.id)}
        r = await c.get("/api/v1/organizations", params={"issue": "boshqa"})
        assert r.status_code == 422

    # Monitoring bilan bir xil qoida (radius, rekvizit, dublikat — qamrovga bog'liq emas)
    rf = _rf(b["year"].id)
    quality = (await mon.objects_overview(db, rf))["quality"]
    assert (quality["large_radius"], quality["incomplete_requisites"]) == (1, 1)
    assert quality["duplicates"] == 2
    # Monitoringda qamrov (faol + yakunlangan): qoralama kirmaydi, yakunlangan kiradi
    no_geo = await mon.object_items(db, rf, key="no_geo")
    assert {r["organization_id"] for r in no_geo["items"]} == {active_no_geo.id, done_no_geo.id}

    # Excel eksport ham shu filtr bilan
    items, total = await org_svc.list_organizations(db, 0, 100, issue="large_radius")
    assert total == 1 and items[0].id == wide.id


async def test_korish_hech_narsa_yozmaydi(db: AsyncSession) -> None:
    await _isolate(db)
    b = await _base(db)
    org = await _org(db, geo_lat=None, geo_lng=None)
    for _ in range(3):
        await _assign(db, b, org, green=4)

    async def counts() -> dict[str, int]:
        out: dict[str, int] = {}
        for model in (
            Organization,
            Area,
            PracticeAssignment,
            AttendanceDay,
            Contract,
            Notification,
            AuditLog,
            User,
        ):
            out[model.__tablename__] = int(
                (await db.execute(select(func.count()).select_from(model))).scalar_one()
            )
        out["active_orgs"] = int(
            (
                await db.execute(
                    select(func.count()).select_from(Organization).where(Organization.is_active)
                )
            ).scalar_one()
        )
        return out

    before = await counts()
    rf = _rf(b["year"].id)
    await mon.objects_overview(db, rf)
    keys: tuple[mon.ObjectItemKey, ...] = ("all", "no_geo", "low_attendance", "duplicates")
    for key in keys:
        await mon.object_items(db, rf, key=key)
    data, rows = await mon.objects_excel_data(db, rf)
    mon.objects_sheets(data, rows, "")
    await oq.issue_organization_ids(db, "no_geo")
    assert await counts() == before
