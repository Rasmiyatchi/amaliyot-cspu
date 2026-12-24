"""Davomat nazorati (2026-11-26): past davomatli talabalar — Super Admin'ga ogohlantirish.

Qoida: faol amaliyotda bugungacha davomat foizi (davomat jadvali/dashboard bilan bir xil formula)
sozlamadagi chegaradan (standart 60%) PAST bo'lsa — ogohlantirish. Hali boshlanmagan amaliyot
(foizi hisoblab bo'lmaydi) ogohlantirish bermaydi.

Kirish FAQAT Super Admin tasdiqlagandan keyin cheklanadi — mavjud `AccessRestriction` mexanizmi
orqali (login va har bir so'rov 423). Avtomatik cheklov YO'Q. Cheklov "Kirish cheklovlari"
sahifasidan avvalgidek bekor qilinadi.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access_restriction import AccessRestriction
from app.models.attendance import AttendanceDay
from app.models.enums import AttendanceDayStatus, RestrictionMode, RestrictionTarget
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.user import User
from app.services import access_restriction as restriction_svc
from app.services import attendance_dashboard as dashboard_svc
from app.services import excel_reports
from app.services import system_settings as settings_svc

DEFAULT_MESSAGE = (
    "Amaliyotdagi davomatingiz {threshold}% dan past bo'lgani sababli tizimga kirish vaqtincha "
    "cheklandi. Fakultet amaliyot bo'limiga murojaat qiling."
)


def select_low(rows: list[dict[str, Any]], threshold: int) -> list[dict[str, Any]]:
    """Chegaradan past (qat'iy kichik), foizi hisoblanadigan biriktirishlar; eng pasti birinchi."""
    low = [r for r in rows if r["percent"] is not None and r["percent"] < threshold]
    return sorted(low, key=lambda r: (r["percent"], str(r.get("assignment_id"))))


async def _details(db: AsyncSession, assignment_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    if not assignment_ids:
        return {}
    red = (
        select(AttendanceDay.assignment_id, func.count().label("red_count"))
        .where(AttendanceDay.status == AttendanceDayStatus.RED)
        .group_by(AttendanceDay.assignment_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(
                PracticeAssignment.id.label("assignment_id"),
                Student.user_id,
                Student.hemis_id.label("student_hemis_id"),
                func.concat(
                    func.coalesce(User.last_name, ""), " ", func.coalesce(User.first_name, "")
                ).label("student_full_name"),
                User.last_name.label("student_last_name"),
                User.first_name.label("student_first_name"),
                User.middle_name.label("student_middle_name"),
                PracticeType.name.label("practice_type_name"),
                PracticeAssignment.start_date,
                PracticeAssignment.end_date,
                func.coalesce(red.c.red_count, 0).label("red_count"),
            )
            .join(Student, Student.id == PracticeAssignment.student_id)
            .join(User, User.id == Student.user_id)
            .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
            .outerjoin(red, red.c.assignment_id == PracticeAssignment.id)
            .where(PracticeAssignment.id.in_(assignment_ids))
        )
    ).mappings()
    return {r["assignment_id"]: dict(r) for r in rows}


async def _active_restrictions(
    db: AsyncSession, user_ids: set[UUID], group_ids: set[UUID]
) -> tuple[dict[UUID, UUID], dict[UUID, UUID]]:
    """Amaldagi cheklovlar: (user_id → restriction_id, group_id → restriction_id)."""
    if not user_ids and not group_ids:
        return {}, {}
    now = datetime.now(UTC)
    rows = (
        await db.execute(
            select(
                AccessRestriction.id, AccessRestriction.user_id, AccessRestriction.group_id
            ).where(
                AccessRestriction.is_active.is_(True),
                or_(AccessRestriction.ends_at.is_(None), AccessRestriction.ends_at > now),
                or_(
                    AccessRestriction.user_id.in_(user_ids or [None]),
                    AccessRestriction.group_id.in_(group_ids or [None]),
                ),
            )
        )
    ).all()
    by_user = {r.user_id: r.id for r in rows if r.user_id}
    by_group = {r.group_id: r.id for r in rows if r.group_id}
    return by_user, by_group


async def list_warnings(db: AsyncSession) -> dict[str, Any]:
    settings = await settings_svc.ensure_settings(db)
    enabled, threshold = settings_svc.attendance_control(settings)
    if not enabled:
        return {"enabled": False, "threshold": threshold, "items": []}

    rows = await dashboard_svc.load_rows(db, scope="active")
    low = select_low(rows, threshold)
    details = await _details(db, [r["assignment_id"] for r in low])
    by_user, by_group = await _active_restrictions(
        db,
        {d["user_id"] for d in details.values()},
        {r["group_id"] for r in low if r["group_id"]},
    )
    items: list[dict[str, Any]] = []
    for r in low:
        d = details.get(r["assignment_id"])
        if not d:
            continue
        restriction_id = by_user.get(d["user_id"]) or (
            by_group.get(r["group_id"]) if r["group_id"] else None
        )
        items.append(
            {
                **d,
                "student_id": r["student_id"],
                "group_name": r["group_name"],
                "course": r["course"],
                "direction_name": r["direction_name"],
                "faculty_name": r["faculty_name"],
                "percent": r["percent"],
                "green_days": r["green_to_date"],
                "expected_days": r["expected_days"],
                "restricted": restriction_id is not None,
                "restriction_id": restriction_id,
            }
        )
    return {"enabled": True, "threshold": threshold, "items": items}


#: Excel ustunlari (2026-12-23): ro'yxatni boshqa kanal (Telegram) orqali e'lon qilish uchun —
#: F.I.Sh. to'liq (otasining ismi bilan), fakultet, yo'nalish, kurs, guruh. HEMIS ID va telefon
#: yozilmaydi: fayl tarqatiladi.
WARNINGS_XLSX_COLUMNS: tuple[excel_reports.Column, ...] = (
    excel_reports.Column("Talaba (F.I.Sh.)", max_width=45),
    excel_reports.Column("Fakultet", max_width=40),
    excel_reports.Column("Yo'nalish", max_width=45),
    excel_reports.Column("Kurs", max_width=6),
    excel_reports.Column("Guruh", max_width=16),
    excel_reports.Column("Amaliyot turi", max_width=35),
    excel_reports.Column("Davomat", number_format="0%", max_width=10),
    excel_reports.Column("Kelgan / kerakli kunlar", max_width=14),
    excel_reports.Column("Kirish", max_width=14),
)
RESTRICTED_LABEL = "Cheklangan"
NOT_RESTRICTED_LABEL = "Cheklanmagan"


def warnings_sheet(data: dict[str, Any], *, day: date | None = None) -> excel_reports.Sheet:
    """`list_warnings` natijasidan Excel varag'i — ekrandagi tartibda (eng past davomat birinchi).

    Kirish cheklanganlar ham kiradi («Kirish» ustunida belgilanadi).
    """
    rows: list[list[Any]] = []
    for w in data["items"]:
        expected = w.get("expected_days")
        rows.append(
            [
                excel_reports.full_name(
                    w.get("student_last_name"),
                    w.get("student_first_name"),
                    w.get("student_middle_name"),
                )
                if (w.get("student_last_name") or w.get("student_first_name"))
                else (w.get("student_full_name") or "").strip() or None,
                w.get("faculty_name"),
                w.get("direction_name"),
                w.get("course"),
                w.get("group_name"),
                w.get("practice_type_name"),
                w.get("percent"),
                f"{w.get('green_days', 0)} / {expected}" if expected is not None else None,
                RESTRICTED_LABEL if w.get("restricted") else NOT_RESTRICTED_LABEL,
            ]
        )
    return excel_reports.Sheet(
        title=f"Davomati {data['threshold']}% dan past talabalar",
        sheet_name="Past davomat",
        columns=list(WARNINGS_XLSX_COLUMNS),
        rows=rows,
        filters_summary=(
            f"Faol amaliyotlar, bugungacha davomat {data['threshold']}% dan past · "
            f"Jami: {len(rows)} ta talaba"
        ),
        report_date=day,
    )


async def confirm(
    db: AsyncSession,
    *,
    assignment_ids: list[UUID],
    message: str | None,
    ends_at: datetime | None,
    actor: User,
) -> dict[str, Any]:
    """Super Admin tasdig'i: tanlangan ogohlantirishlar bo'yicha talabalar kirishini cheklash.

    Holat SERVERDA qayta tekshiriladi: hozir ham chegaradan past va hali cheklanmagan bo'lishi
    shart (ro'yxat ochilgandan keyin davomat tuzatilgan bo'lishi mumkin). Commit — chaqiruvchida.
    Qaytaradi: {restricted: [...], skipped: [{assignment_id, reason}], threshold}.
    """
    current = await list_warnings(db)
    if not current["enabled"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Davomat nazorati sozlamalarda o'chirilgan")
    threshold = current["threshold"]
    by_assignment = {i["assignment_id"]: i for i in current["items"]}
    text = (message or "").strip() or DEFAULT_MESSAGE.format(threshold=threshold)

    restricted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    done_users: set[UUID] = set()
    for aid in dict.fromkeys(assignment_ids):  # tartib saqlanadi, takrorlar olib tashlanadi
        item = by_assignment.get(aid)
        if item is None:
            skipped.append({"assignment_id": aid, "reason": "not_below_threshold"})
            continue
        if item["restricted"] or item["user_id"] in done_users:
            skipped.append({"assignment_id": aid, "reason": "already_restricted"})
            continue
        row = await restriction_svc.create_restriction(
            db,
            {
                "target_type": RestrictionTarget.USER,
                "user_id": item["user_id"],
                "mode": RestrictionMode.RESTRICTED,
                "message": text,
                "note": (
                    f"Davomat {item['percent']}% (<{threshold}%) — {item['practice_type_name']}"
                ),
                "ends_at": ends_at,
            },
            actor,
        )
        done_users.add(item["user_id"])
        restricted.append(
            {
                "assignment_id": aid,
                "restriction_id": row["id"],
                "user_id": item["user_id"],
                "student_full_name": item["student_full_name"],
                "percent": item["percent"],
                "practice_type_name": item["practice_type_name"],
            }
        )
    return {"threshold": threshold, "restricted": restricted, "skipped": skipped}
