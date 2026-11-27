"""Bir xil F.I.Sh.li talabalar: ro'yxat va birlashtirish (2026-11-27, faqat super admin).

Monitoring → Muammolar kartasi shu endpointlarni ishlatadi. HEMIS importga tegilmaydi.
"""

from fastapi import APIRouter, Request

from app.api.deps import RequireSuperAdmin
from app.db.session import SessionDep
from app.schemas.student_merge import DuplicateGroup, StudentMergeRequest, StudentMergeResult
from app.services import audit_log as audit
from app.services import student_merge as svc
from app.services.access_restriction import invalidate_cache

router = APIRouter(prefix="/student-duplicates", tags=["students"])


@router.get(
    "",
    response_model=list[DuplicateGroup],
    summary="Bir xil F.I.Sh.li talabalar guruhlari",
)
async def list_duplicates(db: SessionDep, _: RequireSuperAdmin) -> list[DuplicateGroup]:
    return [DuplicateGroup.model_validate(g) for g in await svc.find_duplicates(db)]


@router.post(
    "/merge",
    response_model=StudentMergeResult,
    summary="Ikki talaba profilini bittaga birlashtirish (dry_run — faqat reja)",
)
async def merge(
    data: StudentMergeRequest, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> StudentMergeResult:
    if data.dry_run:
        return StudentMergeResult.model_validate(
            await svc.plan_merge(db, data.primary_id, data.secondary_id)
        )
    result = await svc.merge_students(db, data.primary_id, data.secondary_id)
    sec = result["secondary"]
    await audit.log(
        db,
        actor=user,
        action="merge",
        entity_type="student",
        entity_id=data.primary_id,
        summary=(
            f"Talabalar birlashtirildi: {result['secondary_label']} → {result['primary_label']} "
            f"(ikkinchi profil o'chirildi)"
        ),
        metadata={
            "secondary": sec,
            "primary_before": result["primary_before"],
            "moves": result["moves"],
            "daily_hours_dropped": result["daily_hours_dropped"],
            "fills": result["fills"],
        },
        request=request,
    )
    await db.commit()
    # Ikkinchi hisobning kirish cheklovlari asosiy hisobga ko'chgan bo'lishi mumkin
    invalidate_cache()
    return StudentMergeResult.model_validate({**result, "done": True})
