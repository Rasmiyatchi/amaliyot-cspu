"""Organizations endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.deps import RequireAdmin, RequirePartners
from app.db.session import SessionDep
from app.models.enums import OrganizationKind
from app.models.organization import Organization
from app.schemas.common import Paginated
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
)
from app.services import audit_log as audit
from app.services import organization as svc
from app.services.organization_quality import OrganizationIssue

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=Paginated[OrganizationRead])
async def list_organizations(
    db: SessionDep,
    _: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    search: str | None = Query(None, min_length=1, max_length=100),
    kind: OrganizationKind | None = None,
    region: str | None = None,
    is_active: bool | None = None,
    issue: OrganizationIssue | None = None,
) -> Paginated[OrganizationRead]:
    offset = (page - 1) * page_size
    items, total = await svc.list_organizations(
        db, offset, page_size, search, kind, region, is_active, issue
    )
    return Paginated(
        items=[OrganizationRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{id_}", response_model=OrganizationRead)
async def get_organization(id_: UUID, db: SessionDep, _: RequireAdmin) -> OrganizationRead:
    return OrganizationRead.model_validate(await svc.get_organization(db, id_))


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
async def create_organization(
    data: OrganizationCreate, request: Request, db: SessionDep, user: RequirePartners
) -> OrganizationRead:
    read = OrganizationRead.model_validate(await svc.create_organization(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=Organization, entity_type="organization",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/{id_}", response_model=OrganizationRead)
async def update_organization(
    id_: UUID, data: OrganizationUpdate, request: Request, db: SessionDep, user: RequirePartners
) -> OrganizationRead:
    before = await audit.snapshot_of(db, Organization, id_)
    read = OrganizationRead.model_validate(await svc.update_organization(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=Organization, entity_type="organization",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    id_: UUID, request: Request, db: SessionDep, user: RequirePartners
) -> None:
    before = await audit.snapshot_of(db, Organization, id_)
    await svc.delete_organization(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=Organization, entity_type="organization",
        entity_id=id_, before=before, deleted=True,
    )
