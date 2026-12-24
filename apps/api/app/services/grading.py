"""Yakuniy baho — 100 ballik tizim, sillabus mezonlari asosida.

Bugungacha `practice_types.grading_rules` JSONB faqat konfiguratsiya sifatida
saqlanardi — uni HECH BIR kod o'qimasdi, `final_grade` esa qo'lda PATCH qilinadigan
bo'sh son edi. Bu modul o'sha bo'shliqni to'ldiradi.

Mezon qanday baholanadi (12.07 qarori: yakuniy hisobotni biriktirilgan amaliyot
rahbari baholaydi, tizim yakunda umumiy ballni chiqaradi):

  * grader="system"  → AVTOMATIK, davomat foizidan (pastdagi shkala).
  * "tasks"/"practical" → AVTOMATIK, supervizor har topshiriqqa qo'ygan ballardan
    (Task.points_earned) — ikki marta baholash shart emas.
  * "events" (tadbirlar ishtiroki) → AVTOMATIK, "Ma'naviy-ma'rifiy" (SPIRITUAL)
    topshiriqlar ballaridan (item 8: topshiriqlar bo'limiga bog'langan, qo'lda
    takror baholash yo'q).
  * qolgani (hisobot himoyasi) → QO'LDA, `criteria_scores` JSONB da.

Davomat shkalasi — CLAUDE.md sillabusi (10 ballik mezon uchun):
    90-100% → 10 · 70-80% → 5 · 60-70% → 3 · <60% → 0
Shkala max ga NISBATAN ulush sifatida saqlanadi, chunki mezon max'i turlicha
bo'lishi mumkin (4+2 da davomat 10 ball, dala amaliyotida 20 ball).
DIQQAT: sillabusda 80-90% oralig'i ko'rsatilmagan — 0.7 (10 ballik mezonda 7)
qilib olindi, monoton bo'lishi uchun.
"""

import math
from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import today_uzb
from app.db.seed_practice_types import GRADING_4_PLUS_2
from app.models.attendance import AttendanceDay
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    TaskCategory,
    TaskStatus,
    UserRole,
)
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.supervisor import Supervisor
from app.models.task import Task, TaskTemplate
from app.models.user import User
from app.services import grading_lock
from app.services.attendance_stats import compute_percent
from app.services.grading_lock import UNLOCKED, GradingLock

# Topshiriq ballaridan avtomatik hisoblanadigan mezon kalitlari (seed'dagi nomlar).
TASK_CRITERION_KEYS = frozenset({"tasks", "practical"})
EVENT_CRITERION_KEYS = frozenset({"events", "spiritual", "event"})

# (eng kam foiz, max'dan ulush) — kamayish tartibida.
_ATTENDANCE_BANDS: list[tuple[int, float]] = [
    (90, 1.0),
    (80, 0.7),
    (70, 0.5),
    (60, 0.3),
]


def attendance_score(percent: int | None, max_points: int) -> int:
    """Davomat foizini mezon ballariga o'giradi."""
    if percent is None:
        return 0
    for threshold, share in _ATTENDANCE_BANDS:
        if percent >= threshold:
            return round(max_points * share)
    return 0


#: Mezonlari kiritilmagan amaliyot turi uchun (2026-12-17): prod'da "4+2 | MaxP: surdotarjimonlik
#: faoliyati" turida `grading_rules = {}` edi — jami 0 / maksimum 0 chiqib, yakunlash 0 ball
#: yozardi. Foydalanuvchi qarori: barcha amaliyotlar uchun bitta baholash — standart 4+2
#: mezonlari (seed bilan bir xil). Mezoni bor turlarga ta'sir qilmaydi.
DEFAULT_CRITERIA: tuple[dict[str, Any], ...] = tuple(GRADING_4_PLUS_2["criteria"])


def _criteria_of(pt: PracticeType) -> list[dict[str, Any]]:
    rules = pt.grading_rules or {}
    criteria = [
        c for c in (rules.get("criteria") or []) if isinstance(c, dict) and c.get("key")
    ]
    return criteria or [dict(c) for c in DEFAULT_CRITERIA]


#: Universitet qoidasi: kredit uchun kamida 60% (100 ballikda 60 ball).
DEFAULT_PASS_SHARE = 0.6


def _min_total(pt: PracticeType, max_total: int) -> int:
    """Kredit chegarasi. Turda belgilanmagan (0/None) bo'lsa — maksimumning 60%.

    Ilgari belgilanmagan turda `finalize` hech qachon kredit bermasdi.
    """
    configured = int((pt.grading_rules or {}).get("min_total") or 0)
    if configured > 0:
        return configured
    return math.ceil(max_total * DEFAULT_PASS_SHARE) if max_total > 0 else 0


def is_auto(criterion: dict[str, Any]) -> bool:
    key = str(criterion.get("key", ""))
    return (
        criterion.get("grader") == "system"
        or key in TASK_CRITERION_KEYS
        or key in EVENT_CRITERION_KEYS
    )


#: HEMIS bahosi (TZ 2026-12-17, 3.4): (eng kam foiz, baho) — kamayish tartibida.
#: Qaydnoma shablonidagi "Baholash shkalasi" izohi shu bilan bir xil yozilgan.
GRADE5_SCALE: tuple[tuple[int, int], ...] = ((90, 5), (70, 4), (60, 3))
#: 59% va undan past — 0 (foydalanuvchi qarori; "2 (qoniqarsiz)" kerak bo'lsa — shu yerda)
FAIL_GRADE = 0

#: Baholash muddati o'tgach baholanmay qolgan qo'lda qo'yiladigan mezon izohi (2026-12-23)
UNGRADED_AFTER_DEADLINE = "Muddatda baholanmagan — 0 ball"


def grade5(total: int | None, max_total: int) -> int | None:
    """Umumiy ballni HEMIS bahosiga o'giradi: 90/70/60 % → 5/4/3, qolgani — FAIL_GRADE.

    Maksimumi 100 bo'lmagan tur foizga keltiriladi; taqqoslash butun sonlarda
    (`total * 100 >= foiz * max_total`) — yaxlitlash xatosisiz. Ball yo'q yoki maksimum 0
    bo'lsa — None (qaydnomada "—").
    """
    if total is None or max_total <= 0:
        return None
    for min_percent, grade in GRADE5_SCALE:
        if total * 100 >= min_percent * max_total:
            return grade
    return FAIL_GRADE


async def compute_breakdown(db: AsyncSession, assignment_id: UUID) -> dict[str, Any]:
    """Mezonlar bo'yicha ball tarkibi. Hech nima saqlamaydi — faqat hisoblaydi.

    Mantiq bitta joyda — `compute_breakdowns` (qaydnoma ham shundan foydalanadi).
    """
    result = (await compute_breakdowns(db, [assignment_id])).get(assignment_id)
    if result is not None:
        return result
    if not await db.get(PracticeAssignment, assignment_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {assignment_id}")
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Amaliyot turi topilmadi")


async def compute_breakdowns(
    db: AsyncSession, assignment_ids: Sequence[UUID]
) -> dict[UUID, dict[str, Any]]:
    """Bir nechta biriktirishning ball tarkibi (`compute_breakdown` bilan aynan bir xil natija).

    Har biriktirish uchun alohida so'rov (N+1) o'rniga 5 ta umumiy so'rov — qaydnoma uchun.
    Topilmagan biriktirish (yoki uning turi) natijaga kirmaydi. Hech nima saqlamaydi.
    """
    ids = list(dict.fromkeys(assignment_ids))
    if not ids:
        return {}
    assignments = (
        (await db.execute(select(PracticeAssignment).where(PracticeAssignment.id.in_(ids))))
        .scalars()
        .all()
    )
    if not assignments:
        return {}
    found = [a.id for a in assignments]
    types = {
        pt.id: pt
        for pt in (
            await db.execute(
                select(PracticeType).where(
                    PracticeType.id.in_({a.practice_type_id for a in assignments})
                )
            )
        )
        .scalars()
        .all()
    }

    # Davomat — faqat bugungacha (Toshkent) bo'lgan kunlar: oldindan yashil qilingan KELAJAK
    # kunlar bahoni oshirmasin; maxraj ham bugungacha.
    today = today_uzb()
    # Rahbar baholash qulfi (2026-12-23): muddat o'tgan bo'lsa baholanmagan qo'lda qo'yiladigan
    # mezon 0; cheklov va muddat holati javobda (sahifa tugmalarni yopadi)
    locks = await grading_lock.lock_states(db, assignments, today=today)
    att: dict[UUID, dict[str, int]] = {
        aid: {s.value: 0 for s in AttendanceDayStatus} for aid in found
    }
    for aid, st, cnt in (
        await db.execute(
            select(
                AttendanceDay.assignment_id, AttendanceDay.status, func.count(AttendanceDay.id)
            )
            .where(AttendanceDay.assignment_id.in_(found), AttendanceDay.date <= today)
            .group_by(AttendanceDay.assignment_id, AttendanceDay.status)
        )
    ).all():
        att[aid][st.value] = cnt

    # O'quv topshiriqlar ballari (category != SPIRITUAL va status == APPROVED)
    task_earned: dict[UUID, int] = {
        aid: int(earned)
        for aid, earned in (
            await db.execute(
                select(Task.assignment_id, func.coalesce(func.sum(Task.points_earned), 0))
                .join(TaskTemplate, TaskTemplate.id == Task.template_id)
                .where(
                    Task.assignment_id.in_(found),
                    TaskTemplate.category != TaskCategory.SPIRITUAL,
                    Task.status == TaskStatus.APPROVED,
                )
                .group_by(Task.assignment_id)
            )
        ).all()
    }

    # Ma'naviy topshiriqlar ballari (category == SPIRITUAL va status == APPROVED)
    spiritual_earned: dict[UUID, int] = {
        aid: int(earned)
        for aid, earned in (
            await db.execute(
                select(
                    Task.assignment_id,
                    func.coalesce(
                        func.sum(func.coalesce(Task.points_earned, TaskTemplate.points)), 0
                    ),
                )
                .join(TaskTemplate, TaskTemplate.id == Task.template_id)
                .where(
                    Task.assignment_id.in_(found),
                    TaskTemplate.category == TaskCategory.SPIRITUAL,
                    Task.status == TaskStatus.APPROVED,
                )
                .group_by(Task.assignment_id)
            )
        ).all()
    }

    out: dict[UUID, dict[str, Any]] = {}
    for asn in assignments:
        pt = types.get(asn.practice_type_id)
        if pt is None:
            continue
        out[asn.id] = _breakdown(
            asn,
            pt,
            att[asn.id],
            task_earned.get(asn.id, 0),
            spiritual_earned.get(asn.id, 0),
            today,
            lock=locks.get(asn.id, UNLOCKED),
        )
    return out


def _breakdown(
    asn: PracticeAssignment,
    pt: PracticeType,
    att: dict[str, int],
    task_earned: int,
    spiritual_earned: int,
    today: date,
    *,
    lock: GradingLock = UNLOCKED,
) -> dict[str, Any]:
    """Bitta biriktirishning ball tarkibi — so'rovlar natijasidan (sof funksiya).

    Baholash muddati o'tgan bo'lsa (`lock.deadline_passed`) baholanmagan qo'lda qo'yiladigan
    mezon 0 deb hisoblanadi (`auto_zero`) — qaydnoma shu holatda yakuniy bo'ladi.
    """
    att_percent = compute_percent(
        green=att["green"],
        record_total=sum(att.values()),
        start=asn.start_date,
        end=asn.end_date,
        weekdays=asn.required_weekdays,
        upto=today,
    )

    manual = asn.criteria_scores or {}
    out: list[dict[str, Any]] = []
    for c in _criteria_of(pt):
        key = str(c["key"])
        cmax = int(c.get("max") or 0)
        entry: dict[str, Any] = {
            "key": key,
            "name": c.get("name") or key,
            "max": cmax,
            "grader": c.get("grader"),
            "auto": is_auto(c),
            "auto_zero": False,
        }
        if c.get("grader") == "system":
            entry["score"] = attendance_score(att_percent, cmax)
            entry["detail"] = (
                f"{att_percent}% davomat" if att_percent is not None else "Davomat ma'lumoti yo'q"
            )
        elif key in TASK_CRITERION_KEYS:
            # Topshiriqlardan to'plangan ballarning aniq yig'indisi (max: cmax) —
            # proportsiya ishlatilmaydi
            entry["score"] = min(task_earned, cmax)
            entry["detail"] = f"O'quv topshiriqlari: {task_earned}/{cmax} ball"
        elif key in EVENT_CRITERION_KEYS:
            # Tadbirlar ishtiroki — "Ma'naviy-ma'rifiy" (SPIRITUAL) topshiriqlar
            # ballaridan avtomatik (item 8: qo'lda takror baholash yo'q).
            entry["score"] = min(spiritual_earned, cmax)
            entry["detail"] = (
                f"Ma'naviy-ma'rifiy topshiriqlar: {spiritual_earned}/{cmax} ball"
            )
        else:
            score = manual.get(key)
            if score is None and lock.deadline_passed:
                entry["score"] = 0
                entry["detail"] = UNGRADED_AFTER_DEADLINE
                entry["auto_zero"] = True
            else:
                entry["score"] = int(score) if score is not None else None
                entry["detail"] = None
        out.append(entry)

    missing = [c["key"] for c in out if c["score"] is None]
    total = sum(c["score"] or 0 for c in out)
    max_total = sum(c["max"] for c in out)
    min_total = _min_total(pt, max_total)

    return {
        "assignment_id": str(asn.id),
        "practice_type_name": pt.name,
        "criteria": out,
        "total": total,
        "max_total": max_total,
        "min_total": min_total,
        "passed": total >= min_total if min_total else None,
        "missing_criteria": missing,
        "complete": not missing,
        "attendance_percent": att_percent,
        "final_grade": asn.final_grade,
        "credit_earned": asn.credit_earned,
        "status": asn.status.value,
        **lock.to_dict(),
    }


# ─── Baholash qaydnomasi ustunlari (TZ 2026-12-17, 3.2–3.4) ─────────────

#: Qaydnoma ball ustunlari: davomat · topshiriqlar · hisobot
QAYDNOMA_COLUMNS: tuple[str, ...] = ("attendance", "tasks", "report")

#: Ball hisoblab bo'lmaganda (biriktirish yoki turi topilmadi) — hamma ustun "—"
EMPTY_QAYDNOMA_SCORES: dict[str, Any] = {
    **{f"{col}_{part}": None for col in QAYDNOMA_COLUMNS for part in ("score", "max")},
    "total": None,
    "total_max": None,
    "total_mismatch": False,
    "grade5": None,
}


def qaydnoma_column(criterion: dict[str, Any]) -> str:
    """Mezon qaysi ustunga tushadi: `grader == "system"` — davomat; topshiriq va tadbir
    mezonlari — topshiriqlar; qolgani (qo'lda qo'yiladigan) — hisobot.
    `compute_breakdown` dagi tartib bilan bir xil."""
    if criterion.get("grader") == "system":
        return "attendance"
    key = str(criterion.get("key", ""))
    if key in TASK_CRITERION_KEYS or key in EVENT_CRITERION_KEYS:
        return "tasks"
    return "report"


def qaydnoma_scores(breakdown: dict[str, Any]) -> dict[str, Any]:
    """`compute_breakdown` natijasidan qaydnoma ballari — QAYTA HISOBLAMAYDI, faqat yig'adi.

    - `<ustun>_score` / `<ustun>_max` — ustundagi mezonlar yig'indisi; birorta mezon
      baholanmagan bo'lsa ball None ("—").
    - `total` — yakunlangan bo'lsa `final_grade`; yakunlanmagan, lekin barcha mezonlar
      baholangan bo'lsa hisoblangan jami; aks holda None.
    - `total_mismatch` — yakunlangandan keyin ballar o'zgargan (qayta yakunlash kerak).
    - `grade5` — HEMIS bahosi (`grade5`).
    """
    out: dict[str, Any] = {}
    for col in QAYDNOMA_COLUMNS:
        items = [c for c in breakdown["criteria"] if qaydnoma_column(c) == col]
        out[f"{col}_max"] = sum(int(c["max"]) for c in items) if items else None
        out[f"{col}_score"] = (
            None
            if not items or any(c["score"] is None for c in items)
            else sum(int(c["score"]) for c in items)
        )

    max_total = int(breakdown["max_total"])
    missing = bool(breakdown["missing_criteria"])
    final = breakdown.get("final_grade")
    total: int | None
    if final is not None:
        total = int(final)
        mismatch = missing or int(breakdown["total"]) != total
    elif not missing:
        total = int(breakdown["total"])
        mismatch = False
    else:
        total = None
        mismatch = False
    out.update(
        total=total,
        total_max=max_total or None,
        total_mismatch=mismatch,
        grade5=grade5(total, max_total),
    )
    return out


async def authorize(db: AsyncSession, assignment_id: UUID, user: User) -> PracticeAssignment:
    """Admin/Super Admin — hammasi. Supervizor — faqat o'ziga biriktirilgan talaba."""
    asn = await db.get(PracticeAssignment, assignment_id)
    if not asn:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {assignment_id}")
    if user.role == UserRole.SUPER_ADMIN:
        return asn
    if user.role == UserRole.ADMIN:
        if "practice" not in (user.permissions or []):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Baholashga ruxsat yo'q")
        from app.services.scoping import assert_assignment_access

        await assert_assignment_access(db, user, assignment_id)
        return asn
    if user.role != UserRole.SUPERVISOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Baholashga ruxsat yo'q")
    owns = (
        await db.execute(
            select(Supervisor.id).where(
                Supervisor.id == asn.supervisor_id, Supervisor.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if not owns:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu talaba sizga biriktirilmagan")
    return asn


async def authorize_write(db: AsyncSession, assignment_id: UUID, user: User) -> PracticeAssignment:
    """`authorize` + rahbar uchun qulf (2026-12-23): kirishi cheklangan talaba yoki baholash
    muddati o'tgan bo'lsa amaliyot rahbari baholay olmaydi."""
    asn = await authorize(db, assignment_id, user)
    await grading_lock.assert_supervisor_can_grade(db, user, asn)
    return asn


async def set_criterion_score(
    db: AsyncSession, assignment_id: UUID, key: str, score: int, user: User
) -> dict[str, Any]:
    """Qo'lda baholanadigan mezonga ball qo'yadi."""
    asn = await authorize_write(db, assignment_id, user)
    if asn.status == AssignmentStatus.CANCELLED:
        # finalize ham rad etadi — bekor qilingan amaliyotga ball yig'ilib qolmasin
        raise HTTPException(status.HTTP_409_CONFLICT, "Bekor qilingan amaliyotni baholab bo'lmaydi")
    pt = await db.get(PracticeType, asn.practice_type_id)
    if not pt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Amaliyot turi topilmadi")

    criterion = next((c for c in _criteria_of(pt) if str(c["key"]) == key), None)
    if not criterion:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Bunday mezon yo'q: {key}")
    if is_auto(criterion):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{criterion.get('name') or key}' avtomatik hisoblanadi — qo'lda qo'yib bo'lmaydi",
        )
    cmax = int(criterion.get("max") or 0)
    if not 0 <= score <= cmax:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Ball 0 va {cmax} oralig'ida bo'lishi kerak"
        )

    # JSONB — o'rnida o'zgartirish SQLAlchemy tomonidan sezilmaydi, qayta tayinlaymiz.
    asn.criteria_scores = {**(asn.criteria_scores or {}), key: score}
    await db.commit()
    return await compute_breakdown(db, assignment_id)


async def finalize_grade(db: AsyncSession, assignment_id: UUID, user: User) -> dict[str, Any]:
    """Amaliyotni yakunlaydi: umumiy ballni chiqaradi va kredit holatini belgilaydi."""
    await authorize_write(db, assignment_id, user)
    breakdown = await compute_breakdown(db, assignment_id)

    if breakdown["missing_criteria"]:
        names = [
            c["name"] for c in breakdown["criteria"] if c["key"] in breakdown["missing_criteria"]
        ]
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Avval barcha mezonlarni baholang: {', '.join(names)}",
        )

    asn = await db.get(PracticeAssignment, assignment_id)
    if not asn:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {assignment_id}")
    if asn.status == AssignmentStatus.CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bekor qilingan amaliyotni baholab bo'lmaydi")

    total = int(breakdown["total"])
    min_total = int(breakdown["min_total"])
    asn.final_grade = total
    asn.credit_earned = total >= min_total if min_total else False
    asn.status = AssignmentStatus.COMPLETED
    await db.commit()

    return await compute_breakdown(db, assignment_id)
