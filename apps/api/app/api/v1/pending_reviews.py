"""Baholanmagan (tekshiruvni kutayotgan) ishlar ro'yxati — TZ 2026-10, 2-bo'lim.

Bosh sahifadagi/monitoringdagi son ustiga bosilganda ochiladi. Fakultet admini faqat o'z
fakultetini ko'radi. Ro'yxatdan topshiriqning o'ziga (talaba biriktirishi orqali) o'tiladi.
"""

from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import RequirePracticeOrContracts
from app.db.session import SessionDep
from app.models.enums import UserRole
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
    group_id: UUID | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Paginated[PendingReviewRow]:
    # Fakultet admini — faqat o'z fakulteti (so'ralgan boshqa fakultet e'tiborsiz)
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    offset = (page - 1) * page_size
    items, total = await svc.list_pending(
        db,
        kind=kind,
        offset=offset,
        limit=page_size,
        faculty_id=faculty_id,
        group_id=group_id,
        search=search,
    )
    return Paginated(
        items=[PendingReviewRow.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )
