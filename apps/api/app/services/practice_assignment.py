"""PracticeAssignment service — validation, capacity check, CRUD."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import today_uzb
from app.models.academic import AcademicYear, Direction, Faculty, Group
from app.models.area import Area
from app.models.enums import AssignmentStatus, ObjectKind, Semester
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.models.practice_type import PracticeType
from app.models.student import Student
from app.models.supervisor import Supervisor, SupervisorOrganization
from app.models.user import User
from app.schemas.practice_assignment import (
    BulkAssignmentError,
    BulkAssignmentResult,
)
from app.services.attendance import _search_clause as _student_search_clause
from app.services.student_eligibility import ineligible_reason

ACTIVE_STATUSES = (AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE)


class ValidationError(ValueError):
    """Assignment validation failure — API'ga 400 bo'lib chiqariladi."""


_SEMESTER_LABEL = {Semester.FALL: "Kuzgi", Semester.SPRING: "Bahorgi"}


def _base_read_select() -> Any:
    """Flat select: assignment + joined names."""
    return (
        select(
            PracticeAssignment.id,
            PracticeAssignment.student_id,
            (User.last_name + " " + User.first_name).label("student_full_name"),
            Student.hemis_id.label("student_hemis_id"),
            Group.name.label("student_group_name"),
            PracticeAssignment.course.label("student_course"),
            PracticeAssignment.practice_type_id,
            PracticeType.code.label("practice_type_code"),
            PracticeType.name.label("practice_type_name"),
            PracticeType.requires_contract,
            PracticeAssignment.academic_year_id,
            AcademicYear.name.label("academic_year_name"),
            PracticeAssignment.organization_id,
            Organization.name.label("organization_name"),
            Organization.address_line.label("organization_address"),
            Organization.geo_lat.label("organization_geo_lat"),
            Organization.geo_lng.label("organization_geo_lng"),
            Organization.geo_radius_m.label("organization_geo_radius_m"),
            PracticeAssignment.area_id,
            Area.name.label("area_name"),
            PracticeAssignment.supervisor_id,
            PracticeAssignment.start_date,
            PracticeAssignment.end_date,
            PracticeAssignment.semester,
            PracticeAssignment.required_weekdays,
            PracticeAssignment.status,
            PracticeAssignment.final_grade,
            PracticeAssignment.credit_earned,
            PracticeAssignment.criteria_scores,
            PracticeAssignment.cancelled_reason,
            PracticeAssignment.cancelled_at,
            PracticeAssignment.notes,
            PracticeAssignment.source_assignment_id,
            PracticeAssignment.task_deadline_extension,
            PracticeAssignment.created_at,
            PracticeAssignment.updated_at,
        )
        .join(Student, Student.id == PracticeAssignment.student_id)
        .join(User, User.id == Student.user_id)
        .join(PracticeType, PracticeType.id == PracticeAssignment.practice_type_id)
        .join(AcademicYear, AcademicYear.id == PracticeAssignment.academic_year_id)
        .outerjoin(Group, Group.id == PracticeAssignment.group_id)
        .outerjoin(Direction, Direction.id == Group.direction_id)
        .outerjoin(Faculty, Faculty.id == Direction.faculty_id)
        .outerjoin(Organization, Organization.id == PracticeAssignment.organization_id)
        .outerjoin(Area, Area.id == PracticeAssignment.area_id)
    )


def _row_with_supervisor_name(r: dict[str, Any], supervisor_map: dict[UUID, str]) -> dict[str, Any]:
    out = dict(r)
    sid = out.get("supervisor_id")
    out["supervisor_full_name"] = supervisor_map.get(sid) if sid else None
    return out


async def _load_supervisor_names(db: AsyncSession, supervisor_ids: set[UUID]) -> dict[UUID, str]:
    if not supervisor_ids:
        return {}
    rows = (
        await db.execute(
            select(
                Supervisor.id,
                (User.last_name + " " + User.first_name).label("full_name"),
            )
            .join(User, User.id == Supervisor.user_id)
            .where(Supervisor.id.in_(supervisor_ids))
        )
    ).all()
    return {row[0]: row[1] for row in rows}


# ─── Validation ───────────────────────────────────────────


async def _validate_and_resolve(
    db: AsyncSession,
    *,
    student_id: UUID,
    practice_type_id: UUID,
    academic_year_id: UUID,
    organization_id: UUID | None,
    area_id: UUID | None,
    supervisor_id: UUID | None,
    start_date: Any,
    end_date: Any,
    semester: Semester | None = None,
    exclude_assignment_id: UUID | None = None,
    exclude_capacity_ids: set[UUID] | None = None,
) -> dict[str, Any]:
    """Barcha validatsiyani bajaradi. Xato bo'lsa ValidationError raise qiladi.

    `exclude_assignment_id` — tahrirlanayotgan biriktirishning o'zi (takror va sig'im
    hisobidan chiqariladi). `exclude_capacity_ids` — qayta biriktirishda manba (eski semestr)
    biriktirishlari: talaba o'rni yangi davrga ko'chadi, shuning uchun ular sig'imni band
    qilmaydi (aks holda guruhni shu tashkilotga 2-semestrga ko'chirib bo'lmasdi).

    Qaytaradi: {student, practice_type, academic_year, organization, area, supervisor}
    """
    student = await db.get(Student, student_id)
    if not student:
        raise ValidationError(f"Talaba topilmadi: {student_id}")
    # Faqat YANGI biriktirish (yakka, ommaviy, qayta biriktirish): o'qimayotgan yoki 2-OTM talaba
    # qo'shilmaydi. Mavjud biriktirishni tahrirlash/bekor qilish (exclude_assignment_id) ochiq.
    if exclude_assignment_id is None and (reason := ineligible_reason(student)):
        raise ValidationError(reason)

    pt = await db.get(PracticeType, practice_type_id)
    if not pt:
        raise ValidationError(f"Amaliyot turi topilmadi: {practice_type_id}")
    if not pt.is_active:
        raise ValidationError(f"Amaliyot turi aktiv emas: {pt.code}")

    ay = await db.get(AcademicYear, academic_year_id)
    if not ay:
        raise ValidationError(f"Akademik yil topilmadi: {academic_year_id}")

    # XOR
    if bool(organization_id) == bool(area_id):
        raise ValidationError("organization_id yoki area_id — faqat bittasi ko'rsatilishi kerak")

    # Object kind compatibility
    if pt.object_kind == ObjectKind.ORGANIZATION and not organization_id:
        raise ValidationError(f"'{pt.name}' amaliyot turi tashkilot talab qiladi, hudud emas")
    if pt.object_kind == ObjectKind.AREA and not area_id:
        raise ValidationError(f"'{pt.name}' amaliyot turi hudud talab qiladi, tashkilot emas")

    organization = None
    if organization_id:
        organization = await db.get(Organization, organization_id)
        if not organization:
            raise ValidationError(f"Tashkilot topilmadi: {organization_id}")
        if not organization.is_active:
            raise ValidationError(f"Tashkilot aktiv emas: {organization.name}")

    area = None
    if area_id:
        area = await db.get(Area, area_id)
        if not area:
            raise ValidationError(f"Hudud topilmadi: {area_id}")
        if not area.is_active:
            raise ValidationError(f"Hudud aktiv emas: {area.name}")

    supervisor = None
    if supervisor_id:
        supervisor = await db.get(Supervisor, supervisor_id)
        if not supervisor:
            raise ValidationError(f"Supervizor topilmadi: {supervisor_id}")
        if not supervisor.is_active:
            raise ValidationError(f"Supervizor aktiv emas: {supervisor_id}")
        # Supervizor tashkilotlari (M2M) — assignment tashkiloti ulardan biri bo'lsin.
        # Agar supervizorga hech qanday tashkilot biriktirilmagan bo'lsa — tekshirilmaydi.
        if organization_id:
            sup_org_ids = (
                (
                    await db.execute(
                        select(SupervisorOrganization.organization_id).where(
                            SupervisorOrganization.supervisor_id == supervisor.id
                        )
                    )
                )
                .scalars()
                .all()
            )
            if sup_org_ids and organization_id not in sup_org_ids:
                raise ValidationError("Supervizor bu tashkilotga biriktirilmagan")

    # Sana + davomiylik (calendar span — ta'tillarni ham o'z ichiga olishi mumkin)
    if end_date < start_date:
        raise ValidationError("end_date start_date'dan oldin bo'lolmaydi")
    duration_days = (end_date - start_date).days
    weeks = duration_days / 7
    if weeks + 0.01 < pt.min_weeks:
        raise ValidationError(f"Davomiylik juda qisqa: {weeks:.1f} hafta (min: {pt.min_weeks})")
    # max check — 4+2 kabi uzoq amaliyotlar qish ta'tili orqali o'tadi, shuning uchun slack
    max_allowed = pt.max_weeks * 1.5 + 2
    if weeks > max_allowed:
        raise ValidationError(
            f"Davomiylik juda uzun: {weeks:.1f} hafta "
            f"(max: {pt.max_weeks}, ta'til bilan: {max_allowed:.0f})"
        )

    # Guruh doim yuklanadi — biriktirishga snapshot (group_id/course) yozish uchun
    group = await db.get(Group, student.group_id) if student.group_id else None

    # Course check (agar talaba guruhga biriktirilgan bo'lsa)
    if pt.allowed_courses and group and group.course not in pt.allowed_courses:
        raise ValidationError(
            f"{group.course}-kurs '{pt.name}' uchun ruxsat etilmagan (ruxsat: {pt.allowed_courses})"
        )

    # Takroriy biriktirish yo'qligi. Semestr ham kalitning bir qismi: 4+2 da bir o'quv
    # yilida kuzgi va bahorgi ALOHIDA biriktiriladi (har biri o'z 100 balli bahosi bilan).
    # NULL semestr uchun IS NOT DISTINCT FROM kerak — oddiy `=` NULL'da hech qachon rost bo'lmaydi.
    dup_stmt = select(PracticeAssignment.id).where(
        PracticeAssignment.student_id == student_id,
        PracticeAssignment.practice_type_id == practice_type_id,
        PracticeAssignment.academic_year_id == academic_year_id,
        PracticeAssignment.semester.is_not_distinct_from(semester),
        PracticeAssignment.status.in_(ACTIVE_STATUSES),
    )
    if exclude_assignment_id:
        dup_stmt = dup_stmt.where(PracticeAssignment.id != exclude_assignment_id)
    if (await db.execute(dup_stmt)).scalar_one_or_none():
        sem_part = f" ({_SEMESTER_LABEL[semester]} semestr)" if semester else ""
        raise ValidationError(
            f"Ushbu talaba ushbu o'quv yilida shu amaliyot turiga{sem_part} "
            "allaqachon biriktirilgan"
        )

    # Capacity tekshirish
    async def count_active(filter_clause: Any) -> int:
        stmt = select(func.count(PracticeAssignment.id)).where(
            filter_clause, PracticeAssignment.status.in_(ACTIVE_STATUSES)
        )
        if exclude_assignment_id:
            stmt = stmt.where(PracticeAssignment.id != exclude_assignment_id)
        if exclude_capacity_ids:
            stmt = stmt.where(PracticeAssignment.id.not_in(list(exclude_capacity_ids)))
        return (await db.execute(stmt)).scalar_one()

    if organization and organization.capacity:
        current = await count_active(PracticeAssignment.organization_id == organization.id)
        if current >= organization.capacity:
            raise ValidationError(f"Tashkilot sig'imi to'la ({current}/{organization.capacity})")

    if area and area.capacity:
        current = await count_active(PracticeAssignment.area_id == area.id)
        if current >= area.capacity:
            raise ValidationError(f"'{area.name}' hududi sig'imi to'la ({current}/{area.capacity})")

    if supervisor and supervisor.capacity:
        current = await count_active(PracticeAssignment.supervisor_id == supervisor.id)
        if current >= supervisor.capacity:
            raise ValidationError(f"Supervizor sig'imi to'la ({current}/{supervisor.capacity})")

    return {
        "student": student,
        "group": group,
        "practice_type": pt,
        "academic_year": ay,
        "organization": organization,
        "area": area,
        "supervisor": supervisor,
    }


# ─── CRUD ─────────────────────────────────────────────────


async def _hydrate_reads(db: AsyncSession, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sup_ids = {r["supervisor_id"] for r in items if r.get("supervisor_id")}
    sup_map = await _load_supervisor_names(db, sup_ids)
    return [_row_with_supervisor_name(r, sup_map) for r in items]


def _filter_joins(stmt: Any) -> Any:
    """Filtrlar uchun zarur join'lar (talaba, foydalanuvchi, guruh snapshot, yo'nalish)."""
    return (
        stmt.join(Student, Student.id == PracticeAssignment.student_id)
        .join(User, User.id == Student.user_id)
        .outerjoin(Group, Group.id == PracticeAssignment.group_id)
        .outerjoin(Direction, Direction.id == Group.direction_id)
    )


def _search_clause(search: str) -> Any:
    """Talaba qidiruvi — CSV eksport (exports.export_assignments) va davomat bilan YAGONA qoida:
    F.I.Sh. ikkala tartibda (otasining ismi bilan), HEMIS ID, login. Apostrof va katta-kichik
    harf farqsiz: "O'g'li" = "Oʻgʻli" = "og'li"."""
    return _student_search_clause(search)


def apply_list_filters(
    stmt: Any,
    *,
    exclude: frozenset[str] = frozenset(),
    student_id: UUID | None = None,
    practice_type_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    organization_id: UUID | None = None,
    area_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = None,
    group_id: UUID | None = None,
    status_filter: AssignmentStatus | None = None,
    search: str | None = None,
    faculty_id: UUID | None = None,
) -> Any:
    """Biriktirishlar ro'yxati va filtr variantlari (facets) uchun YAGONA filtr qoidasi.

    `stmt` da `_filter_joins` dagi jadvallar bo'lishi shart. `exclude` — qo'llanmaydigan
    filtr nomlari: facet o'z filtrini hisobga olmaydi, aks holda tanlangan qiymatni boshqasiga
    almashtirib bo'lmasdi. `faculty_id` (fakultet admini cheklovi) hech qachon chiqarilmaydi.
    """

    def on(name: str, value: Any) -> bool:
        return value is not None and value != "" and name not in exclude

    if faculty_id:
        stmt = stmt.where(Direction.faculty_id == faculty_id)
    if on("student_id", student_id):
        stmt = stmt.where(PracticeAssignment.student_id == student_id)
    if on("practice_type_id", practice_type_id):
        stmt = stmt.where(PracticeAssignment.practice_type_id == practice_type_id)
    if on("academic_year_id", academic_year_id):
        stmt = stmt.where(PracticeAssignment.academic_year_id == academic_year_id)
    if on("semester", semester):
        stmt = stmt.where(PracticeAssignment.semester == semester)
    if on("organization_id", organization_id):
        stmt = stmt.where(PracticeAssignment.organization_id == organization_id)
    if on("area_id", area_id):
        stmt = stmt.where(PracticeAssignment.area_id == area_id)
    if on("supervisor_id", supervisor_id):
        stmt = stmt.where(PracticeAssignment.supervisor_id == supervisor_id)
    if on("group_id", group_id):
        stmt = stmt.where(PracticeAssignment.group_id == group_id)
    if on("direction_id", direction_id):
        stmt = stmt.where(Group.direction_id == direction_id)
    if on("course", course):
        stmt = stmt.where(PracticeAssignment.course == course)
    if on("status_filter", status_filter):
        stmt = stmt.where(PracticeAssignment.status == status_filter)
    if search and search.strip() and "search" not in exclude:
        stmt = stmt.where(_search_clause(search))
    return stmt


#: Har bir facet ro'yxatida ko'pi bilan shuncha variant (eng ko'p biriktirishlisi birinchi)
FACET_LIMIT = 1000


async def list_facets(db: AsyncSession, **filters: Any) -> dict[str, Any]:
    """Joriy filtrlar bo'yicha HAQIQIY biriktirishlarda uchraydigan variantlar va ularning soni.

    Masalan supervizor tanlansa — faqat uning talabalari borgan tashkilotlar, guruhlar,
    yo'nalishlar... Supervizorning "Rahbarlar" bo'limidagi tashkilot bog'lanishi
    (supervisor_organizations) ishlatilmaydi — faqat biriktirishlarning o'zi.
    Har bir facet o'z filtrisiz hisoblanadi.
    """
    sup_user = aliased(User)
    count_col = func.count(PracticeAssignment.id).label("count")

    def facet_stmt(
        columns: list[Any], exclude: str, joins: tuple[tuple[Any, Any], ...] = ()
    ) -> Any:
        """Ichki join'lar bo'sh (NULL) qiymatlarni chiqarib tashlaydi (masalan supervizorsiz)."""
        stmt = _filter_joins(select(*columns, count_col).select_from(PracticeAssignment))
        for target, onclause in joins:
            stmt = stmt.join(target, onclause)
        stmt = apply_list_filters(stmt, exclude=frozenset({exclude}), **filters)
        return (
            stmt.where(columns[0].isnot(None))
            .group_by(*columns)
            .order_by(count_col.desc(), *columns[1:2])
            .limit(FACET_LIMIT)
        )

    async def run(stmt: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in (await db.execute(stmt)).mappings().all()]

    sup_name = func.trim(
        func.concat(
            func.coalesce(sup_user.last_name, ""), " ", func.coalesce(sup_user.first_name, "")
        )
    )
    statements = facet_statements(sup_user, sup_name, facet_stmt)
    out: dict[str, Any] = {key: await run(stmt) for key, stmt in statements.items()}
    out["courses"] = [{"value": r["id"], "count": r["count"]} for r in out["courses"]]
    return out


def facet_statements(sup_user: Any, sup_name: Any, facet_stmt: Any) -> dict[str, Any]:
    """Facet so'rovlari (alohida — testda SQL'ni DB'siz tekshirish uchun)."""
    return {
        "organizations": facet_stmt(
            [Organization.id.label("id"), Organization.name.label("name")],
            "organization_id",
            ((Organization, Organization.id == PracticeAssignment.organization_id),),
        ),
        "supervisors": facet_stmt(
            [Supervisor.id.label("id"), sup_name.label("name")],
            "supervisor_id",
            (
                (Supervisor, Supervisor.id == PracticeAssignment.supervisor_id),
                (sup_user, sup_user.id == Supervisor.user_id),
            ),
        ),
        "groups": facet_stmt(
            [Group.id.label("id"), Group.name.label("name"), Group.course.label("course")],
            "group_id",
        ),
        "directions": facet_stmt(
            [Direction.id.label("id"), Direction.name.label("name"), Direction.code.label("code")],
            "direction_id",
        ),
        "practice_types": facet_stmt(
            [PracticeType.id.label("id"), PracticeType.name.label("name")],
            "practice_type_id",
            ((PracticeType, PracticeType.id == PracticeAssignment.practice_type_id),),
        ),
        "courses": facet_stmt([PracticeAssignment.course.label("id")], "course"),
    }


async def list_assignments(
    db: AsyncSession,
    offset: int,
    limit: int,
    *,
    student_id: UUID | None = None,
    practice_type_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    organization_id: UUID | None = None,
    area_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = None,
    group_id: UUID | None = None,
    status_filter: AssignmentStatus | None = None,
    search: str | None = None,
    faculty_id: UUID | None = None,
) -> tuple[list[dict[str, Any]], int]:
    base = _base_read_select()
    count_stmt = select(func.count(PracticeAssignment.id)).select_from(PracticeAssignment)
    count_stmt = _filter_joins(count_stmt)
    filters: dict[str, Any] = {
        "student_id": student_id,
        "practice_type_id": practice_type_id,
        "academic_year_id": academic_year_id,
        "semester": semester,
        "organization_id": organization_id,
        "area_id": area_id,
        "supervisor_id": supervisor_id,
        "direction_id": direction_id,
        "course": course,
        "group_id": group_id,
        "status_filter": status_filter,
        "search": search,
        "faculty_id": faculty_id,
    }
    base = apply_list_filters(base, **filters)
    count_stmt = apply_list_filters(count_stmt, **filters)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        (
            await db.execute(
                base.order_by(PracticeAssignment.created_at.desc()).offset(offset).limit(limit)
            )
        )
        .mappings()
        .all()
    )

    items = [dict(r) for r in rows]
    items = await _hydrate_reads(db, items)
    return items, total


async def set_grading_deadline_override(
    db: AsyncSession, id_: UUID, deadline: date | None
) -> tuple[date | None, date | None]:
    """Super Admin: rahbar baholash muddatini shu biriktirish uchun belgilaydi (None — sozlamadagi
    muddatga qaytadi). Qaytaradi: (oldingi, yangi). Commit — chaqiruvchida."""
    assignment = await db.get(PracticeAssignment, id_)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    if assignment.status == AssignmentStatus.CANCELLED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Bekor qilingan amaliyotga muddat belgilab bo'lmaydi"
        )
    before = assignment.grading_deadline_override
    assignment.grading_deadline_override = deadline
    await db.flush()
    return before, deadline


async def set_task_deadline_extension(
    db: AsyncSession, id_: UUID, until: date | None
) -> tuple[date | None, date | None]:
    """Super Admin: muddati o'tgan topshiriqlarni talaba `until` gacha (shu kun ham) yuklay
    oladi; None — uzaytirish bekor. Qaytaradi: (oldingi, yangi). Commit — chaqiruvchida."""
    assignment = await db.get(PracticeAssignment, id_)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    if assignment.status == AssignmentStatus.CANCELLED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Bekor qilingan amaliyotga muddat belgilab bo'lmaydi"
        )
    if until is not None and until < today_uzb():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Uzaytirish sanasi bugundan oldin bo'lishi mumkin emas"
        )
    before = assignment.task_deadline_extension
    assignment.task_deadline_extension = until
    await db.flush()
    return before, until


async def get_assignment(db: AsyncSession, id_: UUID) -> dict[str, Any]:
    row = (
        (await db.execute(_base_read_select().where(PracticeAssignment.id == id_)))
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    hydrated = await _hydrate_reads(db, [dict(row)])
    return hydrated[0]


def _extract_validation_kwargs(
    payload: dict[str, Any], student_id_override: UUID | None = None
) -> dict[str, Any]:
    """Payload'dan _validate_and_resolve uchun kwargs ajratadi (notes va b. siz)."""
    return {
        "student_id": student_id_override or payload["student_id"],
        "practice_type_id": payload["practice_type_id"],
        "academic_year_id": payload["academic_year_id"],
        "organization_id": payload.get("organization_id"),
        "area_id": payload.get("area_id"),
        "supervisor_id": payload.get("supervisor_id"),
        "start_date": payload["start_date"],
        "end_date": payload["end_date"],
        "semester": payload.get("semester"),
    }


async def sync_assignments_to_contracts(db: AsyncSession, assignment_ids: list[UUID]) -> None:
    """Biriktirishlar (rahbar yoki muddat) o'zgarganda shartnomalar va ularning ilovalarini
    avtomatik yangilash."""
    if not assignment_ids:
        return

    from app.models.contract import Contract
    from app.models.enums import ApplicationStatus, ContractStatus
    from app.models.practice_application import PracticeApplication
    from app.services import practice_application as pa_svc
    from app.services.contract import refresh_contract_students

    str_ids = {str(aid) for aid in assignment_ids}

    # 1. Rasmiy shartnomalar (Contract) ni yangilash — faqat IMZOLANMAGAN (DRAFT/GENERATED):
    # imzolangan (ACTIVE) hujjat keyin o'zgarmasligi kerak. Faqat shu biriktirishni o'z ichiga
    # olgan shartnomalar JSONB bo'yicha olinadi (ilgari HAMMA shartnoma yuklanardi).
    from sqlalchemy import or_

    try:
        contracts = (
            (
                await db.execute(
                    select(Contract).where(
                        Contract.status.in_([ContractStatus.DRAFT, ContractStatus.GENERATED]),
                        or_(*[Contract.students.contains([{"assignment_id": i}]) for i in str_ids]),
                    )
                )
            )
            .scalars()
            .all()
        )

        for contract in contracts:
            c_students = contract.students or []
            has_match = any(
                isinstance(st, dict) and str(st.get("assignment_id")) in str_ids
                for st in c_students
            )
            if has_match:
                try:
                    contract.students = await refresh_contract_students(db, contract)
                    if contract.pdf_path or contract.status == ContractStatus.GENERATED:
                        await pa_svc.generate_official_contract_pdf(db, contract.id)
                except Exception as e:
                    logger.warning(f"Shartnoma {contract.id} snapshotini yangilashda xatolik: {e}")
    except Exception as e:
        logger.warning(f"Official contracts sync xatoligi: {e}")

    # 2. Talaba arizalari (PracticeApplication) shartnomalarini yangilash
    try:
        assignments = (
            (
                await db.execute(
                    select(PracticeAssignment).where(PracticeAssignment.id.in_(assignment_ids))
                )
            )
            .scalars()
            .all()
        )
        student_ids = {a.student_id for a in assignments if a.student_id}

        if student_ids:
            apps = (
                (
                    await db.execute(
                        select(PracticeApplication).where(
                            PracticeApplication.student_id.in_(student_ids),
                            # ACTIVE = skan tasdiqlangan (imzolangan) — qayta yaratilmaydi
                            PracticeApplication.status == ApplicationStatus.APPROVED,
                        )
                    )
                )
                .scalars()
                .all()
            )

            for app_obj in apps:
                if app_obj.contract_template_id and (
                    app_obj.contract_file or app_obj.contract_number
                ):
                    try:
                        await pa_svc._generate_contract(db, app_obj)
                    except Exception as e:
                        logger.warning(f"Ariza {app_obj.id} shartnomasini yangilashda xatolik: {e}")
    except Exception as e:
        logger.warning(f"Applications contract sync xatoligi: {e}")

    await db.commit()


async def create_assignment(db: AsyncSession, data: BaseModel) -> dict[str, Any]:
    payload = data.model_dump()
    try:
        resolved = await _validate_and_resolve(db, **_extract_validation_kwargs(payload))
    except ValidationError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

    # Biriktirish paytidagi guruh/kurs snapshot'i — tarixiy hisobotlar uchun muzlatiladi
    group = resolved["group"]
    payload["group_id"] = group.id if group else None
    payload["course"] = group.course if group else None

    assignment = PracticeAssignment(**payload)
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    # Yangi biriktirish hali hech qaysi shartnomada yo'q — shartnoma sinxronizatsiyasi shart emas
    return await get_assignment(db, assignment.id)


async def bulk_create_assignments(db: AsyncSession, data: BaseModel) -> BulkAssignmentResult:
    payload = data.model_dump()
    student_ids: list[UUID] = payload.pop("student_ids")

    errors: list[BulkAssignmentError] = []
    created_ids: list[UUID] = []

    for student_id in student_ids:
        try:
            resolved = await _validate_and_resolve(
                db,
                **_extract_validation_kwargs(payload, student_id_override=student_id),
            )
        except ValidationError as e:
            errors.append(BulkAssignmentError(student_id=student_id, error=str(e)))
            continue

        group = resolved["group"]
        assignment = PracticeAssignment(
            **{
                **payload,
                "student_id": student_id,
                "group_id": group.id if group else None,
                "course": group.course if group else None,
            }
        )
        try:
            # Har talaba alohida savepoint'da — bittasining xatosi oldingilarni bekor qilmasin
            async with db.begin_nested():
                db.add(assignment)
                await db.flush()
            created_ids.append(assignment.id)
        except Exception as e:  # noqa: BLE001
            errors.append(BulkAssignmentError(student_id=student_id, error=str(e)))
            continue

    if created_ids:
        await db.commit()
    logger.info(
        f"Bulk assignment: requested={len(student_ids)} created={len(created_ids)} "
        f"failed={len(errors)}"
    )
    return BulkAssignmentResult(
        requested=len(student_ids),
        created=len(created_ids),
        failed=errors,
        assignment_ids=created_ids,
    )


# Ruxsat etilgan holat o'tishlari. COMPLETED odatda baholash (grading finalize) orqali
# qo'yiladi — PATCH bilan faqat yakuniy ball mavjud bo'lsa.
_STATUS_TRANSITIONS: dict[AssignmentStatus, set[AssignmentStatus]] = {
    AssignmentStatus.DRAFT: {AssignmentStatus.ACTIVE, AssignmentStatus.CANCELLED},
    AssignmentStatus.ACTIVE: {
        AssignmentStatus.DRAFT,
        AssignmentStatus.COMPLETED,
        AssignmentStatus.CANCELLED,
    },
    # Yakunlangan → faol FAQAT super admin "Faolga qaytarish" (reopen_assignment) orqali:
    # u baho, kredit va qo'lda qo'yilgan mezon ballarini tozalaydi. Ilgari PATCH bilan ham
    # mumkin edi, lekin baho o'chmay qolardi (2026-11-27).
    AssignmentStatus.COMPLETED: set(),
    AssignmentStatus.CANCELLED: {AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE},
}


def _check_status_transition(assignment: PracticeAssignment, payload: dict[str, Any]) -> None:
    new_status = payload.get("status")
    if new_status is None or new_status == assignment.status:
        return
    if assignment.status == AssignmentStatus.COMPLETED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Yakunlangan amaliyotni faqat super admin \"Faolga qaytarish\" orqali qayta ochadi",
        )
    if new_status not in _STATUS_TRANSITIONS.get(assignment.status, set()):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Biriktirish holatini bunday o'zgartirib bo'lmaydi"
        )
    if (
        new_status == AssignmentStatus.COMPLETED
        and payload.get("final_grade", assignment.final_grade) is None
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Amaliyotni yakunlash uchun avval baholang (Baholash → Yakunlash)",
        )


async def reopen_assignment(db: AsyncSession, id_: UUID) -> tuple[dict[str, Any], dict[str, Any]]:
    """Adashib yakunlangan amaliyotni faolga qaytaradi (super admin, 2026-11-27).

    Tozalanadi: yakuniy baho, kredit belgisi, rahbar qo'lda qo'ygan mezon ballari — rahbar
    qaytadan baholab "Yakunlash"ni bosadi. TEGILMAYDI: davomat (yakunlangan paytda o'tib ketgan
    kunlar odatdagidek avtomatik qizil bo'ladi), topshiriqlar va ularning ballari, kundalik,
    tahlillar, fayllar, yakuniy hisobot. Qaytaradi: (oldingi holat — audit uchun, yangi o'qish).
    """
    assignment = await db.get(PracticeAssignment, id_)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    if assignment.status != AssignmentStatus.COMPLETED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Faqat yakunlangan amaliyotni faolga qaytarish mumkin"
        )
    if assignment.is_archived:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Amaliyot arxivlangan — avval Qaydnomalar bo'limida arxivdan chiqaring",
        )
    before = {
        "status": assignment.status.value,
        "final_grade": assignment.final_grade,
        "credit_earned": assignment.credit_earned,
        "criteria_scores": dict(assignment.criteria_scores or {}),
    }
    assignment.status = AssignmentStatus.ACTIVE
    assignment.final_grade = None
    assignment.credit_earned = False
    assignment.criteria_scores = {}
    await db.commit()
    return before, await get_assignment(db, id_)


#: Audit uchun kuzatiladigan maydonlar (eski → yangi)
AUDIT_FIELDS = (
    "organization_id",
    "area_id",
    "supervisor_id",
    "start_date",
    "end_date",
    "semester",
    "required_weekdays",
    "status",
    "cancelled_reason",
    "notes",
)


def snapshot(assignment: PracticeAssignment) -> dict[str, Any]:
    """Audit jurnali uchun biriktirishning kuzatiladigan maydonlari."""
    return {k: getattr(assignment, k) for k in AUDIT_FIELDS}


async def update_assignment(
    db: AsyncSession, id_: UUID, data: BaseModel, *, before: dict[str, Any] | None = None
) -> dict[str, Any]:
    """`before` — berilsa, tahrirdan oldingi snapshot shu dict'ga yoziladi (audit uchun)."""
    assignment = await db.get(PracticeAssignment, id_)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    if before is not None:
        before.update(snapshot(assignment))

    payload = data.model_dump(exclude_unset=True)
    _check_status_transition(assignment, payload)

    # Agar obyekt yoki sana o'zgarsa — revalidate
    revalidate_fields = {
        "organization_id",
        "area_id",
        "supervisor_id",
        "start_date",
        "end_date",
        "semester",
    }
    if any(k in payload for k in revalidate_fields):
        # Merge current + new for validation
        merged = {
            "student_id": assignment.student_id,
            "practice_type_id": assignment.practice_type_id,
            "academic_year_id": assignment.academic_year_id,
            "organization_id": payload.get("organization_id", assignment.organization_id),
            "area_id": payload.get("area_id", assignment.area_id),
            "supervisor_id": payload.get("supervisor_id", assignment.supervisor_id),
            "start_date": payload.get("start_date", assignment.start_date),
            "end_date": payload.get("end_date", assignment.end_date),
            "semester": payload.get("semester", assignment.semester),
            "exclude_assignment_id": assignment.id,
        }
        try:
            await _validate_and_resolve(db, **merged)
        except ValidationError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

    # Cancel timestamp avtomatik
    if (
        payload.get("status") == AssignmentStatus.CANCELLED
        and assignment.status != AssignmentStatus.CANCELLED
    ):
        assignment.cancelled_at = datetime.now(UTC)
    # Bekor qilingan biriktirish tiklanganda eski bekor qilish izlari tozalanadi
    if assignment.status == AssignmentStatus.CANCELLED and payload.get("status") not in (
        None,
        AssignmentStatus.CANCELLED,
    ):
        assignment.cancelled_at = None
        payload.setdefault("cancelled_reason", None)

    contract_fields = {"organization_id", "area_id", "supervisor_id", "start_date", "end_date"}
    contract_relevant = any(
        k in payload and getattr(assignment, k) != payload[k] for k in contract_fields
    )
    for key, value in payload.items():
        setattr(assignment, key, value)

    await db.commit()
    if contract_relevant:
        await sync_assignments_to_contracts(db, [assignment.id])
    return await get_assignment(db, assignment.id)


async def list_my_assignments(
    db: AsyncSession,
    user: User,
    academic_year_id: str | None = None,
    semester: Semester | None = None,
) -> list[dict[str, Any]]:
    """Joriy foydalanuvchiga tegishli amaliyot biriktirishlari.

    - student → o'z assignmentlari
    - supervisor → rahbarlik qilayotgan assignmentlar
    - admin / super_admin → bo'sh ro'yxat (ular umumiy list'dan foydalanadi)

    Akademik yil va semestr filtrlash:
    - academic_year_id="all": o'quv yili filtri olib tashlanadi (barcha yillar).
    - academic_year_id (UUID): berilgan o'quv yili bo'yicha filter.
    - academic_year_id=None (default): supervizor uchun faol (is_active=True) o'quv yili
      ishlatiladi.
    """
    from app.models.enums import UserRole

    stmt = _base_read_select()
    if user.role == UserRole.STUDENT:
        stmt = stmt.where(Student.user_id == user.id)
    elif user.role == UserRole.SUPERVISOR:
        stmt = stmt.join(Supervisor, Supervisor.id == PracticeAssignment.supervisor_id).where(
            Supervisor.user_id == user.id
        )
    else:
        return []

    # Item 1/2: bekor qilingan va arxivlangan amaliyotlar talaba/supervizor
    # profilida ko'rinmaydi (ma'lumot DBda saqlanadi, faqat adminlar ko'radi).
    stmt = stmt.where(
        PracticeAssignment.status != AssignmentStatus.CANCELLED,
        PracticeAssignment.is_archived.is_(False),
    )

    # O'quv yili filtrasiyasi
    if academic_year_id and academic_year_id.lower() != "all":
        try:
            ay_uuid = UUID(academic_year_id)
        except ValueError as e:
            # Ilgari jim o'tkazib yuborilib, barcha yillar ko'rsatilardi
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "academic_year_id noto'g'ri"
            ) from e
        stmt = stmt.where(PracticeAssignment.academic_year_id == ay_uuid)
    elif not academic_year_id and user.role == UserRole.SUPERVISOR:
        # Default active academic year
        active_ay_id = (
            await db.execute(
                select(AcademicYear.id).where(AcademicYear.is_active == True)  # noqa: E712
            )
        ).scalar_one_or_none()
        if active_ay_id:
            stmt = stmt.where(PracticeAssignment.academic_year_id == active_ay_id)

    # Semestr filtrasiyasi
    if semester:
        stmt = stmt.where(PracticeAssignment.semester == semester)

    rows = (await db.execute(stmt.order_by(PracticeAssignment.start_date.desc()))).mappings().all()
    items = [dict(r) for r in rows]
    return await _hydrate_reads(db, items)


async def delete_assignment(db: AsyncSession, id_: UUID) -> dict[str, Any]:
    assignment = await db.get(PracticeAssignment, id_)
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Biriktirish topilmadi: {id_}")
    # Faqat DRAFT yoki CANCELLED bo'lgan assignment'larni o'chirish mumkin
    if assignment.status not in (AssignmentStatus.DRAFT, AssignmentStatus.CANCELLED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Aktiv yoki tugagan biriktirishni o'chirib bo'lmaydi — avval bekor qiling",
        )
    snap = {
        **snapshot(assignment),
        "student_id": assignment.student_id,
        "practice_type_id": assignment.practice_type_id,
        "academic_year_id": assignment.academic_year_id,
    }
    await db.delete(assignment)
    await db.commit()
    return snap
