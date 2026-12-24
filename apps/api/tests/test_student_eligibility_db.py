"""Talaba statusi va 2-OTM (2026-12-24) — PostgreSQL bilan, haqiqiy endpoint'lar orqali.

- amaliyotga faqat «O'qiyapti» va 2-OTM emas talaba biriktiriladi: yakka, ommaviy va qayta
  biriktirishda; mavjud biriktirishni tahrirlash ochiq qoladi;
- status o'zgarsa yoki 2-OTM qo'yilsa biriktirish avtomatik bekor qilinmaydi — admin ro'yxatni
  ko'radi va sabab bilan bekor qiladi (fakultet doirasida, faqat tugamaganlari);
- 2-OTM ommaviy belgilash (guruh bo'yicha), «(2-otm)» guruhida avto-belgi;
- dashboard: biriktirilmaganlar faqat amaliyotga tegishli talabalardan, jami — hammasi.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_student_eligibility_db.py
"""

import os
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import auth as auth_api
from app.api.v1 import exports as exports_api
from app.api.v1 import practice_assignments as assignments_api
from app.api.v1 import students as students_api
from app.core.clock import today_uzb
from app.db.session import get_db
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.area import Area
from app.models.audit_log import AuditLog
from app.models.enums import AssignmentStatus, ObjectKind, Semester, StudentStatus, UserRole
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.user import User
from app.services import stats as stats_svc
from app.services.student_eligibility import EXEMPT_DETAIL, is_second_otm_group
from fastapi import FastAPI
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


def _client(db: AsyncSession, current: dict[str, User]) -> httpx.AsyncClient:
    app = FastAPI()
    for r in (students_api.router, assignments_api.router, auth_api.router, exports_api.router):
        app.include_router(r, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _staff(db: AsyncSession, role: UserRole, faculty_id: UUID | None = None) -> User:
    # Fakultet admini — talabalar tuzilmasi va biriktirishlar moduliga huquqi bor
    perms = ["structure", "practice"] if role == UserRole.ADMIN else []
    user = User(
        permissions=perms,
        username=f"e{uuid4().hex[:12]}",
        password_hash="x",
        role=role,
        first_name="Xodim",
        last_name="Test",
        is_active=True,
        faculty_id=faculty_id,
    )
    db.add(user)
    await db.commit()
    return user


async def _setup(db: AsyncSession) -> dict[str, Any]:
    tag = uuid4().hex[:7]
    today = today_uzb()
    f1, f2 = Faculty(name=f"Fakultet {tag}"), Faculty(name=f"Boshqa {tag}")
    pt = PracticeType(
        code=f"E{tag}",
        name=f"Amaliyot {tag}",
        object_kind=ObjectKind.ANY,
        min_weeks=1,
        max_weeks=30,
        grading_rules={},
    )
    year = AcademicYear(
        name=f"Y{tag}", start_date=today - timedelta(days=100), end_date=today + timedelta(days=200)
    )
    area = Area(name=f"H{tag}", region="Toshkent")
    db.add_all([f1, f2, pt, year, area])
    await db.flush()
    d1 = Direction(faculty_id=f1.id, code=f"{tag}a", name=f"Yo'nalish {tag}")
    d2 = Direction(faculty_id=f2.id, code=f"{tag}b", name=f"Yo'nalish 2 {tag}")
    db.add_all([d1, d2])
    await db.flush()
    g1 = Group(direction_id=d1.id, academic_year_id=year.id, name=f"G{tag}", course=3)
    g_otm = Group(
        direction_id=d1.id, academic_year_id=year.id, name=f"MaxP (2-otm)-{tag}", course=3
    )
    g2 = Group(direction_id=d2.id, academic_year_id=year.id, name=f"B{tag}", course=3)
    db.add_all([g1, g_otm, g2])
    await db.flush()

    async def student(group: Group, status: StudentStatus, exempt: bool = False) -> Student:
        user = User(
            username=f"s{uuid4().hex[:12]}",
            password_hash="x",
            role=UserRole.STUDENT,
            first_name="Ali",
            last_name=f"V{tag}",
        )
        db.add(user)
        await db.flush()
        st = Student(
            user_id=user.id,
            hemis_id=uuid4().hex[:12],
            group_id=group.id,
            status=status,
            practice_exempt=exempt,
        )
        db.add(st)
        await db.flush()
        return st

    env: dict[str, Any] = {
        "tag": tag,
        "pt": pt,
        "year": year,
        "area": area,
        "f1": f1,
        "f2": f2,
        "g1": g1,
        "g_otm": g_otm,
        "g2": g2,
    }
    env["studying"] = await student(g1, StudentStatus.STUDYING)
    env["studying2"] = await student(g1, StudentStatus.STUDYING)
    env["expelled"] = await student(g1, StudentStatus.EXPELLED)
    env["graduated"] = await student(g1, StudentStatus.GRADUATED)
    env["exempt"] = await student(g_otm, StudentStatus.STUDYING, exempt=True)
    env["exempt2"] = await student(g_otm, StudentStatus.STUDYING)  # hali belgilanmagan
    env["other_expelled"] = await student(g2, StudentStatus.EXPELLED)
    await db.commit()
    return env


async def _assignment(
    db: AsyncSession, env: dict[str, Any], st: Student, status: AssignmentStatus
) -> PracticeAssignment:
    year: AcademicYear = env["year"]
    a = PracticeAssignment(
        student_id=st.id,
        practice_type_id=env["pt"].id,
        academic_year_id=year.id,
        start_date=year.start_date,
        end_date=year.start_date + timedelta(days=60),
        semester=Semester.FALL,
        status=status,
        area_id=env["area"].id,
    )
    db.add(a)
    await db.commit()
    return a


def _payload(env: dict[str, Any], **kw: Any) -> dict[str, Any]:
    today = env["year"].start_date
    return {
        "practice_type_id": str(env["pt"].id),
        "academic_year_id": str(env["year"].id),
        "area_id": str(env["area"].id),
        "start_date": (today + timedelta(days=70)).isoformat(),
        "end_date": (today + timedelta(days=100)).isoformat(),
        "semester": "spring",
        **kw,
    }


def test_2otm_guruh_nomi() -> None:
    assert is_second_otm_group("MaxP surdo (2-otm)-24/3")
    assert is_second_otm_group("Tarix 2 - OTM 23")
    assert is_second_otm_group("2-OTM")
    assert not is_second_otm_group("Tarix 2-23")
    assert not is_second_otm_group(None)
    assert not is_second_otm_group("")


async def test_faqat_amaliyotga_tegishli_talaba_biriktiriladi(db: AsyncSession) -> None:
    env = await _setup(db)
    admin = await _staff(db, UserRole.SUPER_ADMIN)
    current = {"user": admin}
    async with _client(db, current) as client:
        r = await client.post(
            "/api/v1/practice-assignments",
            json=_payload(env, student_id=str(env["expelled"].id)),
        )
        assert r.status_code == 400
        assert r.json()["detail"] == "Talaba amaliyotga biriktirilmaydi: statusi «Haydalgan»"

        r = await client.post(
            "/api/v1/practice-assignments", json=_payload(env, student_id=str(env["exempt"].id))
        )
        assert r.status_code == 400
        assert r.json()["detail"] == EXEMPT_DETAIL

        r = await client.post(
            "/api/v1/practice-assignments", json=_payload(env, student_id=str(env["studying"].id))
        )
        assert r.status_code == 201, r.text

        # Ommaviy: faqat yaroqli talaba qo'shiladi, qolganlari sababi bilan qaytadi
        ids = [env[k].id for k in ("studying2", "graduated", "exempt")]
        r = await client.post(
            "/api/v1/practice-assignments/bulk",
            json=_payload(env, student_ids=[str(i) for i in ids]),
        )
        assert r.status_code in (200, 201), r.text
        body = r.json()
        assert body["created"] == 1
        failed = {f["student_id"]: f["error"] for f in body["failed"]}
        assert failed == {
            str(env["graduated"].id): "Talaba amaliyotga biriktirilmaydi: statusi «Bitirgan»",
            str(env["exempt"].id): EXEMPT_DETAIL,
        }


async def test_mavjud_biriktirishni_tahrirlash_ochiq(db: AsyncSession) -> None:
    """Haydalgan talabaning eski biriktirishini admin baribir tahrirlay / bekor qila oladi."""
    env = await _setup(db)
    asn = await _assignment(db, env, env["expelled"], AssignmentStatus.ACTIVE)
    current = {"user": await _staff(db, UserRole.SUPER_ADMIN)}
    async with _client(db, current) as client:
        r = await client.patch(
            f"/api/v1/practice-assignments/{asn.id}", json={"notes": "Izoh qo'shildi"}
        )
        assert r.status_code == 200, r.text
        r = await client.patch(
            f"/api/v1/practice-assignments/{asn.id}",
            json={"status": "cancelled", "cancelled_reason": "Talaba haydalgan"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "cancelled"


async def test_qayta_biriktirish_yaroqsizni_kochirmaydi(db: AsyncSession) -> None:
    env = await _setup(db)
    ok = await _assignment(db, env, env["studying"], AssignmentStatus.ACTIVE)
    bad = await _assignment(db, env, env["expelled"], AssignmentStatus.ACTIVE)
    current = {"user": await _staff(db, UserRole.SUPER_ADMIN)}
    start = env["year"].start_date + timedelta(days=70)
    async with _client(db, current) as client:
        r = await client.post(
            "/api/v1/practice-assignments/reassign",
            json={
                "source": {
                    "academic_year_id": str(env["year"].id),
                    "assignment_ids": [str(ok.id), str(bad.id)],
                },
                "target": {
                    "semester": "spring",
                    "start_date": start.isoformat(),
                    "end_date": (start + timedelta(days=30)).isoformat(),
                },
                "dry_run": True,
            },
        )
        assert r.status_code == 200, r.text
        items = {i["source_assignment_id"]: i for i in r.json()["items"]}
        assert items[str(ok.id)]["ok"] is True
        assert items[str(bad.id)]["ok"] is False
        assert items[str(bad.id)]["error"] == (
            "Talaba amaliyotga biriktirilmaydi: statusi «Haydalgan»"
        )


async def test_korib_chiqiladigan_biriktirishlar(db: AsyncSession) -> None:
    env = await _setup(db)
    a_exp = await _assignment(db, env, env["expelled"], AssignmentStatus.ACTIVE)
    a_exp_done = await _assignment(db, env, env["expelled"], AssignmentStatus.COMPLETED)
    a_grad = await _assignment(db, env, env["graduated"], AssignmentStatus.DRAFT)
    a_ok = await _assignment(db, env, env["studying"], AssignmentStatus.ACTIVE)
    a_otm = await _assignment(db, env, env["exempt"], AssignmentStatus.ACTIVE)
    a_other = await _assignment(db, env, env["other_expelled"], AssignmentStatus.ACTIVE)

    mine = {str(env[k].id) for k in ("expelled", "graduated", "exempt")}
    faculty_admin = await _staff(db, UserRole.ADMIN, faculty_id=env["f1"].id)
    current = {"user": faculty_admin}
    async with _client(db, current) as client:
        r = await client.get("/api/v1/students/stale-assignments")
        assert r.status_code == 200, r.text
        rows = {row["student_id"]: row for row in r.json()}
        # Fakultet admini — faqat o'z fakulteti; o'qiyotgan talaba ro'yxatda yo'q
        assert set(rows) & {str(env["other_expelled"].id), str(env["studying"].id)} == set()
        assert mine <= set(rows)
        exp = rows[str(env["expelled"].id)]
        assert exp["status"] == "expelled"
        assert [a["id"] for a in exp["assignments"]] == [str(a_exp.id)]  # yakunlangani yo'q
        assert rows[str(env["exempt"].id)]["practice_exempt"] is True

        # Bitta talaba bo'yicha
        r = await client.get(
            "/api/v1/students/stale-assignments", params={"student_ids": [str(env["graduated"].id)]}
        )
        assert [row["student_id"] for row in r.json()] == [str(env["graduated"].id)]

        # Sababsiz bo'lmaydi
        r = await client.post(
            "/api/v1/students/stale-assignments/cancel",
            json={"student_ids": [str(env["expelled"].id)], "reason": ""},
        )
        assert r.status_code == 422

        # O'qiyotgan va boshqa fakultet talabasi so'rovda bo'lsa ham tegilmaydi
        ids = [env[k].id for k in ("expelled", "graduated", "exempt", "studying", "other_expelled")]
        r = await client.post(
            "/api/v1/students/stale-assignments/cancel",
            json={"student_ids": [str(i) for i in ids], "reason": "Talaba o'qimaydi"},
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"cancelled": 3, "students": 3}

    for a, expected in (
        (a_exp, AssignmentStatus.CANCELLED),
        (a_grad, AssignmentStatus.CANCELLED),
        (a_otm, AssignmentStatus.CANCELLED),
        (a_exp_done, AssignmentStatus.COMPLETED),
        (a_ok, AssignmentStatus.ACTIVE),
        (a_other, AssignmentStatus.ACTIVE),
    ):
        await db.refresh(a)
        assert a.status == expected
    await db.refresh(a_exp)
    assert a_exp.cancelled_reason == "Talaba o'qimaydi"
    assert a_exp.cancelled_at is not None

    log = (
        (
            await db.execute(
                select(AuditLog)
                .where(
                    AuditLog.actor_user_id == faculty_admin.id,
                    AuditLog.entity_type == "practice_assignment",
                )
                .order_by(AuditLog.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert log is not None
    assert log.action == "bulk_update"
    assert log.metadata_json is not None
    assert log.metadata_json["reason"] == "Talaba o'qimaydi"
    stale_ids = {env[k].id for k in ("expelled", "graduated", "exempt")}
    assert set(log.subject_student_ids or []) == stale_ids


async def test_2otm_ommaviy_belgilash(db: AsyncSession) -> None:
    env = await _setup(db)
    await _assignment(db, env, env["exempt2"], AssignmentStatus.ACTIVE)
    admin = await _staff(db, UserRole.SUPER_ADMIN)
    current = {"user": admin}
    async with _client(db, current) as client:
        r = await client.post("/api/v1/students/practice-exempt", json={"value": True})
        assert r.status_code == 422  # talaba ham, guruh ham tanlanmagan

        r = await client.post(
            "/api/v1/students/practice-exempt",
            json={"value": True, "group_ids": [str(env["g_otm"].id)]},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        # Allaqachon belgilangan talaba qayta sanalmaydi; faol biriktirishi bor — ko'rib chiqiladi
        assert body["updated"] == 1
        assert body["student_ids"] == [str(env["exempt2"].id)]
        assert body["stale_students"] == 1

        r = await client.get(
            "/api/v1/students",
            params={"group_id": str(env["g_otm"].id), "practice_exempt": "true"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["total"] == 2
        assert all(i["practice_exempt"] for i in r.json()["items"])

        # Olib tashlash — bitta talaba bo'yicha
        r = await client.post(
            "/api/v1/students/practice-exempt",
            json={"value": False, "student_ids": [str(env["exempt"].id)]},
        )
        assert r.json()["updated"] == 1
        assert r.json()["stale_students"] == 0

        # Yakka tahrirlash (PATCH) ham ishlaydi
        r = await client.patch(
            f"/api/v1/students/{env['studying2'].id}", json={"practice_exempt": True}
        )
        assert r.status_code == 200, r.text
        assert r.json()["practice_exempt"] is True
    log = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.entity_id == env["studying2"].id, AuditLog.action == "update"
            )
        )
    ).scalar_one()
    assert log.metadata_json is not None
    assert log.metadata_json["changes"] == [
        {"field": "practice_exempt", "before": False, "after": True}
    ]

    # Fakultet admini boshqa fakultet guruhini belgilay olmaydi
    current["user"] = await _staff(db, UserRole.ADMIN, faculty_id=env["f1"].id)
    async with _client(db, current) as client:
        r = await client.post(
            "/api/v1/students/practice-exempt",
            json={"value": True, "group_ids": [str(env["g2"].id)]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["updated"] == 0
    other = await db.get(Student, env["other_expelled"].id)
    assert other is not None
    await db.refresh(other)
    assert other.practice_exempt is False


async def test_yangi_talaba_2otm_guruhida_avto_belgilanadi(db: AsyncSession) -> None:
    env = await _setup(db)
    current = {"user": await _staff(db, UserRole.SUPER_ADMIN)}
    async with _client(db, current) as client:
        for group, expected in ((env["g_otm"], True), (env["g1"], False)):
            r = await client.post(
                "/api/v1/students",
                json={
                    "hemis_id": uuid4().hex[:12],
                    "first_name": "Yangi",
                    "last_name": "Talaba",
                    "group_id": str(group.id),
                },
            )
            assert r.status_code == 201, r.text
            st = await db.get(Student, UUID(r.json()["id"]))
            assert st is not None
            await db.refresh(st)
            assert st.practice_exempt is expected


async def test_auth_me_2otm(db: AsyncSession) -> None:
    env = await _setup(db)
    for key, expected in (("exempt", True), ("studying", False)):
        user = await db.get(User, env[key].user_id)
        assert user is not None
        async with _client(db, {"user": user}) as client:
            r = await client.get("/api/v1/auth/me")
            assert r.status_code == 200, r.text
            assert r.json()["practice_exempt"] is expected


async def test_dashboard_biriktirilmaganlar(db: AsyncSession) -> None:
    env = await _setup(db)
    before = await stats_svc.admin_overview(db)
    s0 = before["students"]

    await _assignment(db, env, env["studying"], AssignmentStatus.ACTIVE)
    await _assignment(db, env, env["expelled"], AssignmentStatus.ACTIVE)
    await _assignment(db, env, env["exempt"], AssignmentStatus.DRAFT)
    after = (await stats_svc.admin_overview(db))["students"]

    # Jami — barcha talabalar (haydalgan, 2-OTM ham)
    assert (
        after["total"]
        == s0["total"]
        == (await db.execute(select(func.count(Student.id)))).scalar_one()
    )
    # Biriktirish yaroqlilar sonini o'zgartirmaydi; o'qiyotgan 1 talaba biriktirildi
    assert after["eligible"] == s0["eligible"]
    assert after["unassigned"] == s0["unassigned"] - 1
    assert after["exempt"] == s0["exempt"]
    # Haydalgan + 2-OTM tugamagan biriktirishi bilan — ko'rib chiqiladi
    assert after["stale_assignments"] == s0["stale_assignments"] + 2
    assert after["unassigned"] <= after["eligible"] <= after["total"]


async def test_csv_eksport_2otm(db: AsyncSession) -> None:
    env = await _setup(db)
    current = {"user": await _staff(db, UserRole.SUPER_ADMIN)}
    async with _client(db, current) as client:
        r = await client.get(
            "/api/v1/exports/students.csv",
            params={"group_id": str(env["g_otm"].id), "practice_exempt": "true"},
        )
        assert r.status_code == 200, r.text
    lines = r.content.decode("utf-8-sig").splitlines()
    header = lines[0].split(",")
    assert header[14:17] == ["Status", "2-OTM", "Email"]
    rows = [line.split(",") for line in lines[1:]]
    assert len(rows) == 1  # «exempt2» hali belgilanmagan
    assert rows[0][0] == env["exempt"].hemis_id
    assert rows[0][15] == "Ha"
