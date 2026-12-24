"""Amaliyot rahbari uchun baholash qulfi (2026-12-23).

Ikki sabab bilan rahbar talabani baholay olmaydi (topshiriq/kundalik/dars tahlilini
tasdiqlash yoki rad etish, yakuniy hisobotni ko'rib chiqish yoki qaytarish, hisobot bali,
yakunlash, talaba ishlariga fayl biriktirish yoki o'chirish):

1. **Talabaning kirishi cheklangan** — «Kirish cheklangan» rejimidagi, hozir amaldagi cheklov
   (shaxsan yoki guruhi orqali; login'dagi bilan bir xil ustunlik: shaxsiy cheklov
   guruhnikidan ustun). «Texnik ishlar» rejimi hisoblanmaydi. Cheklov bekor qilinsa yoki
   muddati tugasa — baholash o'z-o'zidan ochiladi.
2. **Baholash muddati o'tgan** — Super Admin sozlamada yoqadi. Muddat har biriktirish uchun:
   - Super Admin shu talaba uchun uzaytirgan bo'lsa — o'sha sana;
   - semestr uchun aniq sana qo'yilgan va amaliyot shu sanagacha tugagan bo'lsa (bir yil
     ichida) — o'sha sana (masalan, kuzgi semestr — 30.01);
   - aks holda — amaliyot tugash sanasi + N kun. Sozlama yoqilishidan oldin tugagan
     amaliyotlar uchun N kun yoqilgan kundan hisoblanadi (birdaniga yopilib qolmasin).
   Muddat kuni ham kiradi: «30.01 gacha» — 30.01 kuni ham baholash mumkin.
   Muddat o'tgach qaydnomada baholanmagan qo'lda qo'yiladigan mezonlar 0 deb hisoblanadi.

Qulf FAQAT amaliyot rahbari (supervizor) uchun: admin va Super Admin baholay oladi.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import today_uzb
from app.models.access_restriction import AccessRestriction
from app.models.enums import RestrictionMode, RestrictionTarget, Semester, UserRole
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.services.access_restriction import effective_clause
from app.services.semester_period import effective_semester

#: `system_settings.extra` ichidagi kalit (migratsiyasiz, boshqa muddat sozlamalari kabi)
GRADING_DEADLINE_KEY = "supervisor_grading_deadline"
DEFAULT_DEADLINE_DAYS = 14
MAX_DEADLINE_DAYS = 365
#: Semestr sanasi faqat shu oraliqda tugagan amaliyotga qo'llanadi: o'tgan yilgi eski sana
#: (yangilanmay qolgan) yangi amaliyotni darhol yopib qo'ymasin, kelgusi yil sanasi esa eski
#: amaliyotni qayta ochmasin
FIXED_DATE_WINDOW_DAYS = 366
IN_CHUNK = 5000

RESTRICTED_DETAIL = "Talabaning tizimga kirishi cheklangan — amaliyot rahbari uchun baholash yopiq"
DEADLINE_DETAIL = (
    "Baholash muddati {deadline} da tugagan — baholash yopiq. "
    "Muddatni uzaytirish uchun Super Admin'ga murojaat qiling"
)


@dataclass(frozen=True)
class DeadlineConfig:
    enabled: bool = False
    days: int = DEFAULT_DEADLINE_DAYS
    fall_date: date | None = None
    spring_date: date | None = None
    #: Sozlama oxirgi marta yoqilgan kun — undan oldin tugagan amaliyotlar uchun hisob boshi
    enabled_on: date | None = None


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def deadline_config(s: SystemSettings | None) -> DeadlineConfig:
    """`extra` dan sozlama; kalit yo'q yoki buzuq bo'lsa — standart (o'chirilgan)."""
    raw = ((getattr(s, "extra", None) or {}) if s is not None else {}).get(GRADING_DEADLINE_KEY)
    cfg = raw if isinstance(raw, dict) else {}
    days = cfg.get("days")
    if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= MAX_DEADLINE_DAYS:
        days = DEFAULT_DEADLINE_DAYS
    return DeadlineConfig(
        enabled=cfg.get("enabled") is True,
        days=days,
        fall_date=_parse_date(cfg.get("fall_date")),
        spring_date=_parse_date(cfg.get("spring_date")),
        enabled_on=_parse_date(cfg.get("enabled_on")),
    )


def default_deadline(
    *,
    start_date: date,
    end_date: date,
    semester: Semester | str | None,
    cfg: DeadlineConfig,
) -> date | None:
    """Sozlamadan chiqadigan muddat (Super Admin uzaytirishisiz). O'chirilgan bo'lsa — None."""
    if not cfg.enabled:
        return None
    sem = effective_semester(semester, start_date, end_date)
    fixed = (
        cfg.fall_date
        if sem == Semester.FALL
        else cfg.spring_date
        if sem == Semester.SPRING
        else None
    )
    if fixed is not None and end_date <= fixed <= end_date + timedelta(FIXED_DATE_WINDOW_DAYS):
        return fixed
    base = max(end_date, cfg.enabled_on) if cfg.enabled_on else end_date
    return base + timedelta(days=cfg.days)


def deadline_for(
    *,
    start_date: date,
    end_date: date,
    semester: Semester | str | None,
    override: date | None,
    cfg: DeadlineConfig,
) -> date | None:
    """Biriktirishning baholash muddati: uzaytirilgan bo'lsa — o'sha, aks holda sozlamadan.
    Sozlama o'chirilgan bo'lsa — muddat yo'q (uzaytirish ham ta'sir qilmaydi)."""
    if not cfg.enabled:
        return None
    if override is not None:
        return override
    return default_deadline(start_date=start_date, end_date=end_date, semester=semester, cfg=cfg)


def deadline_passed(deadline: date | None, today: date) -> bool:
    return deadline is not None and today > deadline


@dataclass(frozen=True)
class GradingLock:
    deadline: date | None
    deadline_passed: bool
    student_restricted: bool

    @property
    def supervisor_locked(self) -> bool:
        return self.student_restricted or self.deadline_passed

    def to_dict(self) -> dict[str, Any]:
        return {
            "grading_deadline": self.deadline,
            "grading_deadline_passed": self.deadline_passed,
            "student_restricted": self.student_restricted,
        }


UNLOCKED = GradingLock(deadline=None, deadline_passed=False, student_restricted=False)


async def load_config(db: AsyncSession) -> DeadlineConfig:
    from app.services import system_settings as settings_svc

    return deadline_config(await settings_svc.ensure_settings(db))


async def restricted_students(db: AsyncSession, student_ids: Iterable[UUID]) -> set[UUID]:
    """Kirishi «Kirish cheklangan» rejimida cheklangan talabalar (Student.id).

    `access_restriction.find_active_for_user` bilan bir xil tanlov: amaldagi cheklovlar
    orasidan shaxsiysi guruhnikidan ustun, keyin eng yangisi; tanlangani «restricted»
    rejimida bo'lsa — talaba cheklangan.
    """
    ids = list(dict.fromkeys(student_ids))
    out: set[UUID] = set()
    for i in range(0, len(ids), IN_CHUNK):
        chunk = ids[i : i + IN_CHUNK]
        students = (
            await db.execute(
                select(Student.id, Student.user_id, Student.group_id).where(Student.id.in_(chunk))
            )
        ).all()
        if not students:
            continue
        user_ids = {s.user_id for s in students}
        group_ids = {s.group_id for s in students if s.group_id is not None}
        conditions = [AccessRestriction.user_id.in_(user_ids)]
        if group_ids:
            conditions.append(AccessRestriction.group_id.in_(group_ids))
        restrictions = (
            (
                await db.execute(
                    select(AccessRestriction).where(*effective_clause(), or_(*conditions))
                )
            )
            .scalars()
            .all()
        )
        if not restrictions:
            continue
        by_user: dict[UUID, list[AccessRestriction]] = {}
        by_group: dict[UUID, list[AccessRestriction]] = {}
        for r in restrictions:
            if r.target_type == RestrictionTarget.USER and r.user_id is not None:
                by_user.setdefault(r.user_id, []).append(r)
            elif r.target_type == RestrictionTarget.GROUP and r.group_id is not None:
                by_group.setdefault(r.group_id, []).append(r)
        for s in students:
            candidates = by_user.get(s.user_id) or (
                by_group.get(s.group_id, []) if s.group_id is not None else []
            )
            if not candidates:
                continue
            chosen = max(candidates, key=lambda r: r.created_at)
            if chosen.mode == RestrictionMode.RESTRICTED:
                out.add(s.id)
    return out


async def lock_states(
    db: AsyncSession,
    assignments: Sequence[PracticeAssignment],
    *,
    cfg: DeadlineConfig | None = None,
    today: date | None = None,
) -> dict[UUID, GradingLock]:
    """Har biriktirishning qulf holati (rolga bog'liq emas — kimga ta'sir qilishi chaqiruvchida)."""
    if not assignments:
        return {}
    cfg = cfg if cfg is not None else await load_config(db)
    today = today or today_uzb()
    restricted = await restricted_students(db, [a.student_id for a in assignments])
    out: dict[UUID, GradingLock] = {}
    for a in assignments:
        deadline = deadline_for(
            start_date=a.start_date,
            end_date=a.end_date,
            semester=a.semester,
            override=a.grading_deadline_override,
            cfg=cfg,
        )
        out[a.id] = GradingLock(
            deadline=deadline,
            deadline_passed=deadline_passed(deadline, today),
            student_restricted=a.student_id in restricted,
        )
    return out


async def lock_for(db: AsyncSession, assignment: PracticeAssignment) -> GradingLock:
    return (await lock_states(db, [assignment]))[assignment.id]


async def _load_assignments(
    db: AsyncSession, assignment_ids: Iterable[UUID]
) -> list[PracticeAssignment]:
    ids = list(dict.fromkeys(assignment_ids))
    rows: list[PracticeAssignment] = []
    for i in range(0, len(ids), IN_CHUNK):
        rows.extend(
            (
                await db.execute(
                    select(PracticeAssignment).where(
                        PracticeAssignment.id.in_(ids[i : i + IN_CHUNK])
                    )
                )
            )
            .scalars()
            .all()
        )
    return rows


async def attach_lock_info(db: AsyncSession, items: list[dict[str, Any]]) -> None:
    """Biriktirish qatorlariga (`PracticeAssignmentRead` uchun) qulf ma'lumotini qo'shadi:
    muddat, o'tganmi, talaba cheklanganmi, Super Admin uzaytirgan sana va sozlamadagi muddat."""
    if not items:
        return
    rows = await _load_assignments(db, [i["id"] for i in items])
    cfg = await load_config(db)
    locks = await lock_states(db, rows, cfg=cfg)
    by_id = {a.id: a for a in rows}
    for item in items:
        a = by_id.get(item["id"])
        if a is None:
            continue
        item.update(locks[a.id].to_dict())
        item["grading_deadline_override"] = a.grading_deadline_override
        item["grading_deadline_default"] = default_deadline(
            start_date=a.start_date, end_date=a.end_date, semester=a.semester, cfg=cfg
        )


def raise_if_locked(lock: GradingLock) -> None:
    if lock.student_restricted:
        raise HTTPException(status.HTTP_403_FORBIDDEN, RESTRICTED_DETAIL)
    if lock.deadline_passed and lock.deadline is not None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, DEADLINE_DETAIL.format(deadline=f"{lock.deadline:%d.%m.%Y}")
        )


async def assert_supervisor_can_grade(
    db: AsyncSession, user: User, assignment: PracticeAssignment | UUID
) -> None:
    """Amaliyot rahbari uchun qulf tekshiruvi (boshqa rollar — o'tadi). Egalik tekshiruvi
    chaqiruvchida (avval) bajariladi."""
    if user.role != UserRole.SUPERVISOR:
        return
    asn = assignment if isinstance(assignment, PracticeAssignment) else None
    if asn is None:
        asn = await db.get(PracticeAssignment, assignment)
        if asn is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Biriktirish topilmadi")
    raise_if_locked(await lock_for(db, asn))
