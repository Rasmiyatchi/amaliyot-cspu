"""Yakuniy hisobotni «qayta ishlashga qaytarish» va fayllar tarixi (TZ 2026-12-19, A) — PostgreSQL.

Faqat `TEST_DATABASE_URL` berilganda ishlaydi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55437/t
    pytest tests/test_final_report_return_db.py
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.api.deps import get_current_user
from app.api.v1 import final_reports as final_reports_api
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.enums import AssignmentStatus, FinalReportStatus, UserRole
from app.models.final_report import FinalReport
from app.models.notification import Notification
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.user import User
from app.schemas.final_report import FinalReportRead
from app.services import final_report as fr_svc
from app.services import grading, uploads
from fastapi import FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from test_baholash_qaydnomasi_db import _setup, _user

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

REASON = "Xulosa bo'limi to'liq emas"


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Yuklangan fayllar vaqtinchalik papkada (repo `storage/` ga yozilmaydi)."""
    root = tmp_path / "storage" / "uploads"
    root.mkdir(parents=True)
    monkeypatch.setattr(uploads, "STORAGE_ROOT", root)
    return root


def _put_file(storage: Path, owner: User, name: str) -> dict[str, Any]:
    """Talabaning o'zi yuklagan fayl (diskda bor) — biriktirma ko'rinishida."""
    folder = storage / "u" / str(owner.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"%PDF-1.4 test")
    return {
        "id": uuid4().hex,
        "path": f"uploads/u/{owner.id}/{name}",
        "name": name,
        "size": 13,
        "uploaded_by_id": str(owner.id),
    }


async def _student_user(db: AsyncSession, asn: PracticeAssignment) -> User:
    student = await db.get(Student, asn.student_id)
    assert student is not None
    user = await db.get(User, student.user_id)
    assert user is not None
    return user


async def _approved_report(
    db: AsyncSession, storage: Path, asn: PracticeAssignment
) -> tuple[FinalReport, User]:
    stu = await _student_user(db, asn)
    fr = FinalReport(
        assignment_id=asn.id,
        title="Yakuniy hisobot",
        file_attachment=_put_file(storage, stu, "birinchi.pdf"),
        status=FinalReportStatus.APPROVED,
    )
    db.add(fr)
    await db.commit()
    return fr, stu


async def _staff(db: AsyncSession, role: UserRole, permissions: list[str]) -> User:
    user = _user(role, "Xodim", "Test")
    user.permissions = permissions
    db.add(user)
    await db.commit()
    return user


def _client(db: AsyncSession, current: dict[str, User]) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(final_reports_api.router, prefix="/api/v1")

    async def override_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_rahbar_qaytaradi_baho_ozgarmaydi(db: AsyncSession, storage: Path) -> None:
    ctx = await _setup(db)
    a42 = ctx["a42"]
    fr, stu = await _approved_report(db, storage, a42)
    before = await grading.compute_breakdown(db, a42.id)
    assert await fr_svc.is_archive_unlocked(db, a42.id) is True

    async with _client(db, {"user": ctx["sv_user"]}) as client:
        resp = await client.post(f"/api/v1/final-reports/{fr.id}/return", json={"reason": REASON})

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "rejected"
    assert data["reviewer_note"] == REASON
    assert data["reviewer_id"] == str(ctx["sv_user"].id)
    assert data["file_attachment"]["name"] == "birinchi.pdf"  # fayl joyida
    await db.refresh(fr)
    assert fr.status == FinalReportStatus.REJECTED and fr.reviewed_at is not None

    notes = (await db.execute(select(Notification).where(Notification.user_id == stu.id))).scalars()
    note = next(n for n in notes if n.title == fr_svc.RETURN_NOTIFICATION_TITLE)
    assert note.body and REASON in note.body and "Yangi faylni yuklang" in note.body
    log = (
        await db.execute(
            select(AuditLog).where(AuditLog.entity_id == fr.id, AuditLog.action == "return")
        )
    ).scalar_one()
    assert (log.metadata_json or {}).get("reason") == REASON

    # Baho, davomat, topshiriqlar — qaytarishdan oldin va keyin bir xil
    assert await grading.compute_breakdown(db, a42.id) == before
    # Yig'ma jild qayta tasdiqlanguncha yopiladi (mavjud qoida)
    assert await fr_svc.is_archive_unlocked(db, a42.id) is False


async def test_ruxsatlar(db: AsyncSession, storage: Path) -> None:
    ctx = await _setup(db)
    a42 = ctx["a42"]
    fr, _ = await _approved_report(db, storage, a42)
    admin = await _staff(db, UserRole.ADMIN, ["practice"])
    admin_no_perm = await _staff(db, UserRole.ADMIN, ["structure"])
    super_admin = await _staff(db, UserRole.SUPER_ADMIN, [])
    current: dict[str, User] = {"user": ctx["other_sv_user"]}
    url = f"/api/v1/final-reports/{fr.id}/return"

    async with _client(db, current) as client:
        # Boshqa rahbarning talabasi
        assert (await client.post(url, json={"reason": REASON})).status_code == 403
        # `practice` huquqisiz admin
        current["user"] = admin_no_perm
        assert (await client.post(url, json={"reason": REASON})).status_code == 403

        # Biriktirish yakunlangan: rahbar va admin — 403, Super Admin — o'tadi
        a42.status = AssignmentStatus.COMPLETED
        await db.commit()
        for user in (ctx["sv_user"], admin):
            current["user"] = user
            resp = await client.post(url, json={"reason": REASON})
            assert resp.status_code == 403, (user.role, resp.text)
        current["user"] = super_admin
        resp = await client.post(url, json={"reason": REASON})
        assert resp.status_code == 200, resp.text

        # Yakunlanmagan biriktirishda `practice` huquqli admin qaytara oladi
        a42.status = AssignmentStatus.ACTIVE
        fr.status = FinalReportStatus.APPROVED
        await db.commit()
        current["user"] = admin
        resp = await client.post(url, json={"reason": REASON})
        assert resp.status_code == 200, resp.text
        assert resp.json()["reviewer_id"] == str(admin.id)


async def test_sabab_va_holat_tekshiruvi(db: AsyncSession, storage: Path) -> None:
    ctx = await _setup(db)
    fr, _ = await _approved_report(db, storage, ctx["a42"])
    url = f"/api/v1/final-reports/{fr.id}/return"

    async with _client(db, {"user": ctx["sv_user"]}) as client:
        for body in (
            {},
            {"reason": ""},
            {"reason": "abc"},
            {"reason": "   abcd   "},
            {"reason": "x" * 1001},
        ):
            assert (await client.post(url, json=body)).status_code == 422, body
        await db.refresh(fr)
        assert fr.status == FinalReportStatus.APPROVED  # hech narsa o'zgarmadi

        fr.status = FinalReportStatus.SUBMITTED
        await db.commit()
        resp = await client.post(url, json={"reason": REASON})
        assert resp.status_code == 400
        missing = await client.post(
            f"/api/v1/final-reports/{uuid4()}/return", json={"reason": REASON}
        )
        assert missing.status_code == 404


async def test_qayta_yuklash_tarixi(db: AsyncSession, storage: Path) -> None:
    ctx = await _setup(db)
    a42 = ctx["a42"]
    fr, stu = await _approved_report(db, storage, a42)
    old_file = storage / "u" / str(stu.id) / "birinchi.pdf"
    current: dict[str, User] = {"user": ctx["sv_user"]}

    async with _client(db, current) as client:
        resp = await client.post(f"/api/v1/final-reports/{fr.id}/return", json={"reason": REASON})
        assert resp.status_code == 200

        # Talaba mavjud oqim bilan yangi fayl yuklaydi
        current["user"] = stu
        new_att = _put_file(storage, stu, "ikkinchi.pdf")
        resp = await client.post(
            f"/api/v1/final-reports/by-assignment/{a42.id}",
            json={"title": "Yakuniy hisobot (tuzatilgan)", "file_attachment": new_att},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["previous_files"] is None  # talabaga — faqat soni
        assert resp.json()["previous_files_count"] == 1
        mine = (await client.get(f"/api/v1/final-reports/by-assignment/{a42.id}")).json()
        assert mine["previous_files"] is None and mine["previous_files_count"] == 1
        assert mine["status"] == "submitted" and mine["file_attachment"]["name"] == "ikkinchi.pdf"

        # Tarixi bor hisobotni talaba o'chira olmaydi (aks holda tarix yo'qolardi)
        assert (await client.delete(f"/api/v1/final-reports/{fr.id}")).status_code == 400

        # Rahbar ro'yxatida — oldingi fayl to'liq
        current["user"] = ctx["sv_user"]
        listed = (await client.get("/api/v1/final-reports")).json()
        item = next(r for r in listed if r["id"] == str(fr.id))
        assert item["previous_files_count"] == 1
        (prev,) = item["previous_files"]
        assert prev["file_attachment"]["name"] == "birinchi.pdf"
        assert prev["status"] == "rejected" and prev["reviewer_note"] == REASON
        assert prev["title"] == "Yakuniy hisobot"
        assert prev["reviewed_at"] and prev["replaced_at"]
        assert item["assignment_status"] == "active"

    assert old_file.is_file()  # diskdagi eski fayl o'chirilmagan
    await db.refresh(fr)
    assert len(fr.previous_files or []) == 1


async def test_tarixsiz_hisobotni_ochirish_avvalgidek(db: AsyncSession, storage: Path) -> None:
    ctx = await _setup(db)
    a42 = ctx["a42"]
    stu = await _student_user(db, a42)
    fr = FinalReport(
        assignment_id=a42.id,
        title="Yakuniy hisobot",
        file_attachment=_put_file(storage, stu, "bitta.pdf"),
        status=FinalReportStatus.SUBMITTED,
    )
    db.add(fr)
    await db.commit()
    await fr_svc.delete_report(db, stu, fr.id)
    assert await db.get(FinalReport, fr.id) is None


async def test_rahbar_tasdiqlanmagan_hisobotni_qaytarmaydi_servis(db: AsyncSession) -> None:
    ctx = await _setup(db)
    with pytest.raises(HTTPException) as exc:
        await fr_svc.return_report(db, ctx["sv_user"], uuid4(), REASON)
    assert exc.value.status_code == 404


def test_eski_javob_maydonlari_ozgarmagan() -> None:
    """Eski frontend kutadigan maydonlar joyida; yangilari ixtiyoriy (standart qiymatli)."""
    old = {
        "id",
        "assignment_id",
        "student_full_name",
        "group_name",
        "practice_type_name",
        "final_grade",
        "credit_earned",
        "title",
        "file_attachment",
        "status",
        "reviewer_id",
        "reviewer_name",
        "reviewer_note",
        "submitted_at",
        "reviewed_at",
        "created_at",
        "updated_at",
    }
    fields = FinalReportRead.model_fields
    assert old <= set(fields)
    for name in set(fields) - old:
        assert not fields[name].is_required(), name
