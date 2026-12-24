"""Monitoring → Tahlil: Excel hisobotlar (2026-12-03).

5 ta hisobot — rahbarlar, umumiy talabalar, davomat, obyektlar, fakultet statistikasi.

Qoidalar (foydalanuvchi tasdiqlagan):
- Davr: tanlangan o'quv yili; berilmasa — faol o'quv yili; "all" — barcha yillar.
- Amaliyotlar: Qoralama + Faol + Yakunlangan. Bekor qilingan va arxivlanganlar kirmaydi.
  Davomat hisobotida faqat Faol + Yakunlangan (qoralamada davomat bo'lmaydi).
- Fakultet / guruh — biriktirish paytidagi guruh (snapshot), bo'lmasa talabaning hozirgi guruhi
  (davomat dashboardi bilan bir xil).
- Davomat foizi — davomat jadvali/dashboardi bilan AYNAN bir xil formula (bugungacha).
- Fakultet admini faqat o'z fakultetini oladi (endpoint `faculty_id` ni majburlaydi).

Ma'lumot faqat o'qiladi. Yagona istisno — davomat foizidan oldin dashboard kabi
`sync_missed_attendance_days` (o'tgan qolib ketgan kunlarni qizil qilish) chaqiriladi.
"""

from __future__ import annotations

import io
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import today_uzb
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.area import Area
from app.models.attendance import AttendanceDay
from app.models.enums import AssignmentStatus, AttendanceDayStatus, Semester, StudentStatus
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor
from app.models.user import User
from app.services.attendance_stats import compute_percent, expected_days

UNIVERSITY_NAME = "CHIRCHIQ DAVLAT PEDAGOGIKA UNIVERSITETI"
NO_SUPERVISOR = "Biriktirilmagan"
DASH = "—"

#: Ranglar (topshiriq bo'yicha)
HEADER_FILL = "D9E1F2"
TOTAL_FILL = "F2F2F2"
RED_FILL = "FFC7CE"
GREEN_FILL = "C6EFCE"
YELLOW_FILL = "FFEB9C"
#: Davomat ustunini bo'yash chegarasi (%) — topshiriqda 80
ATTENDANCE_GOOD_FROM = 80

#: Jadval sarlavhasi qatori (1–3 — universitet, hisobot nomi, sana; 4 — filtrlar)
HEADER_ROW = 5
#: IN (...) ro'yxati bo'lagi — asyncpg parametr chegarasi (32767) dan ancha past
IN_CHUNK = 5000

REPORT_STATUSES: tuple[AssignmentStatus, ...] = (
    AssignmentStatus.DRAFT,
    AssignmentStatus.ACTIVE,
    AssignmentStatus.COMPLETED,
)
ATTENDANCE_STATUSES: tuple[AssignmentStatus, ...] = (
    AssignmentStatus.ACTIVE,
    AssignmentStatus.COMPLETED,
)


# ─── Filtrlar ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ReportFilters:
    """Endpoint'dan keladigan (fakultet doirasi qo'llangan) filtrlar.

    academic_year_id: None — faol o'quv yili, "all" — barcha yillar, aks holda UUID.
    """

    academic_year_id: UUID | str | None = None
    semester: Semester | None = None
    faculty_id: UUID | None = None
    course: int | None = None
    practice_type_id: UUID | None = None


@dataclass
class ResolvedFilters:
    year_id: UUID | None
    semester: Semester | None
    faculty_id: UUID | None
    course: int | None
    practice_type_id: UUID | None
    #: Excel 4-qatoriga yoziladigan matn (masalan "O'quv yili: 2025-2026 · Kurs: 3")
    summary: str = ""


SEMESTER_LABELS = {Semester.FALL: "Kuzgi", Semester.SPRING: "Bahorgi"}


async def resolve_filters(db: AsyncSession, f: ReportFilters) -> ResolvedFilters:
    """Faol yilni aniqlaydi va filtr nomlarini (sarlavha uchun) yig'adi."""
    year_id: UUID | None
    year_name: str | None = None
    if f.academic_year_id == "all":
        year_id = None
    elif f.academic_year_id is None:
        row = (
            await db.execute(
                select(AcademicYear.id, AcademicYear.name)
                .where(AcademicYear.is_active.is_(True))
                .order_by(AcademicYear.start_date.desc())
                .limit(1)
            )
        ).first()
        year_id, year_name = (row[0], row[1]) if row else (None, None)
    else:
        year_id = f.academic_year_id if isinstance(f.academic_year_id, UUID) else None
        if year_id is not None:
            year_name = (
                await db.execute(select(AcademicYear.name).where(AcademicYear.id == year_id))
            ).scalar_one_or_none()

    parts = [f"O'quv yili: {year_name or 'barchasi'}"]
    if f.semester is not None:
        parts.append(f"Semestr: {SEMESTER_LABELS.get(f.semester, f.semester.value)}")
    if f.faculty_id is not None:
        fac = (
            await db.execute(select(Faculty.name).where(Faculty.id == f.faculty_id))
        ).scalar_one_or_none()
        parts.append(f"Fakultet: {fac or DASH}")
    if f.course is not None:
        parts.append(f"Kurs: {f.course}")
    if f.practice_type_id is not None:
        pt = (
            await db.execute(select(PracticeType.name).where(PracticeType.id == f.practice_type_id))
        ).scalar_one_or_none()
        parts.append(f"Amaliyot turi: {pt or DASH}")

    return ResolvedFilters(
        year_id=year_id,
        semester=f.semester,
        faculty_id=f.faculty_id,
        course=f.course,
        practice_type_id=f.practice_type_id,
        summary=" · ".join(parts),
    )


# ─── Ma'lumot yig'ish ─────────────────────────────────────────────────────────


def full_name(last: str | None, first: str | None, middle: str | None) -> str:
    return " ".join(p for p in (last, first, middle) if p) or DASH


def join_address(*parts: str | None) -> str:
    return ", ".join(p.strip() for p in parts if p and p.strip()) or DASH


def assignment_select(rf: ResolvedFilters, statuses: Sequence[AssignmentStatus]) -> Select[Any]:
    """Har bir biriktirish uchun bitta qator: talaba, akademik kontekst, rahbar, obyekt."""
    grp = aliased(Group)
    direction = aliased(Direction)
    faculty = aliased(Faculty)
    stu_user = aliased(User)
    sup_user = aliased(User)
    course_expr = func.coalesce(PracticeAssignment.course, grp.course)

    stmt = (
        select(
            PracticeAssignment.id.label("assignment_id"),
            PracticeAssignment.student_id,
            PracticeAssignment.status,
            PracticeAssignment.start_date,
            PracticeAssignment.end_date,
            PracticeAssignment.required_weekdays,
            stu_user.last_name.label("stu_last"),
            stu_user.first_name.label("stu_first"),
            stu_user.middle_name.label("stu_middle"),
            grp.name.label("group_name"),
            course_expr.label("course"),
            direction.name.label("direction_name"),
            faculty.id.label("faculty_id"),
            faculty.name.label("faculty_name"),
            PracticeAssignment.supervisor_id,
            sup_user.last_name.label("sup_last"),
            sup_user.first_name.label("sup_first"),
            sup_user.middle_name.label("sup_middle"),
            PracticeType.name.label("practice_type_name"),
            PracticeAssignment.organization_id,
            Organization.name.label("org_name"),
            Organization.director_full_name.label("org_director"),
            Organization.region.label("org_region"),
            Organization.district.label("org_district"),
            Organization.address_line.label("org_address"),
            PracticeAssignment.area_id,
            Area.name.label("area_name"),
            Area.region.label("area_region"),
            Area.district.label("area_district"),
        )
        .select_from(PracticeAssignment)
        .join(Student, Student.id == PracticeAssignment.student_id)
        .join(stu_user, stu_user.id == Student.user_id)
        # Biriktirish paytidagi guruh (snapshot), bo'lmasa talabaning hozirgi guruhi
        .outerjoin(grp, grp.id == func.coalesce(PracticeAssignment.group_id, Student.group_id))
        .outerjoin(direction, direction.id == grp.direction_id)
        .outerjoin(faculty, faculty.id == direction.faculty_id)
        .outerjoin(Supervisor, Supervisor.id == PracticeAssignment.supervisor_id)
        .outerjoin(sup_user, sup_user.id == Supervisor.user_id)
        .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
        .outerjoin(Organization, Organization.id == PracticeAssignment.organization_id)
        .outerjoin(Area, Area.id == PracticeAssignment.area_id)
        .where(
            PracticeAssignment.status.in_(statuses),
            PracticeAssignment.is_archived.is_(False),
        )
        .order_by(faculty.name, grp.name, stu_user.last_name, stu_user.first_name)
    )
    if rf.year_id is not None:
        stmt = stmt.where(PracticeAssignment.academic_year_id == rf.year_id)
    if rf.semester is not None:
        stmt = stmt.where(PracticeAssignment.semester == rf.semester)
    if rf.practice_type_id is not None:
        stmt = stmt.where(PracticeAssignment.practice_type_id == rf.practice_type_id)
    if rf.faculty_id is not None:
        stmt = stmt.where(direction.faculty_id == rf.faculty_id)
    if rf.course is not None:
        stmt = stmt.where(course_expr == rf.course)
    return stmt


async def load_assignments(
    db: AsyncSession, rf: ResolvedFilters, statuses: Sequence[AssignmentStatus] = REPORT_STATUSES
) -> list[dict[str, Any]]:
    result = (await db.execute(assignment_select(rf, statuses))).mappings().all()
    rows: list[dict[str, Any]] = [{str(k): v for k, v in r.items()} for r in result]
    for r in rows:
        r["student_name"] = full_name(r["stu_last"], r["stu_first"], r["stu_middle"])
        r["supervisor_name"] = (
            full_name(r["sup_last"], r["sup_first"], r["sup_middle"])
            if r["supervisor_id"]
            else NO_SUPERVISOR
        )
        if r["organization_id"]:
            r["object_key"] = ("org", r["organization_id"])
            r["object_name"] = r["org_name"] or DASH
            r["object_address"] = join_address(r["org_region"], r["org_district"], r["org_address"])
            r["object_head"] = r["org_director"] or DASH
        elif r["area_id"]:
            r["object_key"] = ("area", r["area_id"])
            r["object_name"] = r["area_name"] or DASH
            r["object_address"] = join_address(r["area_region"], r["area_district"])
            r["object_head"] = DASH  # hududda muassasa rahbari yo'q
        else:
            r["object_key"] = None
            r["object_name"] = r["object_address"] = r["object_head"] = DASH
    return rows


async def attach_attendance(db: AsyncSession, rows: list[dict[str, Any]]) -> None:
    """Har bir qatorga bugungacha davomat: jami (kerakli) kunlar, kelgan, kelmagan, foiz.

    Formula davomat dashboardi bilan bir xil (`compute_percent`, upto=bugun). Hali boshlanmagan
    amaliyot — foiz None.
    """
    if not rows:
        return
    from app.services.attendance import sync_missed_attendance_days

    # Dashboard kabi: o'tgan qolib ketgan kunlar avval qizil qilinadi
    # (vaqt oralig'i bilan cheklangan)
    await sync_missed_attendance_days(db)
    today = today_uzb()
    ids = [r["assignment_id"] for r in rows]
    is_green = AttendanceDay.status == AttendanceDayStatus.GREEN
    by_id: dict[UUID, tuple[int, int]] = {}
    # Bo'laklab: asyncpg bitta so'rovda 32767 dan ortiq parametr qabul qilmaydi
    # ("Barcha yillar" tanlansa biriktirishlar soni shundan oshishi mumkin)
    for i in range(0, len(ids), IN_CHUNK):
        agg = (
            await db.execute(
                select(
                    AttendanceDay.assignment_id,
                    func.count().filter(is_green, AttendanceDay.date <= today).label("green"),
                    func.count().filter(AttendanceDay.date <= today).label("records"),
                )
                .where(AttendanceDay.assignment_id.in_(ids[i : i + IN_CHUNK]))
                .group_by(AttendanceDay.assignment_id)
            )
        ).all()
        by_id.update({a[0]: (a[1] or 0, a[2] or 0) for a in agg})
    for r in rows:
        green, records = by_id.get(r["assignment_id"], (0, 0))
        exp = expected_days(r["start_date"], r["end_date"], r["required_weekdays"], upto=today)
        total = records if exp is None else exp
        r["days_total"] = total
        r["days_present"] = green
        r["days_absent"] = max(0, total - green)
        r["percent"] = compute_percent(
            green=green,
            record_total=records,
            start=r["start_date"],
            end=r["end_date"],
            weekdays=r["required_weekdays"],
            upto=today,
        )


def _mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def leaders_rows(rows: list[dict[str, Any]]) -> list[list[Any]]:
    """Fakultet + guruh + kurs + rahbar + amaliyot turi kesimida talabalar soni."""
    buckets: dict[tuple[Any, ...], set[UUID]] = defaultdict(set)
    for r in rows:
        key = (
            r["faculty_name"] or DASH,
            r["group_name"] or DASH,
            r["course"],
            r["supervisor_name"],
            r["practice_type_name"] or DASH,
        )
        buckets[key].add(r["student_id"])
    ordered = sorted(
        buckets.items(),
        key=lambda kv: (
            kv[0][0],
            kv[0][1],
            kv[0][3] == NO_SUPERVISOR,  # biriktirilmaganlar guruh oxirida
            kv[0][3],
            kv[0][4],
        ),
    )
    return [
        [faculty, group, course if course is not None else DASH, len(students), sup, ptype]
        for (faculty, group, course, sup, ptype), students in ordered
    ]


def general_rows(rows: list[dict[str, Any]]) -> list[list[Any]]:
    return [
        [
            r["student_name"],
            r["faculty_name"] or DASH,
            r["direction_name"] or DASH,
            r["group_name"] or DASH,
            r["supervisor_name"],
            r["object_name"],
            r["object_address"],
            r["object_head"],
            r["practice_type_name"] or DASH,
        ]
        for r in rows
    ]


def attendance_rows(rows: list[dict[str, Any]]) -> list[list[Any]]:
    return [
        [
            r["student_name"],
            r["faculty_name"] or DASH,
            r["group_name"] or DASH,
            r["supervisor_name"],
            r["days_total"],
            r["days_present"],
            r["days_absent"],
            r["percent"],
        ]
        for r in rows
    ]


def objects_rows(rows: list[dict[str, Any]]) -> list[list[Any]]:
    agg: dict[Any, dict[str, Any]] = {}
    for r in rows:
        if r["object_key"] is None:
            continue
        o = agg.setdefault(
            r["object_key"],
            {
                "name": r["object_name"],
                "address": r["object_address"],
                "head": r["object_head"],
                "students": set(),
                "faculties": set(),
                "types": set(),
            },
        )
        o["students"].add(r["student_id"])
        if r["faculty_name"]:
            o["faculties"].add(r["faculty_name"])
        if r["practice_type_name"]:
            o["types"].add(r["practice_type_name"])
    ordered = sorted(agg.values(), key=lambda o: (-len(o["students"]), o["name"]))
    return [
        [
            o["name"],
            o["address"],
            o["head"],
            len(o["students"]),
            ", ".join(sorted(o["faculties"])) or DASH,
            ", ".join(sorted(o["types"])) or DASH,
        ]
        for o in ordered
    ]


@dataclass
class FacultyStat:
    name: str
    total: int = 0
    assigned: int = 0
    #: 2-OTM (saytda amaliyot o'tmaydi) va biriktirilmagan — «biriktirilmagan»ga kirmaydi
    exempt: int = 0
    supervisors: set[UUID] = field(default_factory=set)
    objects: set[Any] = field(default_factory=set)
    percents: list[float] = field(default_factory=list)

    @property
    def unassigned(self) -> int:
        return max(0, self.total - self.assigned - self.exempt)


async def faculty_stats(
    db: AsyncSession, rf: ResolvedFilters, rows: list[dict[str, Any]]
) -> tuple[list[FacultyStat], FacultyStat]:
    """Fakultet kesimi + JAMI.

    Jami talabalar — fakultetda o'qiyotgan ("studying") talabalar (hozirgi guruhi bo'yicha;
    kurs filtri guruh kursiga qo'llanadi), 2-OTM ham shu jumladan. Biriktirilgan — shulardan
    tanlangan davrda rahbarli (bekor qilinmagan, arxivlanmagan) amaliyoti borlar. 2-OTM —
    biriktirilmagan 2-OTM talabalar (saytda amaliyot o'tmaydi): «biriktirilmagan»ga kirmaydi.
    Rahbarlar / obyektlar soni — takrorsiz.
    O'rtacha davomat — talaba-amaliyot foizlarining oddiy o'rtachasi (dashboard bilan bir xil).
    """
    supervised = select(PracticeAssignment.student_id).where(
        PracticeAssignment.status.in_(REPORT_STATUSES),
        PracticeAssignment.is_archived.is_(False),
        PracticeAssignment.supervisor_id.is_not(None),
    )
    if rf.year_id is not None:
        supervised = supervised.where(PracticeAssignment.academic_year_id == rf.year_id)
    if rf.semester is not None:
        supervised = supervised.where(PracticeAssignment.semester == rf.semester)
    if rf.practice_type_id is not None:
        supervised = supervised.where(PracticeAssignment.practice_type_id == rf.practice_type_id)

    student_join = (Student.group_id == Group.id) & (Student.status == StudentStatus.STUDYING)
    if rf.course is not None:
        student_join = student_join & (Group.course == rf.course)
    stmt = (
        select(
            Faculty.id,
            Faculty.name,
            func.count(Student.id).label("total"),
            func.count(Student.id).filter(Student.id.in_(supervised)).label("assigned"),
            func.count(Student.id)
            .filter(Student.practice_exempt.is_(True), Student.id.not_in(supervised))
            .label("exempt"),
        )
        .select_from(Faculty)
        .outerjoin(Direction, Direction.faculty_id == Faculty.id)
        .outerjoin(Group, Group.direction_id == Direction.id)
        .outerjoin(Student, student_join)
        .group_by(Faculty.id, Faculty.name)
        .order_by(Faculty.name)
    )
    if rf.faculty_id is not None:
        stmt = stmt.where(Faculty.id == rf.faculty_id)

    stats: dict[UUID, FacultyStat] = {}
    for fid, name, total, assigned, exempt in (await db.execute(stmt)).all():
        stats[fid] = FacultyStat(
            name=name, total=total or 0, assigned=assigned or 0, exempt=exempt or 0
        )

    overall = FacultyStat(name="JAMI")
    for r in rows:
        st = stats.get(r["faculty_id"])
        targets = [overall] + ([st] if st is not None else [])
        for t in targets:
            if r["supervisor_id"]:
                t.supervisors.add(r["supervisor_id"])
            if r["object_key"] is not None:
                t.objects.add(r["object_key"])
            if r.get("percent") is not None:
                t.percents.append(r["percent"])
    overall.total = sum(s.total for s in stats.values())
    overall.assigned = sum(s.assigned for s in stats.values())
    overall.exempt = sum(s.exempt for s in stats.values())
    return list(stats.values()), overall


# ─── Excel yaratish ───────────────────────────────────────────────────────────


@dataclass
class Column:
    title: str
    #: Excel raqam formati (masalan foiz uchun "0%")
    number_format: str | None = None
    #: Ustun kengligi yuqori chegarasi (belgi)
    max_width: int = 50


@dataclass
class Sheet:
    title: str
    sheet_name: str
    columns: list[Column]
    #: T/R ustunisiz ma'lumot qatorlari (T/R avtomatik qo'shiladi)
    rows: list[list[Any]]
    filters_summary: str = ""
    report_date: date | None = None
    #: Jami qatori: (ustun indeksi 0-dan, T/R hisobga olinmagan) → qiymat yoki "SUM"/"AVERAGE"
    totals: dict[int, Any] | None = None
    totals_label: str = "JAMI"
    #: Ma'lumot katagini bo'yash: (ustun indeksi, qiymat) → rang yoki None
    cell_fill: Callable[[int, Any], str | None] | None = None


def _col_letter(idx: int) -> str:
    from openpyxl.utils import get_column_letter

    return str(get_column_letter(idx))


def clean_text(value: Any) -> Any:
    """Excel'ga yozib bo'lmaydigan boshqaruv belgilarini olib tashlaydi (masalan HEMIS yoki
    nusxa-ko'chirishdan qolgan \\x0b) — aks holda butun hisobot xato bilan to'xtaydi."""
    if not isinstance(value, str):
        return value
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    return ILLEGAL_CHARACTERS_RE.sub("", value)


def put_text_cell(ws: Any, row: int, column: int, value: Any) -> Any:
    """Matn katagi: "=" bilan boshlangan matn formula bo'lib ishlamasin (formula in'eksiyasi —
    masalan tashkilot nomiga yozilgan "=HYPERLINK(...)"), doim oddiy matn sifatida yoziladi."""
    value = clean_text(value)
    c = ws.cell(row=row, column=column, value=value)
    if isinstance(value, str) and value.startswith("="):
        c.data_type = "s"
    return c


def build_workbook(sheet: Sheet) -> bytes:
    """Umumiy shakl: 1 — universitet, 2 — hisobot nomi, 3 — sana, 4 — filtrlar,
    5 — jadval sarlavhasi, 6+ — ma'lumot, oxirida (bo'lsa) jami qatori."""
    return build_workbook_multi([sheet])


def build_workbook_multi(sheets: Sequence[Sheet]) -> bytes:
    """Bir nechta varaqli kitob (monitoring bo'limlari, 2026-12-20) — har varaq `build_workbook`
    shaklida. Bitta varaq bilan natija `build_workbook` bilan aynan bir xil."""
    from openpyxl import Workbook

    wb = Workbook()
    for i, sheet in enumerate(sheets):
        ws = wb.active if i == 0 else wb.create_sheet()
        _fill_worksheet(ws, sheet)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fill_worksheet(ws: Any, sheet: Sheet) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.page import PageMargins

    ws.title = sheet.sheet_name

    headers = ["T/R"] + [c.title for c in sheet.columns]
    n_cols = len(headers)
    last_col = _col_letter(n_cols)
    thin = Side(style="thin", color="808080")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", start_color=HEADER_FILL, end_color=HEADER_FILL)
    total_fill = PatternFill("solid", start_color=TOTAL_FILL, end_color=TOTAL_FILL)

    def merged_line(row: int, text: str, font: Font, horizontal: str) -> None:
        ws.merge_cells(f"A{row}:{last_col}{row}")
        c = put_text_cell(ws, row, 1, text)
        c.font = font
        c.alignment = Alignment(horizontal=horizontal, vertical="center", wrap_text=True)

    report_date = sheet.report_date or today_uzb()
    merged_line(1, UNIVERSITY_NAME, Font(bold=True, size=14), "center")
    merged_line(2, sheet.title, Font(bold=True, size=12), "center")
    merged_line(3, f"Sana: {report_date:%d.%m.%Y}", Font(size=10), "right")
    if sheet.filters_summary:
        merged_line(4, sheet.filters_summary, Font(italic=True, size=9, color="595959"), "left")
    ws.row_dimensions[1].height = 22
    ws.row_dimensions[2].height = 18

    # Jadval sarlavhasi
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=HEADER_ROW, column=ci, value=h)
        c.font = Font(bold=True)
        c.fill = header_fill
        c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    widths = [len(h) for h in headers]
    first_data = HEADER_ROW + 1
    for ri, data in enumerate(sheet.rows):
        row_no = first_data + ri
        values = [ri + 1, *data]
        for ci, value in enumerate(values, start=1):
            col = sheet.columns[ci - 2] if ci > 1 else None
            out = value
            is_pct = bool(col and col.number_format and col.number_format.endswith("%"))
            if is_pct and isinstance(value, int | float):
                out = value / 100  # Excel foizi: 85 → 0.85 ("85%")
            if value is None:
                out = DASH
            c = put_text_cell(ws, row_no, ci, out)
            c.border = border
            c.alignment = Alignment(
                vertical="top",
                wrap_text=True,
                horizontal="center" if ci == 1 or isinstance(out, int | float) else None,
            )
            if col and col.number_format and isinstance(out, int | float):
                c.number_format = col.number_format
            if sheet.cell_fill and ci > 1:
                color = sheet.cell_fill(ci - 2, value)
                if color:
                    c.fill = PatternFill("solid", start_color=color, end_color=color)
            text = (
                f"{value}%"
                if col and col.number_format and isinstance(value, int | float)
                else str(out)
            )
            widths[ci - 1] = max(widths[ci - 1], len(text))

    last_row = first_data + len(sheet.rows) - 1 if sheet.rows else HEADER_ROW
    if sheet.totals is not None:
        total_row = last_row + 1
        first_ref, last_ref = first_data, max(last_row, first_data)
        lc = ws.cell(row=total_row, column=1, value=None)
        lc.border = border
        lc.fill = total_fill
        label_col = 2
        for ci in range(2, n_cols + 1):
            idx = ci - 2
            col = sheet.columns[idx]
            spec = sheet.totals.get(idx)
            total_value: Any = None
            if ci == label_col and idx not in sheet.totals:
                total_value = sheet.totals_label
            elif spec == "SUM":
                letter = _col_letter(ci)
                total_value = f"=SUM({letter}{first_ref}:{letter}{last_ref})" if sheet.rows else 0
            elif idx in sheet.totals and spec is None:
                total_value = DASH
            elif spec is not None:
                is_pct = bool(col.number_format and col.number_format.endswith("%"))
                total_value = spec / 100 if is_pct and isinstance(spec, int | float) else spec
            c = ws.cell(row=total_row, column=ci, value=total_value)
            c.font = Font(bold=True)
            c.fill = total_fill
            c.border = border
            c.alignment = Alignment(
                vertical="top",
                wrap_text=True,
                horizontal="center" if ci != label_col else None,
            )
            if col.number_format and (spec == "SUM" or isinstance(spec, int | float)):
                c.number_format = col.number_format
        last_row = total_row

    # Ustun kengligi — kontentga qarab (openpyxl'da avto-fit yo'q, belgilar soni bo'yicha)
    ws.column_dimensions["A"].width = max(5, widths[0] + 2)
    for ci in range(2, n_cols + 1):
        cap = sheet.columns[ci - 2].max_width
        ws.column_dimensions[_col_letter(ci)].width = min(cap, max(8, widths[ci - 1] + 2))

    # Chop etish: gorizontal A4, tor chetlar (0.5 sm ≈ 0.2 dyuym), pastda sahifa raqami
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_margins = PageMargins(left=0.2, right=0.2, top=0.2, bottom=0.4, header=0.1, footer=0.2)
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"{HEADER_ROW}:{HEADER_ROW}"
    ws.print_area = f"A1:{last_col}{last_row}"
    ws.oddFooter.center.text = "&P / &N"
    ws.freeze_panes = f"A{first_data}"


# ─── 5 ta hisobot ─────────────────────────────────────────────────────────────


def _attendance_fill(idx: int, value: Any) -> str | None:
    if idx != 7 or not isinstance(value, int | float):
        return None
    return GREEN_FILL if value >= ATTENDANCE_GOOD_FROM else RED_FILL


def _unassigned_fill(idx: int, value: Any) -> str | None:
    if idx == 3 and isinstance(value, int) and value > 0:
        return YELLOW_FILL
    return None


async def leaders_report(db: AsyncSession, rf: ResolvedFilters) -> Sheet:
    rows = await load_assignments(db, rf)
    return Sheet(
        title="Rahbarlar hisoboti",
        sheet_name="Rahbarlar",
        columns=[
            Column("Fakultet"),
            Column("Guruh", max_width=20),
            Column("Kursi", max_width=8),
            Column("Talaba soni", max_width=12),
            Column("Amaliyot rahbar"),
            Column("Amaliyot turi"),
        ],
        rows=leaders_rows(rows),
        filters_summary=rf.summary,
        totals={3: "SUM"},
    )


async def general_report(db: AsyncSession, rf: ResolvedFilters) -> Sheet:
    rows = await load_assignments(db, rf)
    students = len({r["student_id"] for r in rows})
    label = (
        f"Jami talabalar: {students}"
        if students == len(rows)
        else f"Jami: {len(rows)} ta yozuv, {students} ta talaba"
    )
    return Sheet(
        title="Umumiy talabalar hisoboti",
        sheet_name="Talabalar",
        columns=[
            Column("Talabaning F.I.Sh."),
            Column("Fakultet nomi"),
            Column("Yo'nalish nomi"),
            Column("Guruh", max_width=20),
            Column("Amaliyotga biriktirilgan rahbar"),
            Column("Amaliyot o'tkaziladigan muassasa nomi"),
            Column("Muassasa manzili"),
            Column("Muassasa rahbari"),
            Column("Amaliyot turi"),
        ],
        rows=general_rows(rows),
        filters_summary=rf.summary,
        totals={},
        totals_label=label,
    )


async def attendance_report(db: AsyncSession, rf: ResolvedFilters) -> Sheet:
    rows = await load_assignments(db, rf, ATTENDANCE_STATUSES)
    await attach_attendance(db, rows)
    return Sheet(
        title="Davomat hisoboti",
        sheet_name="Davomat",
        columns=[
            Column("Talaba F.I.Sh."),
            Column("Fakultet"),
            Column("Guruh", max_width=20),
            Column("Amaliyot rahbar"),
            Column("Jami kunlar", max_width=12),
            Column("Kelgan kunlar", max_width=12),
            Column("Kelmagan kunlar", max_width=12),
            Column("Davomat (%)", number_format="0.0%", max_width=12),
        ],
        rows=attendance_rows(rows),
        filters_summary=rf.summary,
        # O'rtacha — Python'da (hali boshlanmaganlar "—", ular o'rtachaga kirmaydi)
        totals={7: _mean([r["percent"] for r in rows if r["percent"] is not None])},
        totals_label="O'rtacha davomat",
        cell_fill=_attendance_fill,
    )


async def objects_report(db: AsyncSession, rf: ResolvedFilters) -> Sheet:
    rows = await load_assignments(db, rf)
    return Sheet(
        title="Obyektlar hisoboti",
        sheet_name="Obyektlar",
        columns=[
            Column("Muassasa nomi"),
            Column("Manzili"),
            Column("Muassasa rahbari"),
            Column("Biriktirilgan talabalar soni", max_width=14),
            Column("Fakultetlar"),
            Column("Amaliyot turi"),
        ],
        rows=objects_rows(rows),
        filters_summary=rf.summary,
    )


async def faculty_stats_report(db: AsyncSession, rf: ResolvedFilters) -> Sheet:
    rows = await load_assignments(db, rf)
    await attach_attendance(db, [r for r in rows if r["status"] in ATTENDANCE_STATUSES])
    stats, overall = await faculty_stats(db, rf, rows)
    data = [
        [
            s.name,
            s.total,
            s.assigned,
            s.unassigned,
            s.exempt,
            len(s.supervisors),
            len(s.objects),
            _mean(s.percents),
        ]
        for s in stats
    ]
    return Sheet(
        title="Fakultet statistikasi",
        sheet_name="Fakultetlar",
        columns=[
            Column("Fakultet nomi"),
            Column("Jami talabalar", max_width=12),
            Column("Biriktirilgan", max_width=14),
            Column("Biriktirilmagan", max_width=16),
            Column("2-OTM (saytda o'tmaydi)", max_width=14),
            Column("Rahbarlar soni", max_width=12),
            Column("Obyektlar soni", max_width=12),
            Column("O'rtacha davomat (%)", number_format="0.0%", max_width=14),
        ],
        rows=data,
        filters_summary=rf.summary,
        # Rahbar/obyekt — takrorsiz (bitta rahbar bir nechta fakultetda bo'lishi mumkin),
        # davomat — barcha talaba-amaliyotlarning oddiy o'rtachasi
        totals={
            1: "SUM",
            2: "SUM",
            3: "SUM",
            4: "SUM",
            5: len(overall.supervisors),
            6: len(overall.objects),
            7: _mean(overall.percents),
        },
        cell_fill=_unassigned_fill,
    )


@dataclass(frozen=True)
class ReportSpec:
    builder: Callable[[AsyncSession, ResolvedFilters], Any]
    filename_prefix: str


REPORTS: dict[str, ReportSpec] = {
    "leaders": ReportSpec(leaders_report, "Rahbarlar_hisoboti"),
    "general": ReportSpec(general_report, "Umumiy_hisobot"),
    "attendance": ReportSpec(attendance_report, "Davomat_hisoboti"),
    "objects": ReportSpec(objects_report, "Obyektlar_hisoboti"),
    "faculty-stats": ReportSpec(faculty_stats_report, "Fakultet_statistika"),
}


def report_filename(prefix: str, day: date | None = None) -> str:
    return f"{prefix}_{(day or today_uzb()):%Y-%m-%d}.xlsx"
