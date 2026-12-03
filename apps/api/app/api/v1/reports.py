"""Monitoring → Tahlil: Excel hisobotlar (2026-12-03).

GET /reports/{leaders|general|attendance|objects|faculty-stats}/excel

- Ruxsat: super admin va "Monitoring" huquqi bor admin (sidebar'dagi Monitoring bilan bir xil).
- Fakultet admini — faqat o'z fakulteti (so'ralgan `faculty_id` e'tiborsiz qoldiriladi).
- Tezlik cheklovi: har bir foydalanuvchi uchun 1 daqiqada ko'pi bilan 5 ta hisobot.
"""

import asyncio
import time
from collections import deque
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.deps import RequireMonitoring
from app.db.session import SessionDep
from app.models.enums import Semester
from app.models.user import User
from app.services import excel_reports as svc
from app.services.scoping import effective_faculty_id

router = APIRouter(prefix="/reports", tags=["reports"])

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

RATE_LIMIT = 5
RATE_WINDOW_SECONDS = 60.0
RATE_LIMIT_DETAIL = (
    "Juda ko'p so'rov: 1 daqiqada ko'pi bilan 5 ta hisobot. Birozdan keyin urinib ko'ring."
)
#: user_id → oxirgi so'rovlar vaqti (monotonic). Bitta uvicorn worker — xotiradagi hisob yetarli.
_hits: dict[UUID, deque[float]] = {}


def check_rate_limit(user_id: UUID, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    q = _hits.setdefault(user_id, deque())
    while q and now - q[0] >= RATE_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        retry = max(1, int(RATE_WINDOW_SECONDS - (now - q[0])) + 1)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            RATE_LIMIT_DETAIL,
            headers={"Retry-After": str(retry)},
        )
    q.append(now)


def report_query(
    academic_year_id: Annotated[
        str | None, Query(description="O'quv yili UUID; 'all' — barcha yillar; bo'sh — faol yil")
    ] = None,
    semester: Semester | None = None,
    faculty_id: UUID | None = None,
    course: Annotated[int | None, Query(ge=1, le=6)] = None,
    practice_type_id: UUID | None = None,
) -> svc.ReportFilters:
    year: UUID | str | None = None
    if academic_year_id:
        if academic_year_id == "all":
            year = "all"
        else:
            try:
                year = UUID(academic_year_id)
            except ValueError as e:
                raise HTTPException(
                    422, "academic_year_id noto'g'ri: UUID yoki 'all' bo'lishi kerak"
                ) from e
    return svc.ReportFilters(
        academic_year_id=year,
        semester=semester,
        faculty_id=faculty_id,
        course=course,
        practice_type_id=practice_type_id,
    )


ReportQuery = Annotated[svc.ReportFilters, Depends(report_query)]


async def render_report(db: SessionDep, user: User, kind: str, f: svc.ReportFilters) -> Response:
    check_rate_limit(user.id)
    spec = svc.REPORTS[kind]
    scoped = svc.ReportFilters(
        academic_year_id=f.academic_year_id,
        semester=f.semester,
        faculty_id=effective_faculty_id(user, f.faculty_id),
        course=f.course,
        practice_type_id=f.practice_type_id,
    )
    rf = await svc.resolve_filters(db, scoped)
    sheet = await spec.builder(db, rf)
    content = await asyncio.to_thread(svc.build_workbook, sheet)
    filename = svc.report_filename(spec.filename_prefix)
    return Response(
        content=content,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/leaders/excel", summary="Rahbarlar hisoboti (Excel)")
async def leaders_excel(db: SessionDep, user: RequireMonitoring, f: ReportQuery) -> Response:
    return await render_report(db, user, "leaders", f)


@router.get("/general/excel", summary="Umumiy talabalar hisoboti (Excel)")
async def general_excel(db: SessionDep, user: RequireMonitoring, f: ReportQuery) -> Response:
    return await render_report(db, user, "general", f)


@router.get("/attendance/excel", summary="Davomat hisoboti (Excel)")
async def attendance_excel(db: SessionDep, user: RequireMonitoring, f: ReportQuery) -> Response:
    return await render_report(db, user, "attendance", f)


@router.get("/objects/excel", summary="Obyektlar hisoboti (Excel)")
async def objects_excel(db: SessionDep, user: RequireMonitoring, f: ReportQuery) -> Response:
    return await render_report(db, user, "objects", f)


@router.get("/faculty-stats/excel", summary="Fakultet statistikasi (Excel)")
async def faculty_stats_excel(db: SessionDep, user: RequireMonitoring, f: ReportQuery) -> Response:
    return await render_report(db, user, "faculty-stats", f)
