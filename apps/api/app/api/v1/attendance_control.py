"""Davomat nazorati — past davomatli talabalar ogohlantirishlari (faqat Super Admin).

Kirish FAQAT tasdiqdan keyin cheklanadi (`POST /confirm`) — avtomatik cheklov yo'q.
"""

from fastapi import APIRouter, Request

from app.api.deps import RequireSuperAdmin
from app.db.session import SessionDep
from app.schemas.attendance_control import (
    AttendanceWarningConfirm,
    AttendanceWarningConfirmResult,
    AttendanceWarnings,
)
from app.services import access_restriction as restriction_svc
from app.services import attendance_control as svc
from app.services import audit_log as audit

router = APIRouter(prefix="/attendance-control", tags=["attendance-control"])


@router.get(
    "/warnings",
    response_model=AttendanceWarnings,
    summary="Bugungacha davomati chegaradan past faol talaba-amaliyotlar",
)
async def list_warnings(db: SessionDep, _: RequireSuperAdmin) -> AttendanceWarnings:
    return AttendanceWarnings.model_validate(await svc.list_warnings(db))


@router.post(
    "/warnings/confirm",
    response_model=AttendanceWarningConfirmResult,
    summary="Tasdiq: tanlangan talabalar kirishini cheklash",
)
async def confirm_warnings(
    data: AttendanceWarningConfirm, request: Request, db: SessionDep, user: RequireSuperAdmin
) -> AttendanceWarningConfirmResult:
    result = await svc.confirm(
        db,
        assignment_ids=data.assignment_ids,
        message=data.message,
        ends_at=data.ends_at,
        actor=user,
    )
    for item in result["restricted"]:
        await audit.log(
            db,
            actor=user,
            action="create",
            entity_type="access_restriction",
            entity_id=item["restriction_id"],
            summary=(
                f"Kirish cheklandi (davomat {item['percent']}% < {result['threshold']}%): "
                f"{item['student_full_name']}"
            ),
            metadata={
                "source": "attendance_control",
                "assignment_id": str(item["assignment_id"]),
                "user_id": str(item["user_id"]),
                "percent": item["percent"],
                "threshold": result["threshold"],
                "practice_type": item["practice_type_name"],
                "ends_at": data.ends_at.isoformat() if data.ends_at else None,
            },
            request=request,
        )
    await db.commit()
    # Commit'dan keyin — oraliqda keshga tushgan eski holat chiqib ketsin (access_restrictions kabi)
    restriction_svc.invalidate_cache()
    return AttendanceWarningConfirmResult.model_validate(result)
