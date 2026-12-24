"""Talaba amaliyot arizalari (PracticeApplication) endpointlari."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, RequireContracts, RequireStudent, RequireSuperAdmin
from app.db.session import SessionDep
from app.models.enums import ApplicationStatus
from app.models.practice_application import PracticeApplication
from app.schemas.practice_application import (
    ApplicationCreate,
    ApplicationRead,
    ApplicationResubmit,
    ApplicationReview,
)
from app.services import audit_log as audit
from app.services import practice_application as svc

router = APIRouter(prefix="/practice-applications", tags=["practice-applications"])

_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# Shartnoma arizasi oqimidagi amallar — audit jurnali matni (2026-12-23)
_APP_ACTIONS = {
    "create": "Shartnoma arizasi yuborildi",
    "upload_scan": "Imzolangan skan yuklandi",
    "approve": "Shartnoma arizasi tasdiqlandi",
    "reject": "Shartnoma arizasi rad etildi",
    "resubmit": "Ariza qayta yuborildi",
    "confirm_scan": "Imzolangan skan tasdiqlandi",
    "archive": "Shartnoma arxivlandi",
    "unarchive": "Shartnoma arxivdan chiqarildi",
    "return": "Ariza tuzatishga qaytarildi",
    "delete": "Shartnoma arizasi o'chirildi",
}


async def _status_of(db: SessionDep, id_: UUID) -> str | None:
    obj = await db.get(PracticeApplication, id_, populate_existing=True)
    return obj.status.value if obj else None


async def _audit_app(
    db: SessionDep,
    request: Request,
    user: Any,
    action: str,
    read: ApplicationRead,
    *,
    before_status: str | None,
    extra: dict[str, Any] | None = None,
    deleted: bool = False,
) -> None:
    summary = f"{_APP_ACTIONS[action]}: {read.student_name or '—'}"
    if read.organization_name:
        summary += f" — {read.organization_name}"
    if read.contract_number:
        summary += f" (№ {read.contract_number})"
    after_status = None if deleted else getattr(read.status, "value", read.status)
    meta: dict[str, Any] = dict(extra or {})
    if before_status != after_status:
        meta["changes"] = [{"field": "status", "before": before_status, "after": after_status}]
    await audit.log(
        db,
        actor=user,
        action=action,
        entity_type="practice_application",
        entity_id=read.id,
        summary=summary,
        metadata=meta or None,
        request=request,
        subjects=[read.student_id],
    )
    await db.commit()


# ─── Talaba ───────────────────────────────────────────────
@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
async def create_application(
    data: ApplicationCreate, request: Request, db: SessionDep, user: RequireStudent
) -> ApplicationRead:
    read = ApplicationRead.model_validate(await svc.create_for_student(db, user, data))
    await _audit_app(db, request, user, "create", read, before_status=None)
    return read


@router.get("/my", response_model=list[ApplicationRead])
async def my_applications(db: SessionDep, user: RequireStudent) -> list[ApplicationRead]:
    return [ApplicationRead.model_validate(r) for r in await svc.list_my(db, user)]


@router.get("/contract-types")
async def contract_types(db: SessionDep, _: CurrentUser) -> list[dict]:
    """Talaba tanlashi mumkin bo'lgan shartnoma turlari (faol shablonlar)."""
    return await svc.list_contract_types(db)


@router.get("/{id_}/preview-pdf")
async def preview_contract_pdf(id_: UUID, db: SessionDep, _: RequireContracts):
    """Shartnomani tasdiqlashdan oldin PDF ko'rinishda ko'rish (saqlashsiz)."""
    from fastapi.responses import Response

    try:
        pdf_bytes = await svc.preview_contract_pdf(db, id_)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": "inline; filename=preview.pdf"},
        )
    except HTTPException:
        raise
    except Exception as e:
        from loguru import logger

        logger.exception(f"Contract preview error ({id_}): {e}")
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "Shartnomani oldindan ko'rishda xatolik"
        ) from e


@router.get("/{id_}/contract.docx")
async def download_contract(id_: UUID, db: SessionDep, user: CurrentUser) -> FileResponse:
    path, number = await svc.contract_file_path(db, user, id_)
    # If the file is actually a PDF (it ends with .pdf), return it as PDF
    ext = path.suffix.lower()
    if ext == ".pdf":
        return FileResponse(
            path, media_type="application/pdf", filename=f"{number or 'shartnoma'}.pdf"
        )
    return FileResponse(path, media_type=_DOCX_MIME, filename=f"{number or 'shartnoma'}.docx")


@router.get("/{id_}/contract.pdf")
async def download_contract_pdf(id_: UUID, db: SessionDep, user: CurrentUser) -> FileResponse:
    """PDF sifatida yuklab olish (frontend /contract.pdf ga murojaat qiladi)."""
    path, number = await svc.contract_file_path(db, user, id_)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return FileResponse(
            path, media_type="application/pdf", filename=f"{number or 'shartnoma'}.pdf"
        )
    return FileResponse(path, media_type=_DOCX_MIME, filename=f"{number or 'shartnoma'}.docx")


@router.post("/{id_}/upload-scan", response_model=ApplicationRead)
async def upload_scan(
    id_: UUID, request: Request, db: SessionDep, user: CurrentUser, file: UploadFile = File(...)
) -> ApplicationRead:
    # Hajm avval tekshiriladi (butun faylni o'qib bo'lgach ham aniq xabar: "14.2 MB — maks 20 MB")
    content = await file.read()
    svc.check_scan_size(len(content))
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(
        await svc.upload_scan(db, id_, user, content, file.filename or "scan.pdf")
    )
    await _audit_app(db, request, user, "upload_scan", read, before_status=before)
    return read


@router.get("/{id_}/scan")
async def download_scan(id_: UUID, db: SessionDep, user: CurrentUser) -> FileResponse:
    # Service doesn't have download_scan yet, let's just do it here
    from fastapi import HTTPException

    app_obj = await svc._get_obj(db, id_)
    if user.role not in ("admin", "super_admin"):
        student = await svc._student_for_user(db, user)
        if app_obj.student_id != student.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Ruxsat yo'q")

    if not app_obj.scan_file:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Skan yuklanmagan")

    from app.services.pdf import STORAGE_DIR as PDF_STORAGE_DIR

    abs_path = PDF_STORAGE_DIR.parent.parent / app_obj.scan_file["path"]
    if not abs_path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fayl topilmadi")

    return FileResponse(
        abs_path, media_type=app_obj.scan_file["mime"], filename=app_obj.scan_file["name"]
    )


# ─── Admin ────────────────────────────────────────────────


@router.get("/approved-contracts", response_model=list[ApplicationRead])
async def list_approved_contracts(
    db: SessionDep,
    _: RequireContracts,
    status_filter: list[ApplicationStatus] | None = Query(None, alias="status"),
    search: str | None = Query(None, min_length=1, max_length=100),
) -> list[ApplicationRead]:
    """Tasdiqlangan va shartnoma fayli mavjud arizalar — admin 'Shartnomalar' bo'limi uchun."""
    if status_filter:
        rows = await svc.list_all(
            db,
            status_filter=status_filter,
            search=search,
            exclude_archived=False,
        )
    else:
        # Default ("Barchasi" / All): faqat faol tasdiqlanganlar (ARCHIVED va EXPIRED chiqarilmaydi)
        rows = await svc.list_all(
            db,
            status_filter=[ApplicationStatus.APPROVED, ApplicationStatus.ACTIVE],
            search=search,
            exclude_archived=True,
        )
    # Faqat shartnoma fayli yoki raqami bor arizalar
    rows = [r for r in rows if r.get("contract_file") or r.get("contract_number")]
    return [ApplicationRead.model_validate(r) for r in rows]


@router.get("", response_model=list[ApplicationRead])
async def list_applications(
    db: SessionDep,
    _: RequireContracts,
    status_filter: list[ApplicationStatus] | None = Query(None, alias="status"),
    region: str | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
    include_archived: bool = Query(False),
) -> list[ApplicationRead]:
    rows = await svc.list_all(
        db,
        status_filter=status_filter,
        region=region,
        search=search,
        exclude_archived=not include_archived if status_filter is None else False,
    )
    return [ApplicationRead.model_validate(r) for r in rows]


@router.get("/appendix")
async def appendix(db: SessionDep, _: RequireContracts) -> list[dict]:
    """Ilova — hudud bo'yicha 2+ talabali guruhlar."""
    return await svc.appendix_by_region(db)


@router.get("/{id_}", response_model=ApplicationRead)
async def get_application(id_: UUID, db: SessionDep, _: RequireContracts) -> ApplicationRead:
    return ApplicationRead.model_validate(await svc.get_one(db, id_))


# ─── Super Admin — QR tasdiq ──────────────────────────────
@router.post("/{id_}/approve", response_model=ApplicationRead)
async def approve_application(
    id_: UUID, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> ApplicationRead:
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(await svc.approve(db, id_, user))
    await _audit_app(db, request, user, "approve", read, before_status=before)
    return read


@router.post("/{id_}/reject", response_model=ApplicationRead)
async def reject_application(
    id_: UUID, data: ApplicationReview, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> ApplicationRead:
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(await svc.reject(db, id_, user, data.review_note))
    await _audit_app(
        db, request, user, "reject", read, before_status=before,
        extra={"reason": data.review_note},
    )
    return read


@router.post("/{id_}/resubmit", response_model=ApplicationRead)
async def resubmit_application(
    id_: UUID, data: ApplicationResubmit, request: Request, db: SessionDep, user: RequireStudent
) -> ApplicationRead:
    """Talaba: tuzatishga qaytarilgan arizani to'g'irlab qayta yuborish."""
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(
        await svc.resubmit(db, id_, user, data.variable_values)
    )
    await _audit_app(db, request, user, "resubmit", read, before_status=before)
    return read


@router.post("/{id_}/confirm-scan", response_model=ApplicationRead)
async def confirm_scan(
    id_: UUID, request: Request, db: SessionDep, user: RequireContracts
) -> ApplicationRead:
    """Admin: imzolangan skanni tasdiqlash — shartnoma yopiladi (ACTIVE)."""
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(await svc.confirm_scan(db, id_, user))
    await _audit_app(db, request, user, "confirm_scan", read, before_status=before)
    return read


@router.post("/{id_}/archive", response_model=ApplicationRead)
async def archive_application(
    id_: UUID, request: Request, db: SessionDep, user: RequireContracts
) -> ApplicationRead:
    """Arizani arxivga o'tkazish (status -> ARCHIVED)."""
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(await svc.archive_application(db, id_, user))
    await _audit_app(db, request, user, "archive", read, before_status=before)
    return read


@router.post("/{id_}/unarchive", response_model=ApplicationRead)
async def unarchive_application(
    id_: UUID, request: Request, db: SessionDep, user: RequireContracts
) -> ApplicationRead:
    """Arizani arxivdan chiqarish (status -> APPROVED/ACTIVE)."""
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(await svc.unarchive_application(db, id_, user))
    await _audit_app(db, request, user, "unarchive", read, before_status=before)
    return read


@router.post("/{id_}/return", response_model=ApplicationRead)
async def return_application(
    id_: UUID, data: ApplicationReview, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> ApplicationRead:
    """Arizani kamchiliklar sababli tuzatishga qaytarish."""
    if not data.return_reason:
        from fastapi import HTTPException

        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Qaytarish sababi kiritilishi shart")
    before = await _status_of(db, id_)
    read = ApplicationRead.model_validate(
        await svc.return_application(db, id_, user, data.return_reason)
    )
    await _audit_app(
        db, request, user, "return", read, before_status=before,
        extra={"reason": data.return_reason},
    )
    return read


@router.delete("/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_application(
    id_: UUID, request: Request, db: SessionDep, user: RequireContracts
) -> None:
    """Arxivlangan arizani (shartnomani) butunlay o'chirish (faqat Admin)."""
    read = ApplicationRead.model_validate(await svc.get_one(db, id_))
    before = getattr(read.status, "value", read.status)
    await svc.delete_application(db, id_)
    await _audit_app(db, request, user, "delete", read, before_status=before, deleted=True)
