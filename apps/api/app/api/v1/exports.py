"""Export endpoints — CSV qaytaradi.

Hammasi admin / super_admin uchun. Filtr parametrlari list endpoint'lari bilan bir xil.
"""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from app.api.deps import RequirePartners, RequirePractice, RequireStructure
from app.db.session import SessionDep
from app.models.enums import (
    AssignmentStatus,
    AttendanceDayStatus,
    FinalReportStatus,
    OrganizationKind,
    Semester,
    StudentStatus,
    UserRole,
)
from app.models.user import User
from app.services import area as area_svc
from app.services import audit_log as audit_svc
from app.services import exports as svc
from app.services import organization as org_svc
from app.services.import_templates import (
    build_areas_xlsx,
    build_organizations_xlsx,
    build_student_credentials_xlsx,
)
from app.services.organization_quality import OrganizationIssue

router = APIRouter(prefix="/exports", tags=["exports"])


def _scoped_faculty(user: User, faculty_id: UUID | None) -> UUID | None:
    """Fakultetga biriktirilgan admin faqat o'z fakultetini eksport qila oladi."""
    if user.role == UserRole.ADMIN and user.faculty_id:
        return user.faculty_id
    return faculty_id


_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _csv_response(content: bytes, prefix: str) -> Response:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{prefix}_{ts}.csv"
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/credentials.xlsx",
    summary="Talabalar login/parol jadvali (Excel) — filtrlar bilan",
)
async def export_credentials(
    request: Request,
    db: SessionDep,
    user: RequireStructure,
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    academic_year_id: UUID | None = None,
    status: StudentStatus | None = None,
    search: str | None = None,
    has_contract: bool | None = Query(None),
    practice_exempt: bool | None = Query(None, description="2-OTM talabalar"),
) -> Response:
    from app.services import audit_log as audit

    faculty_id = _scoped_faculty(user, faculty_id)
    rows = await svc.export_student_credentials(
        db,
        faculty_id=faculty_id,
        direction_id=direction_id,
        group_id=group_id,
        course=course,
        academic_year_id=academic_year_id,
        status=status,
        search=search,
        has_contract=has_contract,
        practice_exempt=practice_exempt,
    )
    # Ommaviy login/parol eksporti — maxfiy amal, albatta loglanadi
    await audit.log(
        db,
        actor=user,
        action="export",
        entity_type="student_credentials",
        entity_id=None,
        summary=f"Login/parol eksporti ({len(rows)} ta talaba)",
        metadata={
            "count": len(rows),
            "faculty_id": str(faculty_id) if faculty_id else None,
            "group_id": str(group_id) if group_id else None,
            "course": course,
        },
        request=request,
    )
    await db.commit()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=build_student_credentials_xlsx(rows),
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="login_parol_{ts}.xlsx"'},
    )


@router.get("/students.csv", summary="Talabalar CSV (filtrlar bilan)")
async def export_students(
    request: Request,
    db: SessionDep,
    user: RequireStructure,
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    academic_year_id: UUID | None = None,
    status: StudentStatus | None = None,
    search: str | None = None,
    has_contract: bool | None = Query(None),
    practice_exempt: bool | None = Query(None, description="2-OTM talabalar"),
) -> Response:
    content = await svc.export_students(
        db,
        faculty_id=_scoped_faculty(user, faculty_id),
        direction_id=direction_id,
        group_id=group_id,
        course=course,
        academic_year_id=academic_year_id,
        status=status,
        search=search,
        has_contract=has_contract,
        practice_exempt=practice_exempt,
    )
    await audit_svc.log_export(
        db, actor=user, request=request, entity_type="student",
        summary="Talabalar ro'yxati yuklab olindi (CSV)",
        filters={
            "faculty_id": faculty_id, "direction_id": direction_id, "group_id": group_id,
            "course": course, "academic_year_id": academic_year_id, "status": status,
            "search": search, "has_contract": has_contract,
            "practice_exempt": practice_exempt,
        },
    )
    return _csv_response(content, "talabalar")


@router.get("/attendance.csv", summary="Davomat CSV")
async def export_attendance(
    request: Request,
    db: SessionDep,
    user: RequirePractice,
    academic_year_id: UUID | None = None,
    assignment_id: UUID | None = None,
    student_id: UUID | None = None,
    status: AttendanceDayStatus | None = None,
    group_id: UUID | None = None,
    direction_id: UUID | None = None,
    faculty_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Response:
    content = await svc.export_attendance(
        db,
        academic_year_id=academic_year_id,
        assignment_id=assignment_id,
        student_id=student_id,
        status=status,
        group_id=group_id,
        direction_id=direction_id,
        faculty_id=_scoped_faculty(user, faculty_id),
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    await audit_svc.log_export(
        db, actor=user, request=request, entity_type="attendance_day",
        summary="Davomat ro'yxati yuklab olindi (CSV)",
        filters={
            "academic_year_id": academic_year_id, "assignment_id": assignment_id,
            "student_id": student_id, "status": status, "group_id": group_id,
            "direction_id": direction_id, "faculty_id": faculty_id, "date_from": date_from,
            "date_to": date_to, "search": search,
        },
        subjects=[student_id] if student_id else (),
    )
    return _csv_response(content, "davomat")


@router.get("/assignments.csv", summary="Biriktirishlar CSV (filtrlar bilan)")
async def export_assignments(
    request: Request,
    db: SessionDep,
    user: RequirePractice,
    academic_year_id: UUID | None = None,
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    status: AssignmentStatus | None = None,
    semester: Semester | None = None,
    practice_type_id: UUID | None = None,
    student_id: UUID | None = None,
    organization_id: UUID | None = None,
    area_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Response:
    # Ro'yxatdagi barcha filtrlar — CSV ekrandagi jadval bilan bir xil bo'lsin
    content = await svc.export_assignments(
        db,
        academic_year_id=academic_year_id,
        faculty_id=_scoped_faculty(user, faculty_id),
        direction_id=direction_id,
        group_id=group_id,
        course=course,
        status=status,
        semester=semester,
        practice_type_id=practice_type_id,
        student_id=student_id,
        organization_id=organization_id,
        area_id=area_id,
        supervisor_id=supervisor_id,
        search=search,
    )
    await audit_svc.log_export(
        db, actor=user, request=request, entity_type="practice_assignment",
        summary="Biriktirishlar ro'yxati yuklab olindi (CSV)",
        filters={
            "academic_year_id": academic_year_id, "faculty_id": faculty_id,
            "direction_id": direction_id, "group_id": group_id, "course": course,
            "status": status, "semester": semester, "practice_type_id": practice_type_id,
            "student_id": student_id, "organization_id": organization_id, "area_id": area_id,
            "supervisor_id": supervisor_id, "search": search,
        },
        subjects=[student_id] if student_id else (),
    )
    return _csv_response(content, "biriktirishlar")


@router.get("/final-reports.csv", summary="Yakuniy hisobotlar CSV (filtrlar bilan)")
async def export_final_reports(
    request: Request,
    db: SessionDep,
    user: RequirePractice,
    academic_year_id: UUID | None = None,
    status: FinalReportStatus | None = None,
    group_id: UUID | None = None,
    direction_id: UUID | None = None,
    faculty_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    search: str | None = None,
    semester: Semester | None = None,
) -> Response:
    content = await svc.export_final_reports(
        db,
        academic_year_id=academic_year_id,
        status=status,
        group_id=group_id,
        direction_id=direction_id,
        faculty_id=_scoped_faculty(user, faculty_id),
        course=course,
        search=search,
        semester=semester,
    )
    await audit_svc.log_export(
        db, actor=user, request=request, entity_type="final_report",
        summary="Yakuniy hisobotlar ro'yxati yuklab olindi (CSV)",
        filters={
            "academic_year_id": academic_year_id, "status": status, "group_id": group_id,
            "direction_id": direction_id, "faculty_id": faculty_id, "course": course,
            "search": search, "semester": semester,
        },
    )
    return _csv_response(content, "yakuniy_hisobotlar")


@router.get(
    "/organizations.xlsx",
    summary="Obyektlar / Tashkilotlar jadvali (Excel) — filtrlar bilan",
)
async def export_organizations(
    db: SessionDep,
    _user: RequirePartners,
    search: str | None = None,
    kind: OrganizationKind | None = None,
    region: str | None = None,
    issue: OrganizationIssue | None = None,
) -> Response:
    items, _total = await org_svc.list_organizations(
        db, offset=0, limit=10000, search=search, kind=kind, region=region, issue=issue
    )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=build_organizations_xlsx(items),
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="tashkilotlar_{ts}.xlsx"'},
    )


@router.get(
    "/areas.xlsx",
    summary="Obyektlar / Hududlar jadvali (Excel) — filtrlar bilan",
)
async def export_areas(
    db: SessionDep,
    _user: RequirePartners,
    search: str | None = None,
    region: str | None = None,
) -> Response:
    items, _total = await area_svc.list_areas(
        db, offset=0, limit=10000, search=search, region=region
    )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        content=build_areas_xlsx(items),
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="hududlar_{ts}.xlsx"'},
    )
