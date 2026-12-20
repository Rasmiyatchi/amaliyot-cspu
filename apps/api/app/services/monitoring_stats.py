"""Monitoring markazi: «Topshiriqlar ijrosi», «Rahbarlar faolligi», «Obyektlar holati»
(TZ «Monitoring kengaytirish», 2026-12-20).

- **Faqat o'qish.** Hech qanday yozuv o'zgarmaydi (davomat foizi ham `sync_missed_attendance_days`
  siz hisoblanadi). Yagona yozuvchi amal — rahbarlarga eslatma (`supervisor_reminders`).
- **Bitta qamrov:** tanlangan filtrlarga mos, faol yoki yakunlangan, arxivlanmagan biriktirishlar
  (bekor qilinganlar kirmaydi). Semestr — biriktirish semestri, bo'sh bo'lsa sanadan.
- `stats.admin_overview` / `super_admin_overview` ga tegilmaydi — bosh sahifa va PDF
  o'shalarga tayanadi.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import Request
from sqlalchemy import Date, DateTime, Integer, case, cast, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import CTE

from app.core.clock import UZB_TZ, today_uzb
from app.models.academic import Department, Direction, Faculty, Group
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.contract import Contract
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    ContractStatus,
    FinalReportStatus,
    JournalStatus,
    NotificationType,
    TaskStatus,
)
from app.models.final_report import FinalReport
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.refresh_token import RefreshToken
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task, TaskTemplate
from app.models.user import User
from app.services import audit_log
from app.services import notification as notification_svc
from app.services import organization_quality as oq
from app.services.attendance_stats import compute_percent
from app.services.excel_reports import Column, ResolvedFilters, Sheet, full_name
from app.services.pending_reviews import ACTIVE_COMPLETED_STATUSES
from app.services.search_utils import normalize_term
from app.services.semester_period import semester_filter

#: Qamrov: faol yoki yakunlangan (bekor qilingan va qoralama kirmaydi), arxivlanmagan
#: («Baholanmagan ishlar» sahifasidagi `scope=active_completed` bilan bir xil)
SCOPE_STATUSES: tuple[AssignmentStatus, ...] = ACTIVE_COMPLETED_STATUSES

#: Tekshiruv navbati yoshi (kun): (kalit, dan, gacha) — gacha None = cheksiz
QUEUE_AGE_BUCKETS: tuple[tuple[str, int, int | None], ...] = (
    ("0_3", 0, 3),
    ("4_7", 4, 7),
    ("8_14", 8, 14),
    ("15_plus", 15, None),
)
#: Haftalik dinamika — oxirgi N hafta (dushanbadan boshlanadi)
WEEKS = 12
#: Sillabus reytingi: kamida shuncha topshiriq berilgan shablonlar (kichik namuna chalg'itmasin)
MIN_TEMPLATE_TASKS = 5
TOP_TEMPLATES = 10
NO_FACULTY = "Fakultet ko'rsatilmagan"
TZ_NAME = "Asia/Tashkent"

#: Topshiriqlar ro'yxati (karta, voronka bosqichi yoki shablon bosilganda) — holat kaliti
TaskItemKey = Literal[
    "given",
    "not_started",
    "submitted",
    "approved",
    "rejected",
    "overdue",
    "submitted_any",
    "reviewed",
]
_SUBMITTED_ANY = (TaskStatus.SUBMITTED, TaskStatus.APPROVED, TaskStatus.REJECTED)


def pct(part: int | float, whole: int | float) -> float | None:
    """Foiz (1 xona); `whole` 0 bo'lsa — None (UI'da «—»)."""
    return round(part * 100 / whole, 1) if whole else None


def scope_cte(rf: ResolvedFilters) -> CTE:
    """Qamrovdagi biriktirishlar: id, talaba, rahbar, obyekt, sanalar, fakultet."""
    grp = aliased(Group)
    direction = aliased(Direction)
    pa = PracticeAssignment
    stmt = (
        select(
            pa.id.label("assignment_id"),
            pa.student_id,
            pa.supervisor_id,
            pa.organization_id,
            pa.area_id,
            pa.status,
            pa.start_date,
            pa.end_date,
            pa.required_weekdays,
            grp.id.label("group_id"),
            direction.faculty_id.label("faculty_id"),
        )
        .select_from(pa)
        .join(Student, Student.id == pa.student_id)
        # Biriktirish paytidagi guruh (snapshot), bo'lmasa talabaning hozirgi guruhi
        .outerjoin(grp, grp.id == func.coalesce(pa.group_id, Student.group_id))
        .outerjoin(direction, direction.id == grp.direction_id)
        .where(pa.status.in_(SCOPE_STATUSES), pa.is_archived.is_(False))
    )
    if rf.year_id is not None:
        stmt = stmt.where(pa.academic_year_id == rf.year_id)
    if rf.semester is not None:
        stmt = stmt.where(semester_filter(rf.semester))
    if rf.practice_type_id is not None:
        stmt = stmt.where(pa.practice_type_id == rf.practice_type_id)
    if rf.faculty_id is not None:
        stmt = stmt.where(direction.faculty_id == rf.faculty_id)
    return stmt.cte("scope")


def local_date(col: Any) -> ColumnElement[Any]:
    """Vaqt belgisi → Toshkent kuni (DATE)."""
    return cast(func.timezone(TZ_NAME, col), Date)


def age_days(col: Any, today: date) -> ColumnElement[Any]:
    """Bugungacha necha kun o'tgan (Toshkent kuni bo'yicha, butun son)."""
    return cast(literal(today, Date) - local_date(col), Integer)


def bucket_of(days: int) -> str:
    for key, lo, hi in QUEUE_AGE_BUCKETS:
        if days >= lo and (hi is None or days <= hi):
            return key
    return QUEUE_AGE_BUCKETS[0][0]  # kelajak sanasi (soat farqi) — eng yangi


# ─── 3.1 Topshiriqlar ijrosi ──────────────────────────────────────────────────


async def tasks_overview(db: AsyncSession, rf: ResolvedFilters) -> dict[str, Any]:
    scope = scope_cte(rf)
    today = today_uzb()
    t = Task
    in_scope = scope.c.assignment_id == t.assignment_id
    st = t.status

    row = (
        await db.execute(
            select(
                func.count(t.id).label("given"),
                func.count().filter(st == TaskStatus.NOT_STARTED).label("not_started"),
                func.count().filter(st == TaskStatus.SUBMITTED).label("submitted"),
                func.count().filter(st == TaskStatus.APPROVED).label("approved"),
                func.count().filter(st == TaskStatus.REJECTED).label("rejected"),
                func.count()
                .filter(st == TaskStatus.NOT_STARTED, t.due_date < today)
                .label("overdue"),
            )
            .select_from(t)
            .join(scope, in_scope)
        )
    ).one()
    given = int(row.given)
    counts = {
        k: int(getattr(row, k))
        for k in ("not_started", "submitted", "approved", "rejected", "overdue")
    }
    cards = {
        "given": {"count": given, "percent": 100.0 if given else None},
        **{k: {"count": v, "percent": pct(v, given)} for k, v in counts.items()},
    }

    # Kundalik va dars tahlillari — alohida (tekshiruvda)
    other: dict[str, int] = {}
    for key, model in (("journals", JournalEntry), ("analyses", LessonAnalysis)):
        other[key] = int(
            (
                await db.execute(
                    select(func.count(model.id))
                    .select_from(model)
                    .join(scope, scope.c.assignment_id == model.assignment_id)
                    .where(model.status == JournalStatus.SUBMITTED)
                )
            ).scalar_one()
        )

    submitted_any = counts["submitted"] + counts["approved"] + counts["rejected"]
    reviewed = counts["approved"] + counts["rejected"]
    stages = [
        ("given", given),
        ("submitted", submitted_any),
        ("reviewed", reviewed),
        ("accepted", counts["approved"]),
    ]
    funnel = []
    prev: int | None = None
    for key, value in stages:
        loss = None if prev is None else pct(prev - value, prev)
        funnel.append({"key": key, "count": value, "percent": pct(value, given), "loss": loss})
        prev = value

    queue_age = await _queue_age(db, scope, today)
    weekly = await _weekly(db, scope, today)
    templates = await _templates(db, scope)
    faculties = await _faculties(db, scope, today)

    return {
        "today": today,
        "filters_summary": rf.summary,
        "cards": cards,
        "other_pending": other,
        "funnel": funnel,
        "queue_age": queue_age,
        "weekly": weekly,
        "templates": templates,
        "faculties": faculties,
    }


async def _queue_age(db: AsyncSession, scope: CTE, today: date) -> list[dict[str, Any]]:
    """Tekshiruvni kutayotgan ishlar yoshi: topshiriq — `submitted_at`, kundalik/tahlil —
    `updated_at` bo'yicha."""
    counts: dict[str, dict[str, int]] = {
        key: {"tasks": 0, "journals": 0, "analyses": 0} for key, _, _ in QUEUE_AGE_BUCKETS
    }
    sources: tuple[tuple[str, Any, Any, Any], ...] = (
        (
            "tasks",
            Task,
            Task.status == TaskStatus.SUBMITTED,
            func.coalesce(Task.submitted_at, Task.updated_at),
        ),
        (
            "journals",
            JournalEntry,
            JournalEntry.status == JournalStatus.SUBMITTED,
            JournalEntry.updated_at,
        ),
        (
            "analyses",
            LessonAnalysis,
            LessonAnalysis.status == JournalStatus.SUBMITTED,
            LessonAnalysis.updated_at,
        ),
    )
    for key, model, cond, ts in sources:
        days = age_days(ts, today).label("days")
        rows = (
            await db.execute(
                select(days, func.count())
                .select_from(model)
                .join(scope, scope.c.assignment_id == model.assignment_id)
                .where(cond)
                .group_by(days)
            )
        ).all()
        for d, n in rows:
            counts[bucket_of(int(d or 0))][key] += int(n)
    return [
        {
            "key": key,
            "min_days": lo,
            "max_days": hi,
            **counts[key],
            "total": sum(counts[key].values()),
        }
        for key, lo, hi in QUEUE_AGE_BUCKETS
    ]


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


async def _weekly(db: AsyncSession, scope: CTE, today: date) -> list[dict[str, Any]]:
    """Oxirgi 12 hafta: topshirilgan (`submitted_at`) va tekshirilgan (`graded_at`) topshiriqlar."""
    first = week_start(today) - timedelta(weeks=WEEKS - 1)
    since = datetime.combine(first, time.min, tzinfo=UZB_TZ)
    weeks = [first + timedelta(weeks=i) for i in range(WEEKS)]
    data = {w: {"week_start": w, "submitted": 0, "reviewed": 0} for w in weeks}
    for key, col in (("submitted", Task.submitted_at), ("reviewed", Task.graded_at)):
        # Toshkent kuni → shu haftaning dushanbasi (timestamp, vaqt zonasisiz — sessiya
        # vaqt zonasiga bog'liq emas)
        wk = cast(func.date_trunc("week", cast(local_date(col), DateTime)), Date).label("wk")
        rows = (
            await db.execute(
                select(wk, func.count())
                .select_from(Task)
                .join(scope, scope.c.assignment_id == Task.assignment_id)
                .where(col >= since)
                .group_by(wk)
            )
        ).all()
        for w, n in rows:
            if w in data:
                data[w][key] = int(n)
    return list(data.values())


async def _templates(db: AsyncSession, scope: CTE) -> dict[str, Any]:
    """Sillabus topshiriqlari: topshirilish % va rad etilish %; eng past topshirilgan 10 ta."""
    t = Task
    submitted_any = t.status.in_((TaskStatus.SUBMITTED, TaskStatus.APPROVED, TaskStatus.REJECTED))
    rows = (
        await db.execute(
            select(
                TaskTemplate.id,
                TaskTemplate.title,
                TaskTemplate.course,
                TaskTemplate.semester,
                func.count(t.id).label("given"),
                func.count().filter(submitted_any).label("submitted"),
                func.count().filter(t.status == TaskStatus.REJECTED).label("rejected"),
            )
            .select_from(t)
            .join(scope, scope.c.assignment_id == t.assignment_id)
            .join(TaskTemplate, TaskTemplate.id == t.template_id)
            .group_by(
                TaskTemplate.id, TaskTemplate.title, TaskTemplate.course, TaskTemplate.semester
            )
            .having(func.count(t.id) >= MIN_TEMPLATE_TASKS)
        )
    ).all()
    items = [
        {
            "template_id": r.id,
            "title": r.title,
            "course": r.course,
            "semester": r.semester,
            "given": int(r.given),
            "submitted": int(r.submitted),
            "rejected": int(r.rejected),
            "submitted_percent": pct(r.submitted, r.given),
            "rejected_percent": pct(r.rejected, r.submitted),
        }
        for r in rows
    ]
    items.sort(key=lambda i: (i["submitted_percent"] or 0, -i["given"], i["title"]))
    return {"total": len(items), "min_tasks": MIN_TEMPLATE_TASKS, "lowest": items[:TOP_TEMPLATES]}


async def _faculties(db: AsyncSession, scope: CTE, today: date) -> list[dict[str, Any]]:
    t = Task
    st = t.status
    rows = (
        await db.execute(
            select(
                scope.c.faculty_id,
                Faculty.name,
                func.count(t.id).label("given"),
                func.count()
                .filter(st.in_((TaskStatus.SUBMITTED, TaskStatus.APPROVED, TaskStatus.REJECTED)))
                .label("submitted_any"),
                func.count().filter(st == TaskStatus.APPROVED).label("approved"),
                func.count().filter(st == TaskStatus.SUBMITTED).label("in_review"),
                func.count()
                .filter(st == TaskStatus.NOT_STARTED, t.due_date < today)
                .label("overdue"),
            )
            .select_from(t)
            .join(scope, scope.c.assignment_id == t.assignment_id)
            .outerjoin(Faculty, Faculty.id == scope.c.faculty_id)
            .group_by(scope.c.faculty_id, Faculty.name)
        )
    ).all()
    out = [
        {
            "faculty_id": r.faculty_id,
            "faculty_name": r.name or NO_FACULTY,
            "given": int(r.given),
            "submitted_percent": pct(r.submitted_any, r.given),
            "approved_percent": pct(r.approved, r.given),
            "in_review": int(r.in_review),
            "overdue": int(r.overdue),
        }
        for r in rows
    ]
    out.sort(key=lambda r: r["faculty_name"])
    return out


def _task_item_filter(key: TaskItemKey, today: date) -> list[ColumnElement[bool]]:
    st = Task.status
    match key:
        case "not_started" | "submitted" | "approved" | "rejected":
            return [st == TaskStatus(key)]
        case "overdue":
            return [st == TaskStatus.NOT_STARTED, Task.due_date < today]
        case "submitted_any":
            return [st.in_(_SUBMITTED_ANY)]
        case "reviewed":
            return [st.in_((TaskStatus.APPROVED, TaskStatus.REJECTED))]
    return []


def _task_item_order(key: TaskItemKey) -> list[Any]:
    if key in ("not_started", "overdue"):
        return [Task.due_date.asc().nulls_last()]
    if key == "submitted":
        return [func.coalesce(Task.submitted_at, Task.updated_at).asc()]
    if key in ("approved", "rejected", "reviewed"):
        return [Task.graded_at.desc().nulls_last()]
    return [Task.updated_at.desc()]


async def task_items(
    db: AsyncSession,
    rf: ResolvedFilters,
    *,
    key: TaskItemKey,
    template_id: UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """Kartadagi son ortidagi topshiriqlar (o'sha qamrov va filtrlar, sahifalab)."""
    scope = scope_cte(rf)
    today = today_uzb()
    student_user = aliased(User)
    supervisor_user = aliased(User)
    grp = aliased(Group)
    conds = _task_item_filter(key, today)
    if template_id is not None:
        conds.append(Task.template_id == template_id)
    stmt = (
        select(
            Task.id,
            Task.assignment_id,
            Task.status,
            Task.due_date,
            Task.submitted_at,
            Task.graded_at,
            TaskTemplate.title.label("template_title"),
            student_user.last_name.label("st_last"),
            student_user.first_name.label("st_first"),
            student_user.middle_name.label("st_middle"),
            grp.name.label("group_name"),
            Faculty.name.label("faculty_name"),
            supervisor_user.last_name.label("sv_last"),
            supervisor_user.first_name.label("sv_first"),
            supervisor_user.middle_name.label("sv_middle"),
        )
        .select_from(Task)
        .join(scope, scope.c.assignment_id == Task.assignment_id)
        .join(TaskTemplate, TaskTemplate.id == Task.template_id)
        .join(Student, Student.id == scope.c.student_id)
        .join(student_user, student_user.id == Student.user_id)
        .outerjoin(grp, grp.id == scope.c.group_id)
        .outerjoin(Faculty, Faculty.id == scope.c.faculty_id)
        .outerjoin(Supervisor, Supervisor.id == scope.c.supervisor_id)
        .outerjoin(supervisor_user, supervisor_user.id == Supervisor.user_id)
        .where(*conds)
    )
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(*_task_item_order(key), Task.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        {
            "task_id": r.id,
            "assignment_id": r.assignment_id,
            "status": r.status,
            "overdue": r.status == TaskStatus.NOT_STARTED
            and r.due_date is not None
            and r.due_date < today,
            "due_date": r.due_date,
            "submitted_at": r.submitted_at,
            "graded_at": r.graded_at,
            "template_title": r.template_title,
            "student_full_name": full_name(r.st_last, r.st_first, r.st_middle),
            "group_name": r.group_name,
            "faculty_name": r.faculty_name,
            "supervisor_full_name": (
                full_name(r.sv_last, r.sv_first, r.sv_middle) if r.sv_last else None
            ),
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def tasks_sheets(data: dict[str, Any], summary: str) -> list[Sheet]:
    labels = {
        "given": "Berilgan",
        "not_started": "Bajarilmagan",
        "submitted": "Tekshiruvda",
        "approved": "Qabul qilingan",
        "rejected": "Rad etilgan",
        "overdue": "Muddati o'tgan",
    }
    cards = data["cards"]
    summary_rows: list[list[Any]] = [
        [labels[k], cards[k]["count"], cards[k]["percent"]] for k in labels
    ]
    summary_rows += [
        ["Kundalik — tekshiruvda", data["other_pending"]["journals"], None],
        ["Dars tahlillari — tekshiruvda", data["other_pending"]["analyses"], None],
    ]
    return [
        Sheet(
            title="Topshiriqlar ijrosi — holat",
            sheet_name="Holat",
            columns=[Column("Ko'rsatkich"), Column("Soni"), Column("Berilganga nisbatan", "0.0%")],
            rows=summary_rows,
            filters_summary=summary,
        ),
        Sheet(
            title="Topshiriqlar ijrosi — fakultetlar kesimi",
            sheet_name="Fakultetlar",
            columns=[
                Column("Fakultet"),
                Column("Berilgan"),
                Column("Topshirilgan", "0.0%"),
                Column("Qabul qilingan", "0.0%"),
                Column("Tekshiruvda"),
                Column("Muddati o'tgan"),
            ],
            rows=[
                [
                    f["faculty_name"],
                    f["given"],
                    f["submitted_percent"],
                    f["approved_percent"],
                    f["in_review"],
                    f["overdue"],
                ]
                for f in data["faculties"]
            ],
            filters_summary=summary,
            totals={
                1: "SUM",
                2: data["funnel"][1]["percent"],
                3: cards["approved"]["percent"],
                4: "SUM",
                5: "SUM",
            },
        ),
        Sheet(
            title="Sillabus topshiriqlari — eng past topshirilganlar",
            sheet_name="Topshiriqlar reytingi",
            columns=[
                Column("Topshiriq"),
                Column("Kurs"),
                Column("Berilgan"),
                Column("Topshirilgan", "0.0%"),
                Column("Rad etilgan", "0.0%"),
            ],
            rows=[
                [i["title"], i["course"], i["given"], i["submitted_percent"], i["rejected_percent"]]
                for i in data["templates"]["lowest"]
            ],
            filters_summary=summary,
        ),
    ]


# ─── 3.2 Rahbarlar faolligi ───────────────────────────────────────────────────

#: Rahbar holati chegaralari (kun) — TZ 3.2, faqat shu yerda
ACTIVE_DAYS = 7
INACTIVE_DAYS = 14
#: «O'rtacha tekshirish vaqti» oynasi (kun)
REVIEW_WINDOW_DAYS = 30
#: Yuklama taqsimoti (qamrovdagi talabalar soni): (kalit, dan, gacha) — gacha None = cheksiz
LOAD_BUCKETS: tuple[tuple[str, int, int | None], ...] = (
    ("0", 0, 0),
    ("1_5", 1, 5),
    ("6_10", 6, 10),
    ("11_15", 11, 15),
    ("16_20", 16, 20),
    ("20_plus", 21, None),
)
#: Jadval filtri: yuklama oralig'i yoki «talabasi bor» (with)
SupervisorLoad = Literal["0", "1_5", "6_10", "11_15", "16_20", "20_plus", "with"]
#: Faol · Sust · Nofaol
SupervisorStatus = Literal["active", "slow", "inactive"]
SupervisorSort = Literal[
    "status",
    "name",
    "students",
    "pending",
    "oldest",
    "review",
    "last_seen",
    "attendance",
    "final_reports",
]
_STATUS_ORDER: dict[str, int] = {"inactive": 0, "slow": 1, "active": 2}
REMINDER_KIND = "supervisor_reminder"
REMINDER_TITLE = "Tekshirilmagan ishlar"


def reminder_text(pending: int, oldest_days: int) -> str:
    return f"Sizda {pending} ta tekshirilmagan ish bor, eng eskisi {oldest_days} kun kutmoqda."


async def _attendance_by(
    db: AsyncSession, scope: CTE, key: str, today: date
) -> dict[UUID, list[tuple[UUID, int]]]:
    """Qamrovdagi har biriktirish davomat foizi (bugungacha), `key` ustuni bo'yicha guruhlab:
    {kalit: [(talaba, foiz), ...]}. Hali boshlanmagan amaliyot (foiz yo'q) kirmaydi.
    Faqat o'qish — `sync_missed_attendance_days` chaqirilmaydi."""
    col = scope.c[key]
    att = (
        select(
            AttendanceDay.assignment_id.label("aid"),
            func.count()
            .filter(AttendanceDay.status == AttendanceDayStatus.GREEN, AttendanceDay.date <= today)
            .label("green"),
            func.count().filter(AttendanceDay.date <= today).label("records"),
        )
        .join(scope, scope.c.assignment_id == AttendanceDay.assignment_id)
        .group_by(AttendanceDay.assignment_id)
        .subquery()
    )
    out: dict[UUID, list[tuple[UUID, int]]] = {}
    for r in (
        await db.execute(
            select(
                col.label("k"),
                scope.c.student_id,
                scope.c.start_date,
                scope.c.end_date,
                scope.c.required_weekdays,
                func.coalesce(att.c.green, 0).label("green"),
                func.coalesce(att.c.records, 0).label("records"),
            )
            .select_from(scope)
            .outerjoin(att, att.c.aid == scope.c.assignment_id)
            .where(col.is_not(None))
        )
    ).all():
        percent = compute_percent(
            green=int(r.green),
            record_total=int(r.records),
            start=r.start_date,
            end=r.end_date,
            weekdays=r.required_weekdays,
            upto=today,
        )
        if percent is not None:
            out.setdefault(r.k, []).append((r.student_id, percent))
    return out


def days_since(ts: datetime | None, today: date) -> int | None:
    """Vaqt belgisidan bugungacha (Toshkent kuni bo'yicha) o'tgan kunlar."""
    if ts is None:
        return None
    return max(0, (today - ts.astimezone(UZB_TZ).date()).days)


def supervisor_status(
    *,
    pending: int,
    review_days: int | None,
    oldest_days: int | None,
    seen_days: int | None,
) -> SupervisorStatus:
    """Rahbar holati (TZ 3.2):

    - navbati bo'sh yoki oxirgi `ACTIVE_DAYS` kunda tekshirgan — **Faol**;
    - ish kutmoqda va `INACTIVE_DAYS` kundan ortiq tizimga kirmagan (yoki umuman kirmagan) —
      **Nofaol**;
    - aks holda «tekshiruvsiz kunlar» = min(oxirgi tekshiruvdan beri, eng eski ish kutgani) —
      ish kelmagan kunlar rahbarga yozilmaydi: ≤7 — Faol, 8–14 — **Sust**, 15+ — Nofaol.
    """
    if pending == 0:
        return "active"
    if review_days is not None and review_days <= ACTIVE_DAYS:
        return "active"
    if seen_days is None or seen_days > INACTIVE_DAYS:
        return "inactive"
    candidates = [d for d in (review_days, oldest_days) if d is not None]
    idle = min(candidates) if candidates else 0
    if idle <= ACTIVE_DAYS:
        return "active"
    if idle <= INACTIVE_DAYS:
        return "slow"
    return "inactive"


def load_bucket(students: int) -> str:
    for key, lo, hi in LOAD_BUCKETS:
        if students >= lo and (hi is None or students <= hi):
            return key
    return LOAD_BUCKETS[0][0]


async def _supervisor_rows(
    db: AsyncSession, rf: ResolvedFilters, today: date
) -> list[dict[str, Any]]:
    """Faol rahbarlar (fakultet tanlansa — shu fakultet rahbarlari va qamrovdagi talabalari
    bor rahbarlar) va ularning qamrovdagi ko'rsatkichlari. Faqat o'qish."""
    scope = scope_cte(rf)
    has_sup = scope.c.supervisor_id.is_not(None)
    stmt = (
        select(
            Supervisor.id,
            Supervisor.user_id,
            Supervisor.capacity,
            User.last_name,
            User.first_name,
            User.middle_name,
            User.last_login_at,
            Faculty.name.label("faculty_name"),
            Department.name.label("department_name"),
        )
        .join(User, User.id == Supervisor.user_id)
        .outerjoin(Faculty, Faculty.id == Supervisor.faculty_id)
        .outerjoin(Department, Department.id == Supervisor.department_id)
        .where(Supervisor.is_active.is_(True), User.is_active.is_(True))
    )
    if rf.faculty_id is not None:
        stmt = stmt.where(
            or_(
                Supervisor.faculty_id == rf.faculty_id,
                Supervisor.id.in_(select(scope.c.supervisor_id).where(has_sup)),
            )
        )
    sups = (await db.execute(stmt)).all()
    if not sups:
        return []
    user_ids = [s.user_id for s in sups]

    # Qamrovdagi talabalar (bir talabaning ikki semestri — bitta talaba)
    students: dict[UUID, int] = {
        sid: int(n)
        for sid, n in (
            await db.execute(
                select(scope.c.supervisor_id, func.count(func.distinct(scope.c.student_id)))
                .where(has_sup)
                .group_by(scope.c.supervisor_id)
            )
        ).all()
    }

    # Tekshiruvni kutayotgan ishlar (biriktirish rahbari bo'yicha) va eng eskisi
    pending: dict[UUID, dict[str, int]] = {}
    oldest: dict[UUID, datetime] = {}
    pending_sources: tuple[tuple[str, Any, Any, Any], ...] = (
        (
            "tasks",
            Task,
            Task.status == TaskStatus.SUBMITTED,
            func.coalesce(Task.submitted_at, Task.updated_at),
        ),
        (
            "journals",
            JournalEntry,
            JournalEntry.status == JournalStatus.SUBMITTED,
            JournalEntry.updated_at,
        ),
        (
            "analyses",
            LessonAnalysis,
            LessonAnalysis.status == JournalStatus.SUBMITTED,
            LessonAnalysis.updated_at,
        ),
        (
            "final_reports",
            FinalReport,
            FinalReport.status == FinalReportStatus.SUBMITTED,
            func.coalesce(FinalReport.submitted_at, FinalReport.updated_at),
        ),
    )
    for key, model, cond, ts in pending_sources:
        rows = (
            await db.execute(
                select(scope.c.supervisor_id, func.count(), func.min(ts))
                .select_from(model)
                .join(scope, scope.c.assignment_id == model.assignment_id)
                .where(cond, has_sup)
                .group_by(scope.c.supervisor_id)
            )
        ).all()
        for sid, n, first in rows:
            bucket = pending.setdefault(
                sid, {"tasks": 0, "journals": 0, "analyses": 0, "final_reports": 0}
            )
            bucket[key] = int(n)
            if first is not None and (sid not in oldest or first < oldest[sid]):
                oldest[sid] = first

    # Oxirgi tekshiruv — rahbarning o'zi qamrovdagi ishni baholagan/ko'rib chiqqan vaqt
    last_review: dict[UUID, datetime] = {}
    review_sources: tuple[tuple[Any, Any, Any], ...] = (
        (Task, Task.graded_by_id, Task.graded_at),
        (JournalEntry, JournalEntry.approved_by_id, JournalEntry.approved_at),
        (LessonAnalysis, LessonAnalysis.approved_by_id, LessonAnalysis.approved_at),
        (FinalReport, FinalReport.reviewer_id, FinalReport.reviewed_at),
    )
    for model, who, when in review_sources:
        rows = (
            await db.execute(
                select(who, func.max(when))
                .select_from(model)
                .join(scope, scope.c.assignment_id == model.assignment_id)
                .where(who.in_(user_ids), when.is_not(None))
                .group_by(who)
            )
        ).all()
        for uid, at in rows:
            if at is not None and (uid not in last_review or at > last_review[uid]):
                last_review[uid] = at

    # O'rtacha tekshirish vaqti — oxirgi 30 kunda baholangan topshiriqlar (yuborilgandan bahogacha)
    since = datetime.now(UZB_TZ) - timedelta(days=REVIEW_WINDOW_DAYS)
    review_time: dict[UUID, tuple[int, float]] = {
        uid: (int(n), float(secs or 0))
        for uid, n, secs in (
            await db.execute(
                select(
                    Task.graded_by_id,
                    func.count(),
                    func.sum(func.extract("epoch", Task.graded_at - Task.submitted_at)),
                )
                .select_from(Task)
                .join(scope, scope.c.assignment_id == Task.assignment_id)
                .where(
                    Task.graded_by_id.in_(user_ids),
                    Task.graded_at >= since,
                    Task.submitted_at.is_not(None),
                    Task.graded_at >= Task.submitted_at,
                )
                .group_by(Task.graded_by_id)
            )
        ).all()
    }

    # Oxirgi kirish: parol bilan kirish yoki sessiya yangilanishi (refresh) — qaysi biri keyin
    refreshed: dict[UUID, datetime] = {
        uid: at
        for uid, at in (
            await db.execute(
                select(RefreshToken.user_id, func.max(RefreshToken.last_used_at))
                .where(RefreshToken.user_id.in_(user_ids))
                .group_by(RefreshToken.user_id)
            )
        ).all()
        if at is not None
    }

    # Talabalar davomati (bugungacha; yozuv yaratilmaydi) — biriktirishlar foizining o'rtachasi
    percents = await _attendance_by(db, scope, "supervisor_id", today)

    out: list[dict[str, Any]] = []
    for s in sups:
        p = pending.get(s.id, {"tasks": 0, "journals": 0, "analyses": 0, "final_reports": 0})
        work = p["tasks"] + p["journals"] + p["analyses"]
        total_pending = work + p["final_reports"]
        oldest_days = days_since(oldest.get(s.id), today) if total_pending else None
        review_at = last_review.get(s.user_id)
        seen_at = max(
            (t for t in (s.last_login_at, refreshed.get(s.user_id)) if t is not None),
            default=None,
        )
        reviewed, secs = review_time.get(s.user_id, (0, 0.0))
        pcts = [p for _, p in percents.get(s.id, [])]
        row = {
            "supervisor_id": s.id,
            "user_id": s.user_id,
            "full_name": full_name(s.last_name, s.first_name, s.middle_name),
            "faculty_name": s.faculty_name,
            "department_name": s.department_name,
            "students": students.get(s.id, 0),
            "capacity": s.capacity,
            "pending": work,
            "pending_tasks": p["tasks"],
            "pending_journals": p["journals"],
            "pending_analyses": p["analyses"],
            "pending_final_reports": p["final_reports"],
            "oldest_days": oldest_days,
            "avg_review_hours": round(secs / reviewed / 3600, 1) if reviewed else None,
            "reviewed_30d": reviewed,
            "_review_seconds": secs,
            "last_review_at": review_at,
            "review_days": days_since(review_at, today),
            "last_seen_at": seen_at,
            "seen_days": days_since(seen_at, today),
            "attendance_percent": round(sum(pcts) / len(pcts)) if pcts else None,
        }
        row["status"] = supervisor_status(
            pending=total_pending,
            review_days=row["review_days"],
            oldest_days=oldest_days,
            seen_days=row["seen_days"],
        )
        out.append(row)
    return out


def _sort_key(sort: SupervisorSort) -> Any:
    def key(r: dict[str, Any]) -> Any:
        match sort:
            case "name":
                return r["full_name"].lower()
            case "students":
                return r["students"]
            case "pending":
                return r["pending"] + r["pending_final_reports"]
            case "oldest":
                return r["oldest_days"]
            case "review":
                return r["avg_review_hours"]
            case "last_seen":
                return r["seen_days"]
            case "attendance":
                return r["attendance_percent"]
            case "final_reports":
                return r["pending_final_reports"]
        return _STATUS_ORDER[r["status"]]

    return key


def sort_supervisors(
    rows: list[dict[str, Any]], sort: SupervisorSort, descending: bool
) -> list[dict[str, Any]]:
    """Saralash: bo'sh qiymatlar har doim oxirida; tenglikda — kutayotgan ish ko'pi, keyin ism."""
    key = _sort_key(sort)
    base = sorted(
        rows, key=lambda r: (-(r["pending"] + r["pending_final_reports"]), r["full_name"])
    )
    filled = [r for r in base if key(r) is not None]
    empty = [r for r in base if key(r) is None]
    return sorted(filled, key=key, reverse=descending) + empty


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def _supervisors_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Kartalar, holatlar va yuklama taqsimoti (jadval qidiruvi/holat filtri ta'sir qilmaydi)."""
    with_students = [r for r in rows if r["students"] > 0]
    reviewed = sum(r["reviewed_30d"] for r in rows)
    seconds = sum(r["_review_seconds"] for r in rows)
    cards = {
        "supervisors": len(rows),
        "with_students": len(with_students),
        "without_students": len(rows) - len(with_students),
        "avg_load": (
            round(sum(r["students"] for r in with_students) / len(with_students), 1)
            if with_students
            else None
        ),
        "avg_review_hours": round(seconds / reviewed / 3600, 1) if reviewed else None,
        "reviewed_30d": reviewed,
    }
    statuses = dict.fromkeys(_STATUS_ORDER, 0)
    for r in rows:
        statuses[r["status"]] += 1
    loads = {key: 0 for key, _, _ in LOAD_BUCKETS}
    for r in rows:
        loads[load_bucket(r["students"])] += 1
    return {
        "thresholds": {
            "active_days": ACTIVE_DAYS,
            "inactive_days": INACTIVE_DAYS,
            "review_window_days": REVIEW_WINDOW_DAYS,
        },
        "cards": cards,
        "statuses": statuses,
        "load_buckets": [
            {"key": key, "min": lo, "max": hi, "count": loads[key]} for key, lo, hi in LOAD_BUCKETS
        ],
    }


async def supervisors_overview(
    db: AsyncSession,
    rf: ResolvedFilters,
    *,
    q: str | None = None,
    status: SupervisorStatus | None = None,
    load: SupervisorLoad | None = None,
    sort: SupervisorSort = "status",
    descending: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    today = today_uzb()
    rows = await _supervisor_rows(db, rf, today)
    listed = rows
    if q and q.strip():
        term = normalize_term(q)
        listed = [
            r
            for r in listed
            if term
            in normalize_term(
                " ".join(filter(None, (r["full_name"], r["faculty_name"], r["department_name"])))
            )
        ]
    if status is not None:
        listed = [r for r in listed if r["status"] == status]
    if load == "with":
        listed = [r for r in listed if r["students"] > 0]
    elif load is not None:
        listed = [r for r in listed if load_bucket(r["students"]) == load]
    listed = sort_supervisors(listed, sort, descending)
    start = (page - 1) * page_size

    return {
        "today": today,
        "filters_summary": rf.summary,
        **_supervisors_summary(rows),
        "items": [_public(r) for r in listed[start : start + page_size]],
        "total": len(listed),
        "page": page,
        "page_size": page_size,
    }


async def remind_supervisors(
    db: AsyncSession,
    rf: ResolvedFilters,
    *,
    supervisor_ids: list[UUID],
    actor: User,
    request: Request | None = None,
) -> dict[str, Any]:
    """«Eslatma yuborish» (TZ 3.2): faqat bildirishnoma va audit yozuvi.

    Har rahbarga kuniga ko'pi bilan bitta eslatma; qamrovda yo'q, ishi yo'q yoki bugun
    eslatma olganlar o'tkazib yuboriladi (javobda sababi bilan).
    """
    today = today_uzb()
    rows = {r["supervisor_id"]: r for r in await _supervisor_rows(db, rf, today)}
    wanted = list(dict.fromkeys(supervisor_ids))
    user_ids = [rows[s]["user_id"] for s in wanted if s in rows]
    day_start = datetime.combine(today, time.min, tzinfo=UZB_TZ)
    already: set[UUID] = set()
    if user_ids:
        already = set(
            (
                await db.execute(
                    select(Notification.user_id).where(
                        Notification.user_id.in_(user_ids),
                        Notification.data["kind"].astext == REMINDER_KIND,
                        Notification.created_at >= day_start,
                    )
                )
            ).scalars()
        )

    sent: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    groups: dict[tuple[int, int], list[UUID]] = {}
    for sid in wanted:
        row = rows.get(sid)
        if row is None:
            skipped.append({"supervisor_id": sid, "full_name": None, "reason": "not_in_scope"})
            continue
        total = row["pending"] + row["pending_final_reports"]
        info = {"supervisor_id": sid, "full_name": row["full_name"]}
        if total == 0:
            skipped.append({**info, "reason": "no_pending"})
        elif row["user_id"] in already:
            skipped.append({**info, "reason": "already_today"})
        else:
            oldest_days = row["oldest_days"] or 0
            groups.setdefault((total, oldest_days), []).append(row["user_id"])
            sent.append({**info, "pending": total, "oldest_days": oldest_days})

    for (total, oldest_days), uids in groups.items():
        await notification_svc.create_bulk(
            db,
            user_ids=uids,
            type=NotificationType.GENERIC,
            title=REMINDER_TITLE,
            body=reminder_text(total, oldest_days),
            data={"kind": REMINDER_KIND, "pending": total, "oldest_days": oldest_days},
        )
    if sent:
        await audit_log.log(
            db,
            actor=actor,
            action=REMINDER_KIND,
            entity_type="supervisor",
            entity_id=sent[0]["supervisor_id"] if len(sent) == 1 else None,
            summary=f"{len(sent)} ta rahbarga tekshirilmagan ishlar haqida eslatma yuborildi",
            metadata={
                "sent": [str(s["supervisor_id"]) for s in sent],
                "skipped": [
                    {"supervisor_id": str(s["supervisor_id"]), "reason": s["reason"]}
                    for s in skipped
                ],
            },
            request=request,
        )
        await db.commit()
    return {"sent": sent, "skipped": skipped}


def supervisors_sheets(
    data: dict[str, Any], rows: list[dict[str, Any]], summary: str
) -> list[Sheet]:
    status_labels = {"active": "Faol", "slow": "Sust", "inactive": "Nofaol"}
    cards = data["cards"]
    summary_rows: list[list[Any]] = [
        ["Faol rahbarlar", cards["supervisors"]],
        ["Talabasi bor", cards["with_students"]],
        ["Talabasiz", cards["without_students"]],
        ["O'rtacha yuklama (talaba)", cards["avg_load"]],
        [f"O'rtacha tekshirish vaqti, soat ({REVIEW_WINDOW_DAYS} kun)", cards["avg_review_hours"]],
        *[[f"Holat: {status_labels[k]}", v] for k, v in data["statuses"].items()],
        *[
            [
                "Yuklama: "
                + (
                    f"{b['min']}+"
                    if b["max"] is None
                    else (str(b["min"]) if b["min"] == b["max"] else f"{b['min']}–{b['max']}")
                )
                + " talaba",
                b["count"],
            ]
            for b in data["load_buckets"]
        ],
    ]
    return [
        Sheet(
            title="Rahbarlar faolligi — holat",
            sheet_name="Holat",
            columns=[Column("Ko'rsatkich"), Column("Qiymat")],
            rows=summary_rows,
            filters_summary=summary,
        ),
        Sheet(
            title="Rahbarlar faolligi",
            sheet_name="Rahbarlar",
            columns=[
                Column("Rahbar"),
                Column("Fakultet / kafedra"),
                Column("Talabalar"),
                Column("Sig'im"),
                Column("Kutayotgan ishlar"),
                Column("Eng eski kutish, kun"),
                Column("O'rtacha tekshirish, soat"),
                Column("Oxirgi kirish"),
                Column("Talabalar davomati", "0%"),
                Column("Kutayotgan yakuniy hisobotlar"),
                Column("Holat"),
            ],
            rows=[
                [
                    r["full_name"],
                    " / ".join(filter(None, (r["faculty_name"], r["department_name"]))) or None,
                    r["students"],
                    r["capacity"],
                    r["pending"],
                    r["oldest_days"],
                    r["avg_review_hours"],
                    (
                        r["last_seen_at"].astimezone(UZB_TZ).strftime("%d.%m.%Y")
                        if r["last_seen_at"]
                        else None
                    ),
                    r["attendance_percent"],
                    r["pending_final_reports"],
                    status_labels[r["status"]],
                ]
                for r in rows
            ],
            filters_summary=summary,
            totals={2: "SUM", 4: "SUM", 9: "SUM"},
        ),
    ]


async def supervisors_excel_data(
    db: AsyncSession, rf: ResolvedFilters
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Excel uchun: kartalar + barcha rahbarlar (holati bo'yicha saralangan)."""
    rows = await _supervisor_rows(db, rf, today_uzb())
    return _supervisors_summary(rows), sort_supervisors(rows, "status", False)


# ─── 3.3 Obyektlar holati ─────────────────────────────────────────────────────

#: Davomati eng past obyektlar: kamida shuncha talabasining davomati hisoblangan bo'lsin
MIN_ATTENDANCE_STUDENTS = 3
LOW_ATTENDANCE_TOP = 10
#: Shartnomalar: shuncha kun ichida tugaydiganlar (imzo kutilayotgan yoki faol)
CONTRACT_ENDING_DAYS = 30
CONTRACT_ENDING_STATUSES = (ContractStatus.GENERATED, ContractStatus.ACTIVE)
#: Hudud jadvalida viloyati yoki tumani ko'rsatilmagan tashkilotlar — ro'yxat filtri qiymati
NOT_SPECIFIED = "__none__"

OccupancyKey = Literal["empty", "p1_49", "p50_79", "p80_99", "full", "unset"]
OCCUPANCY_KEYS: tuple[OccupancyKey, ...] = ("empty", "p1_49", "p50_79", "p80_99", "full", "unset")
OCCUPANCY_LABELS: dict[str, str] = {
    "empty": "Bo'sh",
    "p1_49": "1–49%",
    "p50_79": "50–79%",
    "p80_99": "80–99%",
    "full": "To'lgan (100% va undan ko'p)",
    "unset": "Sig'im kiritilmagan",
}
#: Obyektlar ro'yxati (karta, guruh, sifat bandi yoki jadval qatori bosilganda) — kalit
ObjectItemKey = Literal[
    "all",
    "with_students",
    "empty",
    "p1_49",
    "p50_79",
    "p80_99",
    "full",
    "unset",
    "no_geo",
    "large_radius",
    "incomplete_requisites",
    "duplicates",
    "low_attendance",
]
KIND_LABELS: dict[str, str] = {
    "school": "Maktab",
    "mtt": "MTT",
    "lyceum": "Litsey",
    "college": "Kollej / Texnikum",
    "university": "OTM",
    "state_organization": "Davlat tashkiloti",
    "private_organization": "Xususiy tashkilot",
    "company": "Korxona / Tashkilot",
    "other": "Boshqa",
}
CONTRACT_STATUS_LABELS: dict[str, str] = {"generated": "Imzo kutilmoqda", "active": "Faol"}


def occupancy_key(students: int, capacity: int | None) -> OccupancyKey:
    """Bandlik guruhi (TZ 3.3): bo'sh → sig'im kiritilmagan → 1–49% → 50–79% → 80–99% →
    to'lgan (talabalar soni sig'imga teng yoki ko'p). Chegaralar butun sonlarda aniq."""
    if students <= 0:
        return "empty"
    if not capacity or capacity <= 0:
        return "unset"
    if students >= capacity:
        return "full"
    if students * 100 < capacity * 50:
        return "p1_49"
    if students * 100 < capacity * 80:
        return "p50_79"
    return "p80_99"


async def _object_rows(db: AsyncSession, rf: ResolvedFilters, today: date) -> list[dict[str, Any]]:
    """Faol tashkilotlar: qamrovdagi talabalar, bandlik, davomat va ma'lumot sifati.

    Talabalar, bandlik va davomat — tanlangan qamrov bo'yicha; sifat bandlari (radius,
    rekvizit, dublikat) — tashkilot ma'lumotining o'zi, «Joylashuvi yo'q» esa faqat qamrovda
    talabasi borlar uchun (TZ 3.3). Faqat o'qish."""
    orgs = (
        await db.execute(
            select(*oq.QUALITY_COLUMNS, Organization.kind, Organization.capacity).where(
                Organization.is_active.is_(True)
            )
        )
    ).all()
    if not orgs:
        return []
    scope = scope_cte(rf)
    has_org = scope.c.organization_id.is_not(None)
    # Bir talabaning ikki semestri — bitta talaba
    students: dict[UUID, int] = {
        oid: int(n)
        for oid, n in (
            await db.execute(
                select(scope.c.organization_id, func.count(func.distinct(scope.c.student_id)))
                .where(has_org)
                .group_by(scope.c.organization_id)
            )
        ).all()
    }
    attendance = await _attendance_by(db, scope, "organization_id", today)
    duplicates = oq.duplicate_ids(orgs)

    out: list[dict[str, Any]] = []
    for o in orgs:
        n = students.get(o.id, 0)
        att = attendance.get(o.id, [])
        percents = [p for _, p in att]
        capacity = int(o.capacity) if o.capacity is not None else None
        missing = oq.missing_requisites(o)
        geo = oq.has_geo(o)
        flags = {
            "no_geo": not geo and n > 0,
            "large_radius": oq.large_radius(o),
            "incomplete_requisites": bool(missing),
            "duplicates": o.id in duplicates,
        }
        out.append(
            {
                "organization_id": o.id,
                "name": o.name,
                "kind": str(o.kind),
                "region": (o.region or "").strip(),
                "district": (o.district or "").strip() or None,
                "students": n,
                "capacity": capacity,
                "occupancy": occupancy_key(n, capacity),
                "occupancy_percent": (
                    round(n * 100 / capacity) if capacity is not None and capacity > 0 else None
                ),
                "has_geo": geo,
                "geo_radius_m": o.geo_radius_m,
                "missing_requisites": missing,
                "issues": [k for k in oq.ORGANIZATION_ISSUES if flags[k]],
                "attendance_percent": round(sum(percents) / len(percents)) if percents else None,
                "attendance_students": len({sid for sid, _ in att}),
                "_dup_key": oq.duplicate_key(o.name, o.district, o.region),
            }
        )
    return out


def _low_attendance(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Davomati hisoblangan talabasi `MIN_ATTENDANCE_STUDENTS` dan kam bo'lmaganlar, eng pasti
    birinchi."""
    eligible = [
        r
        for r in rows
        if r["attendance_percent"] is not None
        and r["attendance_students"] >= MIN_ATTENDANCE_STUDENTS
    ]
    return sorted(eligible, key=lambda r: (r["attendance_percent"], -r["students"], r["name"]))


def _regions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Viloyat → tuman: tashkilotlar, qamrovdagi talabalar, bo'sh tashkilotlar."""
    regions: dict[str, dict[str, Any]] = {}
    districts: dict[str, dict[str | None, dict[str, Any]]] = {}
    for r in rows:
        reg = regions.setdefault(
            r["region"], {"region": r["region"], "organizations": 0, "students": 0, "empty": 0}
        )
        dist = districts.setdefault(r["region"], {}).setdefault(
            r["district"],
            {"district": r["district"], "organizations": 0, "students": 0, "empty": 0},
        )
        for node in (reg, dist):
            node["organizations"] += 1
            node["students"] += r["students"]
            node["empty"] += int(r["students"] == 0)

    def order(node: dict[str, Any], name: str | None) -> tuple[int, int, bool, str]:
        return (-node["students"], -node["organizations"], name is None, (name or "").lower())

    return [
        {
            **reg,
            "districts": sorted(districts[key].values(), key=lambda d: order(d, d["district"])),
        }
        for key, reg in sorted(regions.items(), key=lambda kv: order(kv[1], kv[0] or None))
    ]


def _kinds(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kinds: dict[str, dict[str, Any]] = {}
    for r in rows:
        k = kinds.setdefault(
            r["kind"], {"kind": r["kind"], "organizations": 0, "students": 0, "empty": 0, "full": 0}
        )
        k["organizations"] += 1
        k["students"] += r["students"]
        k["empty"] += int(r["students"] == 0)
        k["full"] += int(r["occupancy"] == "full")
    return sorted(kinds.values(), key=lambda k: (-k["organizations"], k["kind"]))


async def _area_counts(db: AsyncSession, rf: ResolvedFilters) -> tuple[int, int]:
    """Ochiq (faol) hududlar va ulardan qamrovda talabasi borlari."""
    total = int(
        (await db.execute(select(func.count(Area.id)).where(Area.is_active.is_(True)))).scalar_one()
    )
    if not total:
        return 0, 0
    scope = scope_cte(rf)
    hosting = int(
        (
            await db.execute(
                select(func.count(func.distinct(scope.c.area_id)))
                .select_from(scope)
                .join(Area, Area.id == scope.c.area_id)
                .where(Area.is_active.is_(True))
            )
        ).scalar_one()
    )
    return total, hosting


async def _contracts_ending(
    db: AsyncSession, rf: ResolvedFilters, today: date
) -> list[dict[str, Any]]:
    """`CONTRACT_ENDING_DAYS` kun ichida tugaydigan shartnomalar (imzo kutilayotgan yoki faol).
    Yil va amaliyot turi — shartnomaning o'zidan; fakultet tanlansa — shu fakultet talabalari
    biriktirilgan tashkilotlar shartnomalari. Semestr shartnomaga taalluqli emas."""
    students = case(
        (
            func.jsonb_typeof(Contract.students) == "array",
            func.jsonb_array_length(Contract.students),
        ),
        else_=0,
    )
    stmt = (
        select(
            Contract.id,
            Contract.number,
            Contract.organization_id,
            Organization.name.label("organization_name"),
            Contract.start_date,
            Contract.end_date,
            Contract.status,
            students.label("students"),
        )
        .join(Organization, Organization.id == Contract.organization_id)
        .where(
            Contract.status.in_(CONTRACT_ENDING_STATUSES),
            Contract.end_date >= today,
            Contract.end_date <= today + timedelta(days=CONTRACT_ENDING_DAYS),
        )
        .order_by(Contract.end_date, Contract.number)
    )
    if rf.year_id is not None:
        stmt = stmt.where(Contract.academic_year_id == rf.year_id)
    if rf.practice_type_id is not None:
        stmt = stmt.where(Contract.practice_type_id == rf.practice_type_id)
    if rf.faculty_id is not None:
        scope = scope_cte(rf)
        stmt = stmt.where(
            Contract.organization_id.in_(
                select(scope.c.organization_id).where(scope.c.organization_id.is_not(None))
            )
        )
    return [
        {
            "contract_id": r.id,
            "number": r.number,
            "organization_id": r.organization_id,
            "organization_name": r.organization_name,
            "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat(),
            "days_left": (r.end_date - today).days,
            "status": str(r.status),
            "students": int(r.students or 0),
        }
        for r in (await db.execute(stmt)).all()
    ]


def _objects_summary(
    rows: list[dict[str, Any]], areas: int, areas_with_students: int
) -> dict[str, Any]:
    occupancy = dict.fromkeys(OCCUPANCY_KEYS, 0)
    for r in rows:
        occupancy[r["occupancy"]] += 1
    with_students = sum(1 for r in rows if r["students"] > 0)
    return {
        "thresholds": {
            "large_radius_m": oq.LARGE_RADIUS_M,
            "min_attendance_students": MIN_ATTENDANCE_STUDENTS,
            "contract_ending_days": CONTRACT_ENDING_DAYS,
        },
        "cards": {
            "organizations": len(rows),
            "with_students": with_students,
            "empty": len(rows) - with_students,
            "full": occupancy["full"],
            "areas": areas,
            "areas_with_students": areas_with_students,
            "students": sum(r["students"] for r in rows),
        },
        "occupancy": [{"key": k, "count": occupancy[k]} for k in OCCUPANCY_KEYS],
        "quality": {
            **{k: sum(1 for r in rows if k in r["issues"]) for k in oq.ORGANIZATION_ISSUES},
            "duplicate_groups": len({r["_dup_key"] for r in rows if "duplicates" in r["issues"]}),
            "missing_requisites": {
                f: sum(1 for r in rows if f in r["missing_requisites"]) for f in oq.REQUISITE_FIELDS
            },
        },
    }


async def _objects_data(
    db: AsyncSession, rf: ResolvedFilters
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    today = today_uzb()
    rows = await _object_rows(db, rf, today)
    areas, areas_with_students = await _area_counts(db, rf)
    low = _low_attendance(rows)
    data = {
        "today": today.isoformat(),
        "filters_summary": rf.summary,
        **_objects_summary(rows, areas, areas_with_students),
        "low_attendance": [_public(r) for r in low[:LOW_ATTENDANCE_TOP]],
        "low_attendance_total": len(low),
        "regions": _regions(rows),
        "kinds": _kinds(rows),
        "contracts_ending": await _contracts_ending(db, rf, today),
    }
    return data, rows


async def objects_overview(db: AsyncSession, rf: ResolvedFilters) -> dict[str, Any]:
    data, _rows = await _objects_data(db, rf)
    return data


def _object_matches(r: dict[str, Any], key: ObjectItemKey) -> bool:
    match key:
        case "all":
            return True
        case "with_students":
            return bool(r["students"] > 0)
        case "empty" | "p1_49" | "p50_79" | "p80_99" | "full" | "unset":
            return bool(r["occupancy"] == key)
        case "no_geo" | "large_radius" | "incomplete_requisites" | "duplicates":
            return key in r["issues"]
        case "low_attendance":
            return (
                r["attendance_percent"] is not None
                and r["attendance_students"] >= MIN_ATTENDANCE_STUDENTS
            )


async def object_items(
    db: AsyncSession,
    rf: ResolvedFilters,
    *,
    key: ObjectItemKey = "all",
    kind: str | None = None,
    region: str | None = None,
    district: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """Obyektlar ro'yxati: karta/guruh/sifat bandi kaliti + tur, viloyat, tuman (hudud
    jadvalidagi aniq qiymat; ko'rsatilmaganlar — `NOT_SPECIFIED`)."""
    rows = [r for r in await _object_rows(db, rf, today_uzb()) if _object_matches(r, key)]
    if kind is not None:
        rows = [r for r in rows if r["kind"] == kind]
    if region is not None:
        wanted_region = "" if region == NOT_SPECIFIED else region.strip()
        rows = [r for r in rows if r["region"] == wanted_region]
    if district is not None:
        wanted = None if district == NOT_SPECIFIED else (district.strip() or None)
        rows = [r for r in rows if r["district"] == wanted]
    if key == "low_attendance":
        rows.sort(key=lambda r: (r["attendance_percent"], -r["students"], r["name"]))
    elif key == "duplicates":
        rows.sort(key=lambda r: (r["_dup_key"], r["name"]))
    else:
        rows.sort(key=lambda r: (-r["students"], r["name"]))
    start = (page - 1) * page_size
    return {
        "items": [_public(r) for r in rows[start : start + page_size]],
        "total": len(rows),
        "page": page,
        "page_size": page_size,
    }


def objects_sheets(data: dict[str, Any], rows: list[dict[str, Any]], summary: str) -> list[Sheet]:
    cards, quality = data["cards"], data["quality"]
    summary_rows: list[list[Any]] = [
        ["Hamkor tashkilotlar (faol)", cards["organizations"]],
        ["Talaba bor", cards["with_students"]],
        ["Bo'sh", cards["empty"]],
        ["Sig'imi to'lgan", cards["full"]],
        ["Ochiq hududlar", cards["areas"]],
        ["Qamrovdagi talabalar (tashkilotlarda)", cards["students"]],
        *[[f"Bandlik: {OCCUPANCY_LABELS[o['key']]}", o["count"]] for o in data["occupancy"]],
        ["Talabasi bor, xaritada joylashuvi yo'q", quality["no_geo"]],
        [f"Radiusi {oq.LARGE_RADIUS_M} m dan katta", quality["large_radius"]],
        ["Rekvizitlari to'liq emas", quality["incomplete_requisites"]],
        *[
            [f"— {oq.REQUISITE_LABELS[f]} kiritilmagan", n]
            for f, n in quality["missing_requisites"].items()
        ],
        ["Ehtimoliy dublikatlar (tashkilot)", quality["duplicates"]],
        ["Ehtimoliy dublikatlar (guruh)", quality["duplicate_groups"]],
        [
            f"{CONTRACT_ENDING_DAYS} kun ichida tugaydigan shartnomalar",
            len(data["contracts_ending"]),
        ],
    ]
    ordered = sorted(rows, key=lambda r: (r["region"], r["district"] or "", r["name"]))
    return [
        Sheet(
            title="Obyektlar holati",
            sheet_name="Holat",
            columns=[Column("Ko'rsatkich"), Column("Qiymat")],
            rows=summary_rows,
            filters_summary=summary,
        ),
        Sheet(
            title="Obyektlar holati — tashkilotlar",
            sheet_name="Tashkilotlar",
            columns=[
                Column("Tashkilot"),
                Column("Turi"),
                Column("Viloyat"),
                Column("Tuman"),
                Column("Talabalar"),
                Column("Sig'im"),
                Column("Bandlik", "0%"),
                Column("Xaritada joylashuvi"),
                Column("Radius, m"),
                Column("Kiritilmagan rekvizitlar"),
                Column("Ehtimoliy dublikat"),
                Column("Davomat", "0%"),
            ],
            rows=[
                [
                    r["name"],
                    KIND_LABELS.get(r["kind"], r["kind"]),
                    r["region"] or None,
                    r["district"],
                    r["students"],
                    r["capacity"],
                    r["occupancy_percent"],
                    "bor" if r["has_geo"] else "yo'q",
                    r["geo_radius_m"],
                    ", ".join(oq.REQUISITE_LABELS[f] for f in r["missing_requisites"]) or None,
                    "ha" if "duplicates" in r["issues"] else None,
                    r["attendance_percent"],
                ]
                for r in ordered
            ],
            filters_summary=summary,
            totals={4: "SUM", 5: "SUM"},
        ),
        Sheet(
            title="Obyektlar holati — hududlar",
            sheet_name="Hududlar",
            columns=[
                Column("Viloyat"),
                Column("Tuman"),
                Column("Tashkilotlar"),
                Column("Talabalar"),
                Column("Bo'sh tashkilotlar"),
            ],
            rows=[
                [
                    reg["region"] or None,
                    d["district"],
                    d["organizations"],
                    d["students"],
                    d["empty"],
                ]
                for reg in data["regions"]
                for d in reg["districts"]
            ],
            filters_summary=summary,
            totals={2: "SUM", 3: "SUM", 4: "SUM"},
        ),
        Sheet(
            title=f"{CONTRACT_ENDING_DAYS} kun ichida tugaydigan shartnomalar",
            sheet_name="Shartnomalar",
            columns=[
                Column("Shartnoma raqami"),
                Column("Tashkilot"),
                Column("Boshlanish"),
                Column("Tugash"),
                Column("Qolgan kun"),
                Column("Holat"),
                Column("Talabalar"),
            ],
            rows=[
                [
                    c["number"],
                    c["organization_name"],
                    date.fromisoformat(c["start_date"]).strftime("%d.%m.%Y"),
                    date.fromisoformat(c["end_date"]).strftime("%d.%m.%Y"),
                    c["days_left"],
                    CONTRACT_STATUS_LABELS.get(c["status"], c["status"]),
                    c["students"],
                ]
                for c in data["contracts_ending"]
            ],
            filters_summary=summary,
        ),
    ]


async def objects_excel_data(
    db: AsyncSession, rf: ResolvedFilters
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Excel uchun: holat + barcha faol tashkilotlar."""
    return await _objects_data(db, rf)
