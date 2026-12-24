"""Qaydnomalar (records) endpointlari — agregatsiya + Excel + PDF."""

import asyncio
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status

from app.api.deps import RequirePractice, RequireSuperAdmin
from app.db.session import SessionDep
from app.models.enums import AssignmentStatus, DegreeType, EducationForm, UserRole
from app.schemas.record import RecordRow
from app.services import audit_log as audit_svc
from app.services import pdf as pdf_svc
from app.services import records as svc
from app.services.qaydnoma_excel import build_qaydnoma_xlsx
from app.services.scoping import assert_assignment_access

router = APIRouter(prefix="/records", tags=["records"])

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _filters(
    academic_year_id: UUID | None,
    direction_id: UUID | None,
    course: int | None,
    group_id: UUID | None,
    supervisor_id: UUID | None,
    education_form: EducationForm | None,
    degree_type: DegreeType | None,
    start_from: date | None,
    end_to: date | None,
    search: str | None,
    is_archived: bool = False,
    faculty_id: UUID | None = None,
    status: AssignmentStatus | None = None,
) -> dict:
    return {
        "academic_year_id": academic_year_id,
        "direction_id": direction_id,
        "course": course,
        "group_id": group_id,
        "supervisor_id": supervisor_id,
        "education_form": education_form,
        "degree_type": degree_type,
        "start_from": start_from,
        "end_to": end_to,
        "search": search,
        "is_archived": is_archived,
        "faculty_id": faculty_id,
        "status": status,
    }


@router.get("", response_model=list[RecordRow], summary="Qaydnomalar ro'yxati")
async def list_records(
    db: SessionDep,
    current_user: RequirePractice,
    academic_year_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    group_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    education_form: EducationForm | None = None,
    degree_type: DegreeType | None = None,
    start_from: date | None = None,
    end_to: date | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
    is_archived: bool = Query(False),
    status: AssignmentStatus | None = None,
) -> list[RecordRow]:
    faculty_id = current_user.faculty_id if current_user.role == UserRole.ADMIN else None
    rows = await svc.list_records(
        db,
        **_filters(
            academic_year_id,
            direction_id,
            course,
            group_id,
            supervisor_id,
            education_form,
            degree_type,
            start_from,
            end_to,
            search,
            is_archived,
            faculty_id,
            status,
        ),
    )
    return [RecordRow.model_validate(r) for r in rows]


async def _log_records_export(
    db: SessionDep,
    request: Request,
    user: Any,
    kind: str,
    rows: list[Any],
    academic_year_id: UUID | None,
) -> None:
    """Qaydnoma (baholar, ism-familiya) yuklab olinishi audit jurnaliga (2026-12-23)."""
    await audit_svc.log_export(
        db,
        actor=user,
        request=request,
        entity_type="grade_sheet",
        summary=f"Baholash qaydnomasi yuklab olindi ({kind}): {len(rows)} talaba",
        filters={"academic_year_id": academic_year_id, "format": kind},
        rows=len(rows),
    )


@router.get("/export.xlsx", summary="Baholash qaydnomasi Excel")
async def export_xlsx(
    request: Request,
    db: SessionDep,
    current_user: RequirePractice,
    academic_year_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    group_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    education_form: EducationForm | None = None,
    degree_type: DegreeType | None = None,
    start_from: date | None = None,
    end_to: date | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
    is_archived: bool = Query(False),
    status: AssignmentStatus | None = None,
) -> Response:
    """PDF bilan bir xil ko'rinish va ballar (2026-12-20): davomat, topshiriqlar, hisobot
    ballari, umumiy ball va baho; pastda shkala izohi va avvalgi imzo qo'yadiganlar."""
    faculty_id = current_user.faculty_id if current_user.role == UserRole.ADMIN else None
    rows = await svc.list_records(
        db,
        **_filters(
            academic_year_id,
            direction_id,
            course,
            group_id,
            supervisor_id,
            education_form,
            degree_type,
            start_from,
            end_to,
            search,
            is_archived,
            faculty_id,
            status,
        ),
    )
    context = await svc.admin_qaydnoma_context(db, rows, academic_year_id=academic_year_id)
    content = await asyncio.to_thread(build_qaydnoma_xlsx, context)
    await _log_records_export(db, request, current_user, "Excel", rows, academic_year_id)
    return Response(
        content=content,
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": 'attachment; filename="qaydnomalar.xlsx"'},
    )


@router.get("/baholash-qaydnomasi.pdf", summary="Baholash qaydnomasi PDF")
async def baholash_qaydnomasi(
    request: Request,
    db: SessionDep,
    current_user: RequirePractice,
    academic_year_id: UUID | None = None,
    direction_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    group_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    education_form: EducationForm | None = None,
    degree_type: DegreeType | None = None,
    start_from: date | None = None,
    end_to: date | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
    is_archived: bool = Query(False),
    status: AssignmentStatus | None = None,
) -> Response:
    """Amaliyot rahbari qaydnomasi bilan bir xil ko'rinish (2026-12-20). Imzo bloki
    avvalgicha (item 9): bo'lim boshlig'i sozlamadan, amaliyot rahbari — qaydnomadagi barcha
    qatorlar yagona supervizorga tegishli bo'lsa, avtomatik."""
    faculty_id = current_user.faculty_id if current_user.role == UserRole.ADMIN else None
    rows = await svc.list_records(
        db,
        **_filters(
            academic_year_id,
            direction_id,
            course,
            group_id,
            supervisor_id,
            education_form,
            degree_type,
            start_from,
            end_to,
            search,
            is_archived,
            faculty_id,
            status,
        ),
    )
    context = await svc.admin_qaydnoma_context(db, rows, academic_year_id=academic_year_id)
    pdf_bytes = await asyncio.to_thread(pdf_svc.render_records_pdf, context)
    await _log_records_export(db, request, current_user, "PDF", rows, academic_year_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="baholash_qaydnomasi.pdf"'},
    )


async def _set_archived(
    db: SessionDep, request: Request, user: RequirePractice, id_: UUID, archived: bool
) -> None:
    from app.services import audit_log as audit

    # Fakultet admini faqat o'z fakulteti qaydnomasini arxivlaydi; amal auditga yoziladi
    await assert_assignment_access(db, user, id_)
    await svc.set_record_archive_status(db, id_, is_archived=archived)
    await audit.log(
        db,
        actor=user,
        action="update",
        entity_type="practice_assignment",
        entity_id=id_,
        summary="Qaydnoma arxivlandi" if archived else "Qaydnoma arxivdan tiklandi",
        metadata={"is_archived": archived},
        request=request,
    )
    await db.commit()


@router.post("/{id_}/archive", summary="Qaydnomani arxivlash")
async def archive_record(
    id_: UUID,
    request: Request,
    db: SessionDep,
    user: RequirePractice,
) -> dict[str, str]:
    await _set_archived(db, request, user, id_, True)
    return {"message": "Qaydnoma arxivlandi"}


@router.post("/{id_}/unarchive", summary="Qaydnomani arxivdan chiqarish (tiklash)")
async def unarchive_record(
    id_: UUID,
    request: Request,
    db: SessionDep,
    user: RequirePractice,
) -> dict[str, str]:
    await _set_archived(db, request, user, id_, False)
    return {"message": "Qaydnoma tiklandi"}


@router.delete(
    "/{id_}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Qaydnomani o'chirish (Super Admin, faqat qoralama/bekor qilingan)",
)
async def delete_record(
    id_: UUID,
    request: Request,
    db: SessionDep,
    user: RequireSuperAdmin,
) -> None:
    from app.services import audit_log as audit

    subjects = await audit.resolve_subjects(db, "practice_assignment", id_)
    snapshot = await svc.delete_record(db, id_)
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="practice_assignment",
        entity_id=id_,
        summary="Qaydnoma (biriktirish) o'chirildi",
        metadata=snapshot,
        request=request,
        subjects=subjects,
    )
    await db.commit()
