"""Davomat nazorati — past davomatli talabalar ogohlantirishlari (faqat Super Admin).

Kirish FAQAT tasdiqdan keyin cheklanadi (`POST /confirm`) — avtomatik cheklov yo'q.
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import RequireSuperAdmin
from app.core.clock import today_uzb
from app.db.session import SessionDep
from app.schemas.attendance_control import (
    AttendanceWarningConfirm,
    AttendanceWarningConfirmResult,
    AttendanceWarnings,
)
from app.services import access_restriction as restriction_svc
from app.services import attendance_control as svc
from app.services import audit_log as audit
from app.services import excel_reports

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

router = APIRouter(prefix="/attendance-control", tags=["attendance-control"])


@router.get(
    "/warnings",
    response_model=AttendanceWarnings,
    summary="Bugungacha davomati chegaradan past faol talaba-amaliyotlar",
)
async def list_warnings(db: SessionDep, _: RequireSuperAdmin) -> AttendanceWarnings:
    return AttendanceWarnings.model_validate(await svc.list_warnings(db))


@router.get(
    "/warnings.xlsx",
    summary="Past davomatli talabalar ro'yxati — Excel (F.I.Sh., fakultet, yo'nalish, guruh)",
)
async def warnings_excel(request: Request, db: SessionDep, user: RequireSuperAdmin) -> Response:
    data = await svc.list_warnings(db)
    if not data["enabled"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Davomat nazorati sozlamalarda o'chirilgan")
    today = today_uzb()
    sheet = svc.warnings_sheet(data, day=today)
    content = await asyncio.to_thread(excel_reports.build_workbook, sheet)
    # Shaxsiy ma'lumotli ro'yxat tashqariga chiqadi — kim va qachon yuklab olgani yoziladi
    await audit.log(
        db,
        actor=user,
        action="export",
        entity_type="attendance_warnings",
        entity_id=None,
        summary=f"Past davomatli talabalar ro'yxati Excel'ga yuklab olindi ({len(sheet.rows)} ta)",
        metadata={"count": len(sheet.rows), "threshold": data["threshold"]},
        request=request,
    )
    await db.commit()
    filename = excel_reports.report_filename(f"past_davomat_{data['threshold']}foiz", today)
    return Response(
        content=content,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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
