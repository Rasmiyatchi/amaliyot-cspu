"""Final reports endpoints — talaba submit, supervisor / admin review."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.deps import CurrentUser, RequirePractice, RequireSupervisorOrAdmin
from app.db.session import SessionDep
from app.models.enums import FinalReportStatus, Semester, UserRole
from app.models.final_report import FinalReport
from app.schemas.final_report import (
    FinalReportRead,
    FinalReportReturnRequest,
    FinalReportReviewRequest,
    FinalReportSubmit,
    FinalReportWindowRead,
)
from app.services import audit_log as audit
from app.services import final_report as svc
from app.services.scoping import (
    assert_assignment_access,
    assert_child_assignment_access,
    effective_faculty_id,
)

router = APIRouter(prefix="/final-reports", tags=["final-reports"])


@router.get("", response_model=list[FinalReportRead])
async def list_reports(
    db: SessionDep,
    user: RequireSupervisorOrAdmin,
    status_filter: FinalReportStatus | None = None,
    academic_year_id: UUID | None = None,
    group_id: UUID | None = None,
    direction_id: UUID | None = None,
    faculty_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    search: str | None = None,
    semester: Semester | None = None,
) -> list[FinalReportRead]:
    """Amaliyot rahbari (supervisor) va Adminlar: barcha hisobotlar (default: ko'rib chiqish kutayotganlar)."""
    items = await svc.list_reports(
        db,
        user=user,
        status_filter=status_filter,
        academic_year_id=academic_year_id,
        group_id=group_id,
        direction_id=direction_id,
        faculty_id=effective_faculty_id(user, faculty_id),
        course=course,
        search=search,
        semester=semester,
    )
    return [FinalReportRead.model_validate(i) for i in items]


@router.get("/by-assignment/{assignment_id}", response_model=FinalReportRead | None)
async def get_for_assignment(
    assignment_id: UUID, db: SessionDep, user: CurrentUser
) -> FinalReportRead | None:
    await assert_assignment_access(db, user, assignment_id)
    item = await svc.get_report_for_assignment(db, assignment_id)
    if not item:
        return None
    if user.role == UserRole.STUDENT:
        item = svc.for_student(item)
    return FinalReportRead.model_validate(item)


@router.get("/window/{assignment_id}", response_model=FinalReportWindowRead)
async def get_submission_window(
    assignment_id: UUID, db: SessionDep, user: CurrentUser
) -> FinalReportWindowRead:
    """Talaba kartasi uchun: hisobot yuklash mumkinmi, oxirgi kun va qolgan kunlar."""
    await assert_assignment_access(db, user, assignment_id)
    return FinalReportWindowRead.model_validate(await svc.get_submission_window(db, assignment_id))


@router.post(
    "/by-assignment/{assignment_id}",
    response_model=FinalReportRead,
    status_code=status.HTTP_201_CREATED,
    summary="Talaba: yakuniy hisobot yuborish (yangi yoki qayta)",
)
async def submit(
    assignment_id: UUID,
    data: FinalReportSubmit,
    db: SessionDep,
    user: CurrentUser,
) -> FinalReportRead:
    item = await svc.submit_report(
        db, user, assignment_id, data.title, data.file_attachment
    )
    return FinalReportRead.model_validate(svc.for_student(item))


@router.post(
    "/{report_id}/review",
    response_model=FinalReportRead,
    summary="Amaliyot rahbari (supervisor) / Admin: tasdiq yoki rad",
)
async def review(
    report_id: UUID,
    data: FinalReportReviewRequest,
    request: Request,
    db: SessionDep,
    user: RequireSupervisorOrAdmin,
) -> FinalReportRead:
    item = await svc.review_report(db, user, report_id, data.approve, data.note)
    await audit.log(
        db,
        actor=user,
        action="approve" if data.approve else "reject",
        entity_type="final_report",
        entity_id=report_id,
        summary=(
            f"Yakuniy hisobot {'tasdiqlandi' if data.approve else 'rad etildi'}: "
            f"{item.get('student_full_name') or '—'}"
        ),
        metadata={"note": data.note},
        request=request,
    )
    await db.commit()
    return FinalReportRead.model_validate(item)


@router.delete(
    "/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Talaba: o'z hisobotini o'chirish (faqat 'Kutilmoqda' holatida)",
)
async def delete_report(
    report_id: UUID,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
) -> None:
    subjects = await audit.resolve_subjects(db, "final_report", report_id)
    snap = await svc.delete_report(db, user, report_id)
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="final_report",
        entity_id=report_id,
        summary=f"Talaba yakuniy hisobotni o'chirdi: {snap.get('title') or '—'}",
        metadata=snap,
        request=request,
        subjects=subjects,
    )
    await db.commit()


@router.post(
    "/{report_id}/revert",
    response_model=FinalReportRead,
    summary="Admin: yakuniy hisobot tasdiqini bekor qilish",
)
async def revert(
    report_id: UUID,
    request: Request,
    db: SessionDep,
    user: RequirePractice,
) -> FinalReportRead:
    await assert_child_assignment_access(db, user, FinalReport, report_id, "Hisobot topilmadi")
    item = await svc.revert_report(db, user, report_id)
    await audit.log(
        db,
        actor=user,
        action="revert",
        entity_type="final_report",
        entity_id=report_id,
        summary=f"Yakuniy hisobot tasdiqi bekor qilindi: {item.get('student_full_name') or '—'}",
        request=request,
    )
    await db.commit()
    return FinalReportRead.model_validate(item)


@router.post(
    "/{report_id}/return",
    response_model=FinalReportRead,
    summary="Rahbar / Admin / Super Admin: tasdiqlangan hisobotni qayta ishlashga qaytarish",
)
async def return_report(
    report_id: UUID,
    data: FinalReportReturnRequest,
    request: Request,
    db: SessionDep,
    user: RequireSupervisorOrAdmin,
) -> FinalReportRead:
    """Holat `rejected` bo'ladi, sabab saqlanadi, talabaga xabar boradi; fayl o'chirilmaydi."""
    item = await svc.return_report(db, user, report_id, data.reason)
    await audit.log(
        db,
        actor=user,
        action="return",
        entity_type="final_report",
        entity_id=report_id,
        summary=(
            "Yakuniy hisobot qayta ishlashga qaytarildi: "
            f"{item.get('student_full_name') or '—'}"
        ),
        metadata={"reason": data.reason},
        request=request,
    )
    await db.commit()
    return FinalReportRead.model_validate(item)
