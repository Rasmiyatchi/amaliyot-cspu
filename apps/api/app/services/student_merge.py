"""Bir xil F.I.Sh.li talabalar: topish va birlashtirish (2026-11-27, faqat super admin).

Monitoring → Muammolar: familiya + ism + otasining ismi bir xil (katta-kichik harf, apostrof
turlari va ortiqcha bo'shliqlar farqsiz) bo'lgan talabalar guruhlanadi. Ikki xil odamning ismi
bir xil bo'lishi mumkin — shuning uchun birlashtirish FAQAT qo'lda, super admin tanlovi bilan.

Birlashtirish (bitta tranzaksiya, chaqiruvchi commit qiladi):
  * ikkinchi talabaga bog'langan HAMMA yozuvlar (amaliyot biriktirishlari — davomat, topshiriq,
    kundalik, tahlil, yakuniy hisobot shular orqali —, arizalar/shartnomalar, murojaatlar,
    kunlik soatlar) asosiy talabaga ko'chadi. Jadvallar ro'yxati model metadata'sidan olinadi —
    kelajakda qo'shilgan bog'lanish ham tushib qolmaydi;
  * ikkinchi hisobga bog'langan yozuvlar (xabarlar, kirish cheklovlari, amallar tarixi…)
    asosiy hisobga ko'chadi. Sessiyalar va email tasdiq kodlari KO'CHMAYDI (xavfsizlik) —
    ikkinchi hisob bilan birga o'chadi;
  * asosiy profilda bo'sh bo'lgan email/telefon/rasm/qurilma ikkinchisidan to'ldiriladi;
  * so'ng ikkinchi talaba va uning hisobi o'chiriladi — faqat bitta profil qoladi.

To'siqlar: ikkala profilda bir xil amaliyot (tur + o'quv yili + semestr, bekor qilinmagan)
bo'lsa — birlashtirilmaydi, avval bittasi hal qilinadi (dublikat amaliyot bo'lmasin). Bir kunga
ikkalasida ham "kunlik soat" bo'lsa — asosiy profilnikisi qoladi.

HEMIS importga TEGILMAYDI (2026-11-27 talabi): import kodi va jadvallari o'zgarmaydi.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import Column, and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.base import Base
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.enums import AssignmentStatus, UserRole
from app.models.inquiry import Inquiry
from app.models.practice_application import PracticeApplication
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.student_daily_hours import StudentDailyHours
from app.models.supervisor import Supervisor
from app.models.user import User
from app.services.search_utils import normalize_term, normalized_col

#: Ro'yxatda ko'pi bilan shuncha guruh (sahifa og'irlashmasin)
MAX_GROUPS = 200

#: users.id ga bog'langan, lekin asosiy hisobga KO'CHIRILMAYDIGAN ustunlar
USER_FK_SKIP: frozenset[tuple[str, str]] = frozenset(
    {
        ("students", "user_id"),  # ikkinchi talaba yozuvining o'zi — o'chiriladi
        ("supervisors", "user_id"),  # talaba hisobi supervizor bo'lmaydi (tekshiriladi)
        # Ikkinchi hisobning ochiq sessiyalari asosiy hisobga o'tsa — o'sha qurilmalar asosiy
        # hisobga kirib qolardi. Ular hisob bilan birga o'chadi (CASCADE).
        ("refresh_tokens", "user_id"),
        ("email_verifications", "user_id"),  # eski tasdiq kodlari — kerak emas
        # Audit jurnali o'zgarmas (DB trigger'i: append-only). Hisob o'chganda actor_user_id
        # NULL bo'ladi (trigger shunga ruxsat beradi), actor_name/actor_role nusxasi qoladi.
        ("audit_logs", "actor_user_id"),
    }
)

#: Asosiy profilda bo'sh bo'lsa ikkinchisidan olinadigan talaba maydonlari
STUDENT_FILL_FIELDS = ("gender", "region", "district", "group_id")


def fk_columns(target_table: str) -> list[Column[Any]]:
    """`target_table.id` ga ishora qiluvchi barcha FK ustunlar (model metadata'sidan)."""
    cols: list[Column[Any]] = []
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name == target_table and fk.column.name == "id":
                cols.append(fk.parent)
    return cols


def _user_fk_columns() -> list[Column[Any]]:
    return [c for c in fk_columns("users") if (c.table.name, c.name) not in USER_FK_SKIP]


def name_key(last: str | None, first: str | None, middle: str | None) -> str:
    """Python'dagi kalit — `_name_key_sql` bilan bir xil qoida."""
    return " ".join(normalize_term(f"{last or ''} {first or ''} {middle or ''}").split())


def _name_key_sql() -> Any:
    full = func.concat_ws(
        " ",
        func.trim(User.last_name),
        func.trim(User.first_name),
        func.coalesce(func.trim(User.middle_name), ""),
    )
    return func.trim(func.regexp_replace(normalized_col(full), r"\s+", " ", "g"))


def _full_name(u: User) -> str:
    return " ".join(p for p in (u.last_name, u.first_name, u.middle_name) if p)


# ─── Topish ───────────────────────────────────────────────


async def find_duplicates(db: AsyncSession, limit: int = MAX_GROUPS) -> list[dict[str, Any]]:
    """Bir xil F.I.Sh.li talabalar guruhlari (har guruhda 2+ talaba)."""
    key = _name_key_sql()
    keys = [
        r[0]
        for r in (
            await db.execute(
                select(key)
                .select_from(Student)
                .join(User, User.id == Student.user_id)
                .group_by(key)
                .having(func.count(Student.id) > 1)
                .order_by(key)
                .limit(limit)
            )
        ).all()
    ]
    if not keys:
        return []

    def _count(model: Any) -> Any:
        return (
            select(model.student_id.label("sid"), func.count().label("n"))
            .group_by(model.student_id)
            .subquery()
        )

    asg, app, inq = _count(PracticeAssignment), _count(PracticeApplication), _count(Inquiry)
    rows = (
        await db.execute(
            select(
                key.label("name_key"),
                Student.id,
                Student.user_id,
                Student.hemis_id,
                Student.status,
                Student.created_at,
                User.username,
                User.last_name,
                User.first_name,
                User.middle_name,
                User.email,
                User.is_email_verified,
                User.phone,
                User.avatar_url,
                User.is_active,
                User.last_login_at,
                Group.name.label("group_name"),
                Group.course,
                Faculty.name.label("faculty_name"),
                func.coalesce(asg.c.n, 0).label("assignments"),
                func.coalesce(app.c.n, 0).label("applications"),
                func.coalesce(inq.c.n, 0).label("inquiries"),
            )
            .join(User, User.id == Student.user_id)
            .outerjoin(Group, Group.id == Student.group_id)
            .outerjoin(Direction, Direction.id == Group.direction_id)
            .outerjoin(Faculty, Faculty.id == Direction.faculty_id)
            .outerjoin(asg, asg.c.sid == Student.id)
            .outerjoin(app, app.c.sid == Student.id)
            .outerjoin(inq, inq.c.sid == Student.id)
            .where(key.in_(keys))
            .order_by(key, Student.created_at)
        )
    ).mappings()

    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        d = dict(r)
        k = d.pop("name_key")
        d["full_name"] = " ".join(
            p for p in (d["last_name"], d["first_name"], d["middle_name"]) if p
        )
        groups.setdefault(k, []).append(d)
    return [{"key": k, "students": v} for k, v in groups.items() if len(v) > 1]


# ─── Birlashtirish ────────────────────────────────────────


async def _load(db: AsyncSession, student_id: UUID) -> tuple[Student, User]:
    student = await db.get(Student, student_id)
    if not student:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Talaba topilmadi: {student_id}")
    user = await db.get(User, student.user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Talaba topilmadi: {student_id}")
    return student, user


async def _conflicts(db: AsyncSession, primary_id: UUID, secondary_id: UUID) -> list[str]:
    """Ikkala profilda ham bor bir xil amaliyot (tur + yil + semestr, bekor qilinmagan)."""
    a1, a2 = aliased(PracticeAssignment), aliased(PracticeAssignment)
    rows = (
        await db.execute(
            select(PracticeType.name, AcademicYear.name, a1.semester)
            .select_from(a1)
            .join(
                a2,
                and_(
                    a2.student_id == secondary_id,
                    a2.practice_type_id == a1.practice_type_id,
                    a2.academic_year_id == a1.academic_year_id,
                    a2.semester.is_not_distinct_from(a1.semester),
                    a2.status != AssignmentStatus.CANCELLED,
                ),
            )
            .join(PracticeType, PracticeType.id == a1.practice_type_id)
            .join(AcademicYear, AcademicYear.id == a1.academic_year_id)
            .where(a1.student_id == primary_id, a1.status != AssignmentStatus.CANCELLED)
            .distinct()
        )
    ).all()
    out = []
    for pt_name, year, sem in rows:
        label = f"{pt_name} ({year}"
        if sem is not None:
            label += f", {getattr(sem, 'value', sem)}"
        out.append(label + ")")
    return sorted(out)


def _fills(p: Student, pu: User, s: Student, su: User) -> list[str]:
    """Asosiy profilning qaysi bo'sh maydonlari ikkinchisidan to'ldiriladi."""
    out: list[str] = []
    if su.email and not (pu.email and pu.is_email_verified) and (
        su.is_email_verified or not pu.email
    ):
        out.append("email")
    if not (pu.phone or "").strip() and (su.phone or "").strip():
        out.append("phone")
    if not (pu.avatar_url or "").strip() and (su.avatar_url or "").strip():
        out.append("avatar_url")
    if not pu.device_id and su.device_id:
        out.append("device")
    for f in STUDENT_FILL_FIELDS:
        if getattr(p, f) is None and getattr(s, f) is not None:
            out.append(f)
    return out


async def plan_merge(db: AsyncSession, primary_id: UUID, secondary_id: UUID) -> dict[str, Any]:
    """Tekshiruv + nima ko'chishi (hech narsa o'zgarmaydi). `can_merge=False` — to'qnashuv bor."""
    if primary_id == secondary_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Bitta talabani o'zi bilan birlashtirib bo'lmaydi"
        )
    p, pu = await _load(db, primary_id)
    s, su = await _load(db, secondary_id)
    if pu.role != UserRole.STUDENT or su.role != UserRole.STUDENT:
        raise HTTPException(status.HTTP_409_CONFLICT, "Faqat talaba profillari birlashtiriladi")
    if name_key(pu.last_name, pu.first_name, pu.middle_name) != name_key(
        su.last_name, su.first_name, su.middle_name
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Faqat F.I.Sh. bir xil bo'lgan talabalar birlashtiriladi"
        )
    is_supervisor = (
        await db.execute(select(Supervisor.id).where(Supervisor.user_id == su.id).limit(1))
    ).scalar_one_or_none()
    if is_supervisor:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ikkinchi hisob supervizor sifatida ham ishlatiladi"
        )

    moves: dict[str, int] = {}
    for col in fk_columns("students"):
        n = (
            await db.execute(select(func.count()).select_from(col.table).where(col == s.id))
        ).scalar_one()
        if n:
            moves[col.table.name] = moves.get(col.table.name, 0) + int(n)
    for col in _user_fk_columns():
        n = (
            await db.execute(select(func.count()).select_from(col.table).where(col == su.id))
        ).scalar_one()
        if n:
            key = f"{col.table.name}.{col.name}"
            moves[key] = moves.get(key, 0) + int(n)
    dropped_days = (
        await db.execute(
            select(func.count())
            .select_from(StudentDailyHours)
            .where(
                StudentDailyHours.student_id == s.id,
                StudentDailyHours.date.in_(
                    select(StudentDailyHours.date).where(StudentDailyHours.student_id == p.id)
                ),
            )
        )
    ).scalar_one()

    conflicts = await _conflicts(db, p.id, s.id)
    return {
        "primary_id": p.id,
        "secondary_id": s.id,
        "primary_label": f"{_full_name(pu)} · {p.hemis_id}",
        "secondary_label": f"{_full_name(su)} · {s.hemis_id}",
        "moves": moves,
        "daily_hours_dropped": int(dropped_days),
        "fills": _fills(p, pu, s, su),
        "conflicts": conflicts,
        "can_merge": not conflicts,
    }


def _snapshot(s: Student, su: User) -> dict[str, Any]:
    return {
        "student_id": str(s.id),
        "user_id": str(su.id),
        "hemis_id": s.hemis_id,
        "username": su.username,
        "full_name": _full_name(su),
        "email": su.email,
        "is_email_verified": bool(su.is_email_verified),
        "phone": su.phone,
        "avatar_url": su.avatar_url,
        "status": getattr(s.status, "value", s.status),
        "group_id": str(s.group_id) if s.group_id else None,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


async def merge_students(db: AsyncSession, primary_id: UUID, secondary_id: UUID) -> dict[str, Any]:
    """Birlashtiradi (commit QILMAYDI — chaqiruvchi audit bilan birga commit qiladi).

    Qaytaradi: reja + `secondary` (o'chirilgan profil nusxasi, audit uchun).
    """
    plan = await plan_merge(db, primary_id, secondary_id)
    if plan["conflicts"]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ikkala profilda ham bir xil amaliyot bor: "
            + "; ".join(plan["conflicts"])
            + ". Avval ulardan birini bekor qiling.",
        )
    p, pu = await _load(db, primary_id)
    s, su = await _load(db, secondary_id)
    secondary_snapshot = _snapshot(s, su)
    primary_before = {"email": pu.email, "phone": pu.phone, "avatar_url": pu.avatar_url}

    # 1) Bir kunga ikkalasida ham kunlik soat bo'lsa — asosiy profilnikisi qoladi
    await db.execute(
        delete(StudentDailyHours)
        .where(
            StudentDailyHours.student_id == s.id,
            StudentDailyHours.date.in_(
                select(StudentDailyHours.date).where(StudentDailyHours.student_id == p.id)
            ),
        )
        .execution_options(synchronize_session=False)
    )
    # 2) Talabaga bog'langan barcha yozuvlar → asosiy talaba
    for col in fk_columns("students"):
        await db.execute(
            update(col.table)
            .where(col == s.id)
            .values({col.name: p.id})
            .execution_options(synchronize_session=False)
        )
    # 3) Hisobga bog'langan yozuvlar → asosiy hisob (sessiyalar/kodlar bundan mustasno)
    for col in _user_fk_columns():
        await db.execute(
            update(col.table)
            .where(col == su.id)
            .values({col.name: pu.id})
            .execution_options(synchronize_session=False)
        )

    # 4) Asosiy profilning bo'sh maydonlari (users.email unikal — avval ikkinchisidan olinadi)
    fills = set(plan["fills"])
    if "email" in fills:
        email, verified, verified_at = su.email, su.is_email_verified, su.email_verified_at
        su.email = None
        await db.flush()
        pu.email, pu.is_email_verified, pu.email_verified_at = email, verified, verified_at
    if "phone" in fills:
        pu.phone = su.phone
    if "avatar_url" in fills:
        pu.avatar_url = su.avatar_url
    if "device" in fills:
        pu.device_id, pu.device_label = su.device_id, su.device_label
        pu.device_bound_at, pu.device_info = su.device_bound_at, su.device_info
        # Server bergan qurilma cookie'si (dvc) xeshi ham — aks holda telefon qayta bloklanardi
        pu.device_cookie_hash = su.device_cookie_hash
    for f in STUDENT_FILL_FIELDS:
        if f in fills:
            setattr(p, f, getattr(s, f))
    await db.flush()

    # 5) Ikkinchi talaba va hisobi o'chiriladi (bog'lanishlar allaqachon ko'chgan)
    await db.execute(
        delete(Student).where(Student.id == s.id).execution_options(synchronize_session=False)
    )
    await db.execute(
        delete(User).where(User.id == su.id).execution_options(synchronize_session=False)
    )
    db.expunge(s)
    db.expunge(su)
    await db.flush()

    return {
        **plan,
        "secondary": secondary_snapshot,
        "primary_before": primary_before,
    }
