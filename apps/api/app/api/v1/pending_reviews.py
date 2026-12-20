"""Baholanmagan (tekshiruvni kutayotgan) ishlar ro'yxati — TZ 2026-10, 2-bo'lim.

Bosh sahifadagi/monitoringdagi son ustiga bosilganda ochiladi. Fakultet admini faqat o'z
fakultetini ko'radi. Ro'yxatdan topshiriqning o'ziga (talaba biriktirishi orqali) o'tiladi.

Barcha filtrlar ixtiyoriy. `scope=active` (standart) — faqat faol biriktirishlar ishlari;
`scope=active_completed` — faol va yakunlangan (monitoring qamrovi); `scope=all` — bekor
qilingan/arxivlanganlar ham.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import RequirePracticeOrContracts
from app.db.session import SessionDep
from app.models.enums import Semester, UserRole
from app.schemas.common import Paginated
from app.schemas.pending_review import PendingReviewRow
from app.services import pending_reviews as svc

router = APIRouter(prefix="/pending-reviews", tags=["pending-reviews"])


@router.get("", response_model=Paginated[PendingReviewRow])
async def list_pending_reviews(
    db: SessionDep,
    user: RequirePracticeOrContracts,
    kind: svc.PendingKind = Query("tasks"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    faculty_id: UUID | None = None,
    direction_id: UUID | None = None,
    group_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    practice_type_id: UUID | None = None,
    supervisor_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    semester: Semester | None = None,
    submitted_from: date | None = None,
    submitted_to: date | None = None,
    scope: svc.PendingScope = Query("active"),
    sort: svc.PendingSort = Query("oldest"),
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Paginated[PendingReviewRow]:
    # Fakultet admini — faqat o'z fakulteti (so'ralgan boshqa fakultet e'tiborsiz)
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    if submitted_from and submitted_to and submitted_to < submitted_from:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Sana oralig'i noto'g'ri: 'gacha' sanasi 'dan' sanasidan oldin",
        )
    offset = (page - 1) * page_size
    items, total = await svc.list_pending(
        db,
        kind=kind,
        offset=offset,
        limit=page_size,
        faculty_id=faculty_id,
        direction_id=direction_id,
        group_id=group_id,
        course=course,
        practice_type_id=practice_type_id,
        supervisor_id=supervisor_id,
        academic_year_id=academic_year_id,
        semester=semester,
        submitted_from=submitted_from,
        submitted_to=submitted_to,
        scope=scope,
        sort=sort,
        search=search,
    )
    return Paginated(
        items=[PendingReviewRow.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )
