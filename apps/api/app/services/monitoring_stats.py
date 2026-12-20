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

from sqlalchemy import Date, DateTime, Integer, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import CTE

from app.core.clock import UZB_TZ, today_uzb
from app.models.academic import Direction, Faculty, Group
from app.models.enums import AssignmentStatus, JournalStatus, TaskStatus
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.task import JournalEntry, LessonAnalysis, Task, TaskTemplate
from app.models.user import User
from app.services.excel_reports import Column, ResolvedFilters, Sheet, full_name
from app.services.pending_reviews import ACTIVE_COMPLETED_STATUSES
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
