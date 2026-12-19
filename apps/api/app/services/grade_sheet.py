"""Baholash qaydnomasining hujjat raqami va ommaviy QR tekshiruvi (TZ 2026-12-17, B bosqichi).

- Har PDF yuklab olishda qog'ozdagi mazmun (sarlavha + jadval qatorlari) kanonik JSON'ga
  (kalitlar tartiblangan) aylantiriladi va SHA-256 xeshi olinadi.
- Shu rahbarda shu xeshli yozuv bo'lsa — o'sha raqam va token qaytariladi (bir xil mazmunni
  qayta yuklab olish yangi hujjat yaratmaydi); bo'lmasa — yangi raqam `Q-{YYYY}-{NNNNNN}`.
- Ommaviy sahifa faqat `snapshot` ni ko'rsatadi: talaba «Familiya I.», guruh, amaliyot nomi,
  ballar va baho. Ichki ID, telefon, email va to'liq ism snapshot'ga yozilmaydi.
"""

import hashlib
import json
import secrets
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import BigInteger, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import UZB_TZ
from app.core.config import settings
from app.models.grade_sheet import GRADE_SHEET_NUMBER_SEQ, GradeSheet
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.user import User
from app.schemas.grade_sheet import GradeSheetVerifyRead
from app.services import audit_log as audit

AUDIT_ACTION = "grade_sheet_generated"
AUDIT_ENTITY = "grade_sheet"
TOKEN_MAX_LENGTH = 64

#: Ballar va baho — qog'ozda ham, ommaviy sahifada ham
SCORE_FIELDS: tuple[str, ...] = (
    "attendance_score",
    "attendance_max",
    "tasks_score",
    "tasks_max",
    "report_score",
    "report_max",
    "total",
    "total_max",
    "total_mismatch",
    "grade5",
)

#: Qog'ozdagi jadval qatorida chiqadigan maydonlar — shulardan biri o'zgarsa, yangi hujjat
#: raqami beriladi. Qog'ozda chiqmaydigan maydonlar (masalan, har kuni o'zgaradigan
#: `attendance_pct`) xeshga kirmaydi — aks holda bir xil qaydnoma har kuni yangi raqam olardi.
PRINTED_FIELDS: tuple[str, ...] = (
    "assignment_id",
    "student_name",
    "direction_name",
    "direction_code",
    "group_name",
    "course",
    "practice_type_name",
    "object_name",
    "start_date",
    "end_date",
    *SCORE_FIELDS,
)

# O'zbek lotinidagi o' / g' uchun ishlatiladigan turli apostroflar
_APOSTROPHES = "'`ʻʼ‘’"


def short_name(last_name: str | None, first_name: str | None) -> str:
    """«Familiya I.» — ommaviy sahifa uchun (to'liq ism ko'rsatilmaydi).

    O'zbek lotinidagi qo'sh harflar bitta tovush: «Sh.», «Ch.», «O'.», «G'.».
    """
    last = (last_name or "").strip()
    first = (first_name or "").strip()
    if not first:
        return last
    head = first[0].upper()
    if len(first) > 1:
        nxt = first[1]
        if head in "SC" and nxt in "hH":
            head += "h"
        elif head in "OG" and nxt in _APOSTROPHES:
            head += nxt
    return f"{last} {head}." if last else f"{head}."


def _short_from_full(full_name: str | None) -> str:
    """Zaxira: «Familiya Ism» matnidan (ism bazadan alohida o'qilmagan holat uchun)."""
    last, _, first = (full_name or "").strip().partition(" ")
    return short_name(last, first)


def printed_content(
    rows: list[dict[str, Any]],
    *,
    supervisor_name: str,
    academic_year: str | None,
    semester: str | None,
) -> dict[str, Any]:
    """Qog'ozdagi mazmun: sarlavha (rahbar, o'quv yili, semestr) va jadval qatorlari.

    Sarlavha ham kiradi: aks holda bir xil qatorlar boshqa yil/semestr sarlavhasi bilan
    bosilganda tekshiruv sahifasi qog'ozdagidan boshqa yilni ko'rsatib qolardi.
    """
    return {
        "supervisor_name": supervisor_name,
        "academic_year": academic_year,
        "semester": semester,
        "rows": [{field: r.get(field) for field in PRINTED_FIELDS} for r in rows],
    }


def content_hash(content: dict[str, Any]) -> str:
    """Kanonik JSON (kalitlar tartiblangan, sana — ISO) ning SHA-256 xeshi."""
    canonical = json.dumps(
        content, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def public_snapshot(
    rows: list[dict[str, Any]],
    short_names: dict[Any, str],
    *,
    supervisor_name: str,
    academic_year: str | None,
    semester: str | None,
) -> dict[str, Any]:
    """Ommaviy sahifa ma'lumoti — faqat shu yerdagi maydonlar tashqariga chiqadi."""
    return {
        "supervisor_name": supervisor_name,
        "academic_year": academic_year,
        "semester": semester,
        "students_count": len(rows),
        "rows": [
            {
                "student": short_names.get(r.get("assignment_id"))
                or _short_from_full(r.get("student_name")),
                "group": r.get("group_name"),
                "practice": r.get("practice_type_name"),
                **{field: r.get(field) for field in SCORE_FIELDS},
                # Saqlangan nusxa javob sxemasiga doim mos bo'lsin (None emas, bool)
                "total_mismatch": bool(r.get("total_mismatch")),
            }
            for r in rows
        ],
    }


def verify_url(token: str) -> str:
    """QR kod ichidagi manzil — frontenddagi ochiq tekshiruv sahifasi."""
    return f"{settings.WEB_URL.rstrip('/')}/verify/q/{token}"


def _lock_key(supervisor_id: UUID) -> int:
    """`pg_advisory_xact_lock` uchun barqaror 64-bitli kalit (rahbar bo'yicha)."""
    digest = hashlib.sha256(f"grade_sheet:{supervisor_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


async def _student_short_names(db: AsyncSession, assignment_ids: list[Any]) -> dict[Any, str]:
    if not assignment_ids:
        return {}
    result = await db.execute(
        select(PracticeAssignment.id, User.last_name, User.first_name)
        .join(Student, Student.id == PracticeAssignment.student_id)
        .join(User, User.id == Student.user_id)
        .where(PracticeAssignment.id.in_(assignment_ids))
    )
    return {aid: short_name(last, first) for aid, last, first in result.all()}


async def issue(
    db: AsyncSession,
    *,
    user: User,
    rows: list[dict[str, Any]],
    supervisor_name: str,
    academic_year: str | None,
    semester: str | None,
    filters: dict[str, Any],
    request: Request | None = None,
) -> GradeSheet | None:
    """Qaydnoma uchun hujjat raqami va QR tokeni.

    Shu rahbarda aynan shu mazmunli hujjat bo'lsa — o'shani qaytaradi; bo'lmasa yangisini
    yaratadi va audit jurnaliga yozadi (commit — chaqiruvchida). Bo'sh qaydnoma (talaba yo'q)
    uchun hujjat yaratilmaydi — None (tekshiradigan narsa yo'q).
    """
    if not rows:
        return None
    supervisor_id = (
        await db.execute(select(Supervisor.id).where(Supervisor.user_id == user.id))
    ).scalar_one_or_none()
    if supervisor_id is None:
        return None

    content = printed_content(
        rows, supervisor_name=supervisor_name, academic_year=academic_year, semester=semester
    )
    digest = content_hash(content)

    # Bir rahbarning parallel so'rovlari (masalan, tugmani ikki marta bosish) bir xil
    # mazmunga ikki xil raqam bermasin — tranzaksiya oxirigacha rahbar bo'yicha qulf
    await db.execute(
        select(func.pg_advisory_xact_lock(literal(_lock_key(supervisor_id), BigInteger)))
    )
    existing = (
        await db.execute(
            select(GradeSheet)
            .where(GradeSheet.supervisor_id == supervisor_id, GradeSheet.content_hash == digest)
            .order_by(GradeSheet.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    seq = (await db.execute(select(GRADE_SHEET_NUMBER_SEQ.next_value()))).scalar_one()
    now = datetime.now(UZB_TZ)
    short_names = await _student_short_names(db, [r.get("assignment_id") for r in rows])
    sheet = GradeSheet(
        number=f"Q-{now.year}-{seq:06d}",
        token=secrets.token_urlsafe(16),
        supervisor_id=supervisor_id,
        created_by=user.id,
        content_hash=digest,
        snapshot=public_snapshot(
            rows,
            short_names,
            supervisor_name=supervisor_name,
            academic_year=academic_year,
            semester=semester,
        ),
        filters=filters,
        created_at=now,
    )
    db.add(sheet)
    await db.flush()
    await audit.log(
        db,
        actor=user,
        action=AUDIT_ACTION,
        entity_type=AUDIT_ENTITY,
        entity_id=sheet.id,
        summary=f"Baholash qaydnomasi yaratildi: {sheet.number} ({len(rows)} ta talaba)",
        metadata={"number": sheet.number, "students": len(rows)},
        request=request,
    )
    return sheet


async def get_public(db: AsyncSession, token: str) -> GradeSheetVerifyRead:
    """Ommaviy tekshiruv: token bo'yicha qaydnoma nusxasi; noma'lum token — 404."""
    sheet: GradeSheet | None = None
    if 0 < len(token) <= TOKEN_MAX_LENGTH:
        sheet = (
            await db.execute(select(GradeSheet).where(GradeSheet.token == token))
        ).scalar_one_or_none()
    if sheet is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hujjat topilmadi")
    return GradeSheetVerifyRead.model_validate(
        {**sheet.snapshot, "number": sheet.number, "created_at": sheet.created_at}
    )
