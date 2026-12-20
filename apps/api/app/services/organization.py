"""Organization CRUD service."""

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AssignmentStatus, OrganizationKind
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.services.organization_quality import OrganizationIssue, issue_organization_ids
from app.services.search_utils import like_pattern, normalized_col

ACTIVE_STATUSES = (AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE)


def _assigned_count_subquery() -> Any:
    return (
        select(func.count(PracticeAssignment.id))
        .where(
            PracticeAssignment.organization_id == Organization.id,
            PracticeAssignment.status.in_(ACTIVE_STATUSES),
        )
        .scalar_subquery()
    )


async def list_organizations(
    db: AsyncSession,
    offset: int,
    limit: int,
    search: str | None = None,
    kind: OrganizationKind | None = None,
    region: str | None = None,
    is_active: bool | None = None,
    issue: OrganizationIssue | None = None,
) -> tuple[list[Organization], int]:
    assigned_subq = _assigned_count_subquery()
    # Ma'lumot sifati filtri (monitoring → «Tuzatish»): qoida organization_quality'da
    issue_ids = await issue_organization_ids(db, issue) if issue else None
    base = select(
        Organization,
        func.coalesce(assigned_subq, 0).label("assigned_students_count"),
    )
    count_stmt = select(func.count(Organization.id))

    def apply(stmt):  # type: ignore[no-untyped-def]
        if search:
            # Har bir so'z alohida; apostroflar farqsiz ("Bog'ot" = "Bogʻot")
            for term in search.split():
                pattern = like_pattern(term)
                stmt = stmt.where(
                    or_(
                        *(
                            normalized_col(func.coalesce(col, "")).like(pattern, escape="\\")
                            for col in (
                                Organization.name,
                                Organization.director_full_name,
                                Organization.region,
                                Organization.district,
                                Organization.address_line,
                                Organization.inn,
                                Organization.phone,
                            )
                        )
                    )
                )
        if kind:
            stmt = stmt.where(Organization.kind == kind)
        if region:
            like_reg = f"%{region.lower()}%"
            stmt = stmt.where(
                func.lower(func.coalesce(Organization.region, "")).like(like_reg)
                | func.lower(func.coalesce(Organization.district, "")).like(like_reg)
            )
        if is_active is not None:
            stmt = stmt.where(Organization.is_active.is_(is_active))
        if issue_ids is not None:
            stmt = stmt.where(Organization.id.in_(issue_ids))
        return stmt

    base = apply(base)  # type: ignore[no-untyped-call]
    count_stmt = apply(count_stmt)  # type: ignore[no-untyped-call]

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (await db.execute(base.order_by(Organization.name).offset(offset).limit(limit))).all()
    items: list[Organization] = []
    for org, count in rows:
        org.assigned_students_count = int(count or 0)
        items.append(org)
    return items, total


async def get_organization(db: AsyncSession, id_: UUID) -> Organization:
    assigned_subq = _assigned_count_subquery()
    stmt = select(
        Organization,
        func.coalesce(assigned_subq, 0).label("assigned_students_count"),
    ).where(Organization.id == id_)
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Tashkilot topilmadi: {id_}")
    org, count = row
    org.assigned_students_count = int(count or 0)
    return org


async def create_organization(db: AsyncSession, data: BaseModel) -> Organization:
    org = Organization(**data.model_dump(exclude_unset=True))
    db.add(org)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Tashkilot yaratishda xatolik (takroriy qiymat)"
        ) from e
    await db.refresh(org)
    org.assigned_students_count = 0
    return org


async def update_organization(db: AsyncSession, id_: UUID, data: BaseModel) -> Organization:
    org = await get_organization(db, id_)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(org, key, value)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "O'zgartirish mos emas") from e
    await db.refresh(org)
    return await get_organization(db, id_)


async def delete_organization(db: AsyncSession, id_: UUID) -> None:
    org = await get_organization(db, id_)
    try:
        await db.delete(org)
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bog'langan supervizorlar yoki amaliyotlar bor — is_active=false qiling",
        ) from e
