"""Stats endpoints — role-aware dashboard'lar uchun KPI'lar."""

import asyncio
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.api.deps import CurrentUser, RequireMonitoring, RequireSupervisors
from app.api.v1.reports import XLSX_MIME, check_rate_limit, report_query
from app.db.session import SessionDep
from app.models.enums import OrganizationKind, Semester, UserRole
from app.models.user import User
from app.schemas.monitoring import SupervisorReminderRequest
from app.services import audit_log as audit_svc
from app.services import excel_reports
from app.services import monitoring_stats as mon
from app.services import stats as svc
from app.services.pdf import render_dashboard_stats_pdf
from app.services.scoping import effective_faculty_id

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get(
    "/report.pdf",
    summary="Super Admin / Admin: Dashboard statistika hisoboti (PDF)",
)
async def dashboard_stats_pdf(db: SessionDep, user: CurrentUser) -> Response:
    if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN)

    stats_data = (
        await svc.super_admin_overview(db)
        if user.role == UserRole.SUPER_ADMIN
        else await svc.admin_overview(db)
    )
    admin_name = f"{user.last_name or ''} {user.first_name or ''}".strip() or user.username
    pdf_bytes = await asyncio.to_thread(render_dashboard_stats_pdf, stats_data, admin_name)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"amaliyot_statistikasi_{ts}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/admin",
    response_model=dict,
    summary="Admin bosh sahifasi KPI'lari",
)
async def admin_stats(db: SessionDep, user: CurrentUser) -> dict[str, Any]:
    if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    return await svc.admin_overview(db)


@router.get(
    "/super-admin",
    response_model=dict,
    summary="Super admin: admin stats + override queue + users",
)
async def super_admin_stats(db: SessionDep, user: CurrentUser) -> dict[str, Any]:
    if user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    return await svc.super_admin_overview(db)


@router.get(
    "/supervisor",
    response_model=dict,
    summary="Supervizor bosh sahifasi KPI'lari",
)
async def supervisor_stats(
    db: SessionDep,
    user: CurrentUser,
    academic_year_id: str | None = None,
    semester: Semester | None = None,
) -> dict[str, Any]:
    if user.role not in (UserRole.SUPERVISOR, UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    return await svc.supervisor_overview(
        db, user, academic_year_id=academic_year_id, semester=semester
    )


@router.get(
    "/student",
    response_model=dict | None,
    summary="Talaba bosh sahifasi KPI'lari (aktiv assignment)",
)
async def student_stats(db: SessionDep, user: CurrentUser) -> dict[str, Any] | None:
    if user.role not in (UserRole.STUDENT, UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    return await svc.student_overview(db, user)


# ─── Monitoring markazi (TZ 2026-12-20) — yangi endpointlar, faqat o'qish ─────


def monitoring_query(
    academic_year_id: Annotated[
        str | None, Query(description="O'quv yili UUID; 'all' — barcha yillar; bo'sh — faol yil")
    ] = None,
    semester: Semester | None = None,
    faculty_id: UUID | None = None,
    practice_type_id: UUID | None = None,
) -> excel_reports.ReportFilters:
    """Monitoring filtrlari (TZ §2): o'quv yili, semestr, fakultet, amaliyot turi."""
    return report_query(academic_year_id, semester, faculty_id, None, practice_type_id)


MonitoringQuery = Annotated[excel_reports.ReportFilters, Depends(monitoring_query)]


async def _monitoring_filters(
    db: SessionDep, user: User, f: excel_reports.ReportFilters
) -> excel_reports.ResolvedFilters:
    """Fakultet admini — faqat o'z fakulteti (so'ralgan `faculty_id` e'tiborsiz)."""
    scoped = excel_reports.ReportFilters(
        academic_year_id=f.academic_year_id,
        semester=f.semester,
        faculty_id=effective_faculty_id(user, f.faculty_id),
        practice_type_id=f.practice_type_id,
    )
    return await excel_reports.resolve_filters(db, scoped)


def _xlsx(content: bytes, prefix: str) -> Response:
    filename = excel_reports.report_filename(prefix)
    return Response(
        content=content,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/monitoring/tasks", summary="Monitoring: topshiriqlar ijrosi")
async def monitoring_tasks(
    db: SessionDep, user: RequireMonitoring, f: MonitoringQuery
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.tasks_overview(db, rf)


@router.get("/monitoring/tasks/items", summary="Monitoring: karta ortidagi topshiriqlar ro'yxati")
async def monitoring_task_items(
    db: SessionDep,
    user: RequireMonitoring,
    f: MonitoringQuery,
    key: Annotated[mon.TaskItemKey, Query(alias="status")] = "given",
    template_id: UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.task_items(
        db, rf, key=key, template_id=template_id, page=page, page_size=page_size
    )


async def _log_monitoring_export(
    db: SessionDep, request: Request, user: User, title: str, rf: Any
) -> None:
    """Monitoring Excel'i (ism-familiya, telefonlar bilan) yuklab olinishi — audit jurnaliga."""
    await audit_svc.log_export(
        db,
        actor=user,
        request=request,
        entity_type="monitoring",
        summary=f"Monitoring yuklab olindi (Excel): {title}",
        filters={
            "academic_year_id": rf.year_id,
            "semester": rf.semester,
            "faculty_id": rf.faculty_id,
            "course": rf.course,
            "practice_type_id": rf.practice_type_id,
        },
    )


@router.get("/monitoring/tasks/excel", summary="Monitoring: topshiriqlar ijrosi (Excel)")
async def monitoring_tasks_excel(
    request: Request, db: SessionDep, user: RequireMonitoring, f: MonitoringQuery
) -> Response:
    check_rate_limit(user.id)
    rf = await _monitoring_filters(db, user, f)
    data = await mon.tasks_overview(db, rf)
    sheets = mon.tasks_sheets(data, rf.summary)
    content = await asyncio.to_thread(excel_reports.build_workbook_multi, sheets)
    await _log_monitoring_export(db, request, user, "Topshiriqlar ijrosi", rf)
    return _xlsx(content, "Topshiriqlar_ijrosi")


@router.get("/monitoring/supervisors", summary="Monitoring: rahbarlar faolligi")
async def monitoring_supervisors(
    db: SessionDep,
    user: RequireMonitoring,
    f: MonitoringQuery,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_key: Annotated[mon.SupervisorStatus | None, Query(alias="status")] = None,
    load: mon.SupervisorLoad | None = None,
    sort: mon.SupervisorSort = "status",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.supervisors_overview(
        db,
        rf,
        q=q,
        status=status_key,
        load=load,
        sort=sort,
        descending=direction == "desc",
        page=page,
        page_size=page_size,
    )


@router.get("/monitoring/supervisors/excel", summary="Monitoring: rahbarlar faolligi (Excel)")
async def monitoring_supervisors_excel(
    request: Request, db: SessionDep, user: RequireMonitoring, f: MonitoringQuery
) -> Response:
    check_rate_limit(user.id)
    rf = await _monitoring_filters(db, user, f)
    data, rows = await mon.supervisors_excel_data(db, rf)
    sheets = mon.supervisors_sheets(data, rows, rf.summary)
    content = await asyncio.to_thread(excel_reports.build_workbook_multi, sheets)
    await _log_monitoring_export(db, request, user, "Rahbarlar faolligi", rf)
    return _xlsx(content, "Rahbarlar_faolligi")


@router.post(
    "/monitoring/supervisors/remind",
    summary="Monitoring: rahbarlarga eslatma (faqat bildirishnoma, kuniga bir marta)",
)
async def monitoring_supervisors_remind(
    db: SessionDep,
    request: Request,
    user: RequireSupervisors,
    f: MonitoringQuery,
    body: SupervisorReminderRequest,
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.remind_supervisors(
        db, rf, supervisor_ids=body.supervisor_ids, actor=user, request=request
    )


@router.get("/monitoring/objects", summary="Monitoring: obyektlar holati")
async def monitoring_objects(
    db: SessionDep, user: RequireMonitoring, f: MonitoringQuery
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.objects_overview(db, rf)


@router.get(
    "/monitoring/objects/items",
    summary="Monitoring: obyektlar ro'yxati (karta, guruh, sifat bandi yoki hudud bosilganda)",
)
async def monitoring_object_items(
    db: SessionDep,
    user: RequireMonitoring,
    f: MonitoringQuery,
    key: mon.ObjectItemKey = "all",
    kind: OrganizationKind | None = None,
    region: Annotated[str | None, Query(max_length=64)] = None,
    district: Annotated[str | None, Query(max_length=64)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, Any]:
    rf = await _monitoring_filters(db, user, f)
    return await mon.object_items(
        db,
        rf,
        key=key,
        kind=kind.value if kind else None,
        region=region,
        district=district,
        page=page,
        page_size=page_size,
    )


@router.get("/monitoring/objects/excel", summary="Monitoring: obyektlar holati (Excel)")
async def monitoring_objects_excel(
    request: Request, db: SessionDep, user: RequireMonitoring, f: MonitoringQuery
) -> Response:
    check_rate_limit(user.id)
    rf = await _monitoring_filters(db, user, f)
    data, rows = await mon.objects_excel_data(db, rf)
    sheets = mon.objects_sheets(data, rows, rf.summary)
    content = await asyncio.to_thread(excel_reports.build_workbook_multi, sheets)
    await _log_monitoring_export(db, request, user, "Obyektlar holati", rf)
    return _xlsx(content, "Obyektlar_holati")
