"""Supervisors endpoints — User + profile birgalikda."""

import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from loguru import logger

from app.api.deps import RequireAdmin, RequireSupervisor, RequireSupervisors
from app.core.clock import UZB_TZ
from app.db.session import SessionDep
from app.models.enums import Semester, UserRole
from app.schemas.common import CredentialsUpdate, Paginated
from app.schemas.supervisor import (
    SupervisorBulkDeleteError,
    SupervisorBulkDeleteRequest,
    SupervisorBulkDeleteResult,
    SupervisorCreate,
    SupervisorRead,
    SupervisorUpdate,
)
from app.schemas.supervisor_import import SupervisorImportResponse
from app.services import audit_log as audit
from app.services import grade_sheet as grade_sheet_svc
from app.services import grading as grading_svc
from app.services import pdf as pdf_svc
from app.services import qr as qr_svc
from app.services import records as records_svc
from app.services import supervisor as svc
from app.services import supervisor_import as import_svc
from app.services import supervisor_report as report_svc
from app.services.import_templates import build_supervisors_template
from app.services.scoping import (
    assert_faculty_scope,
    assert_supervisor_in_scope,
    effective_faculty_id,
    is_faculty_scoped,
)

router = APIRouter(prefix="/supervisors", tags=["supervisors"])

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_IMPORT_ALLOWED_MIME = {
    _XLSX_MIME,
    "application/vnd.ms-excel",
    "application/octet-stream",
}
_IMPORT_MAX_SIZE = 20 * 1024 * 1024


@router.get(
    "/import-template",
    summary="O'qituvchi import uchun namuna Excel shablonini yuklab olish",
)
async def supervisors_import_template(_: RequireSupervisors) -> Response:
    return Response(
        content=build_supervisors_template(),
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": 'attachment; filename="oqituvchilar_import_shablon.xlsx"'},
    )


@router.post(
    "/import",
    response_model=SupervisorImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Admin: o'qituvchilarni Excel'dan import qilish",
    description=(
        "Namuna shablon ustunlari: FISh (yagona ustun), Fakultet, Kafedra, Lavozim, "
        "E-pochta. Header qatori dinamik aniqlanadi. Login berilmasa avtomatik "
        "generatsiya (login = parol). Fakultet nomi bo'yicha topiladi, kafedra yo'q "
        "bo'lsa avto-yaratiladi."
    ),
)
async def import_supervisors(
    request: Request,
    db: SessionDep,
    user: RequireSupervisors,
    file: UploadFile = File(...),  # noqa: B008
) -> SupervisorImportResponse:
    filename_lower = (file.filename or "").lower()
    is_excel_ext = filename_lower.endswith(".xlsx") or filename_lower.endswith(".xls")
    if file.content_type and file.content_type not in _IMPORT_ALLOWED_MIME and not is_excel_ext:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Qo'llab-quvvatlanmaydigan format: {file.content_type}. .xlsx yuklang.",
        )
    content = await file.read()
    if len(content) > _IMPORT_MAX_SIZE:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Fayl juda katta (max {_IMPORT_MAX_SIZE // 1024 // 1024} MB)",
        )
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Fayl bo'sh")
    result = await import_svc.import_supervisors(
        db, content, scope_faculty_id=effective_faculty_id(user)
    )
    await audit.log(
        db,
        actor=user,
        action="import",
        entity_type="supervisor",
        entity_id=None,
        summary=(
            f"O'qituvchilar importi: {result.created} qo'shildi, "
            f"{result.skipped} o'tkazildi, {len(result.errors)} xato"
        ),
        metadata={
            "file": file.filename,
            "created": result.created,
            "skipped": result.skipped,
            "errors": len(result.errors),
        },
        request=request,
    )
    await db.commit()
    return result


@router.get(
    "/me/report.pdf",
    summary="Supervizor: o'z talabalari bo'yicha yakuniy hisobot PDF",
)
async def my_report_pdf(
    db: SessionDep,
    user: RequireSupervisor,
    academic_year_id: str | None = Query(None, description="UUID yoki 'all'"),
    semester: Semester | None = None,
) -> Response:
    all_years = (academic_year_id or "").lower() == "all"
    year_uuid: UUID | None = None
    if academic_year_id and not all_years:
        try:
            year_uuid = UUID(academic_year_id)
        except ValueError as e:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "academic_year_id noto'g'ri"
            ) from e
    pdf_bytes = await report_svc.render_pdf(
        db, user, year_uuid, all_years=all_years, semester=semester
    )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"amaliyot_hisoboti_{ts}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/me/qaydnoma.pdf",
    summary="Amaliyot rahbari: baholash qaydnomasi PDF (barcha o'z talabalari yoki bittasi)",
)
async def my_qaydnoma_pdf(
    request: Request,
    db: SessionDep,
    user: RequireSupervisor,
    academic_year_id: str | None = Query(None, description="UUID yoki 'all'"),
    semester: Semester | None = None,
    assignment_id: UUID | None = Query(None, description="Faqat shu talaba (biriktirish)"),
) -> Response:
    """Baholash qaydnomasi (TZ 2026-12-17) — admin qaydnomasidan alohida shablon: davomat,
    topshiriqlar, hisobot ballari, umumiy ball va HEMIS bahosi (baholash sahifasidagi bilan bir
    xil); pastda amaliyot rahbari va fakultet dekani imzo joylari. O'ng yuqorida QR kod va
    hujjat raqami: bir xil mazmunni qayta yuklab olish o'sha raqamni beradi."""
    rows = await records_svc.supervisor_qaydnoma_rows(
        db,
        user,
        academic_year_id=academic_year_id,
        semester=semester,
        assignment_id=assignment_id,
    )
    if assignment_id and not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Biriktirish topilmadi")
    supervisor_name = f"{user.last_name} {user.first_name}".strip()
    year_name = await records_svc.qaydnoma_year_name(
        db, academic_year_id=academic_year_id, assignment_id=assignment_id
    )
    sem_label = records_svc.semester_label(semester)
    sheet = await grade_sheet_svc.issue(
        db,
        user=user,
        rows=rows,
        supervisor_name=supervisor_name,
        academic_year=year_name,
        semester=sem_label,
        filters={
            "academic_year_id": academic_year_id,
            "semester": semester.value if semester else None,
            "assignment_id": str(assignment_id) if assignment_id else None,
        },
        request=request,
    )
    if sheet is not None:
        # PDF chizishdan oldin: rahbar bo'yicha qulf va ulanish tez bo'shasin
        await db.commit()
    now = datetime.now(UZB_TZ)
    # Qayta yuklab olingan nusxa ham hujjat yaratilgan sanani ko'rsatadi — tekshiruv
    # sahifasidagi sana bilan bir xil
    formed_at = sheet.created_at.astimezone(UZB_TZ) if sheet is not None else now
    pdf_bytes = await asyncio.to_thread(
        pdf_svc.render_supervisor_qaydnoma_pdf,
        {
            "rows": rows,
            "col_max": records_svc.qaydnoma_column_max(rows),
            "supervisor_name": supervisor_name,
            "academic_year_name": year_name,
            "semester_label": sem_label,
            "generated_at": formed_at.strftime("%d.%m.%Y %H:%M"),
            "fail_grade": grading_svc.FAIL_GRADE,
            "qr_data_uri": (
                qr_svc.qr_base64(grade_sheet_svc.verify_url(sheet.token)) if sheet else None
            ),
            "doc_number": sheet.number if sheet is not None else None,
        },
    )
    filename = f"baholash_qaydnomasi_{now:%Y%m%d_%H%M}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("", response_model=Paginated[SupervisorRead])
async def list_supervisors(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    organization_id: UUID | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
    is_active: bool | None = None,
    faculty_id: UUID | None = None,
    include_unassigned: bool = Query(
        False,
        description="organization_id bilan: tashkilotga bog'lanmagan supervizorlarni ham qo'shish",
    ),
) -> Paginated[SupervisorRead]:
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    offset = (page - 1) * page_size
    items, total = await svc.list_supervisors(
        db,
        offset,
        page_size,
        organization_id,
        search,
        is_active,
        faculty_id,
        include_unassigned,
    )
    return Paginated(
        items=[SupervisorRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{id_}", response_model=SupervisorRead)
async def get_supervisor(id_: UUID, db: SessionDep, user: RequireAdmin) -> SupervisorRead:
    await assert_supervisor_in_scope(db, user, id_)
    return SupervisorRead.model_validate(await svc.get_supervisor(db, id_))


@router.post("", response_model=SupervisorRead, status_code=status.HTTP_201_CREATED)
async def create_supervisor(
    data: SupervisorCreate, request: Request, db: SessionDep, user: RequireSupervisors
) -> SupervisorRead:
    # Fakultet admini: fakultet ko'rsatilmasa — o'z fakulteti; boshqa fakultet — taqiqlanadi
    if is_faculty_scoped(user):
        if data.faculty_id is None:
            data.faculty_id = user.faculty_id
        assert_faculty_scope(user, data.faculty_id)
    result = await svc.create_supervisor(db, data)
    await audit.log(
        db,
        actor=user,
        action="create",
        entity_type="supervisor",
        entity_id=result.get("id"),
        summary=f"Supervizor qo'shildi: {result.get('full_name', '')}",
        request=request,
    )
    await db.commit()
    return SupervisorRead.model_validate(result)


@router.patch("/{id_}", response_model=SupervisorRead)
async def update_supervisor(
    id_: UUID,
    data: SupervisorUpdate,
    request: Request,
    db: SessionDep,
    user: RequireSupervisors,
) -> SupervisorRead:
    await assert_supervisor_in_scope(db, user, id_)
    if data.faculty_id is not None:
        assert_faculty_scope(user, data.faculty_id)
    result = await svc.update_supervisor(db, id_, data)
    await audit.log(
        db,
        actor=user,
        action="update",
        entity_type="supervisor",
        entity_id=id_,
        summary=f"Supervizor tahrirlandi: {result.get('full_name', '')}",
        metadata=data.model_dump(exclude_unset=True, mode="json"),
        request=request,
    )
    await db.commit()
    return SupervisorRead.model_validate(result)


@router.patch(
    "/{id_}/credentials",
    response_model=SupervisorRead,
    summary="Admin: supervizor login/parolini yangilash",
)
async def update_supervisor_credentials(
    id_: UUID,
    data: CredentialsUpdate,
    request: Request,
    db: SessionDep,
    user: RequireSupervisors,
) -> SupervisorRead:
    await assert_supervisor_in_scope(db, user, id_)
    result = await svc.update_credentials(db, id_, data)
    await audit.log(
        db,
        actor=user,
        action="login_reset",
        entity_type="supervisor",
        entity_id=id_,
        summary=f"Supervizor login/paroli o'zgartirildi: {result.get('full_name', '')}",
        request=request,
    )
    await db.commit()
    return SupervisorRead.model_validate(result)


@router.post(
    "/bulk-delete",
    response_model=SupervisorBulkDeleteResult,
    summary="Admin: ko'p tanlangan supervizorlarni o'chirish",
)
async def bulk_delete_supervisors(
    payload: SupervisorBulkDeleteRequest,
    request: Request,
    db: SessionDep,
    user: RequireSupervisors,
) -> SupervisorBulkDeleteResult:
    deleted = 0
    failed: list[SupervisorBulkDeleteError] = []

    for sid in payload.ids:
        full_name: str | None = None
        try:
            await assert_supervisor_in_scope(db, user, sid)
            supervisor = await svc.get_supervisor(db, sid)
            full_name = supervisor.get("full_name")
            await svc.delete_supervisor(db, sid)
            await audit.log(
                db,
                actor=user,
                action="delete",
                entity_type="supervisor",
                entity_id=sid,
                summary=f"Supervizor o'chirildi (ommaviy): {full_name or sid}",
                request=request,
            )
            await db.commit()
            deleted += 1
        except HTTPException as e:
            await db.rollback()
            failed.append(
                SupervisorBulkDeleteError(id=sid, full_name=full_name, error=str(e.detail))
            )
        except Exception:  # noqa: BLE001
            await db.rollback()
            logger.exception(f"Supervizorni o'chirishda kutilmagan xato: {sid}")
            failed.append(
                SupervisorBulkDeleteError(id=sid, full_name=full_name, error="Kutilmagan xatolik")
            )

    return SupervisorBulkDeleteResult(requested=len(payload.ids), deleted=deleted, failed=failed)


@router.delete("/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_supervisor(
    id_: UUID, request: Request, db: SessionDep, user: RequireSupervisors
) -> None:
    await assert_supervisor_in_scope(db, user, id_)
    snapshot = await svc.get_supervisor(db, id_)
    await svc.delete_supervisor(db, id_)
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="supervisor",
        entity_id=id_,
        summary=f"Supervizor o'chirildi: {snapshot.get('full_name', '')}",
        request=request,
    )
    await db.commit()
