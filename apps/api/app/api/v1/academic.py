"""Academic CRUD endpoints — /academic/* (admin-only)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.deps import RequireAdmin, RequireStructure, RequireSupervisorOrAdmin
from app.db.session import SessionDep
from app.models.academic import AcademicYear, Department, Direction, Faculty, Group
from app.models.enums import UserRole
from app.schemas.academic import (
    AcademicYearCreate,
    AcademicYearRead,
    AcademicYearUpdate,
    DepartmentCreate,
    DepartmentRead,
    DepartmentUpdate,
    DirectionCreate,
    DirectionRead,
    DirectionUpdate,
    FacultyCreate,
    FacultyRead,
    FacultyUpdate,
    GroupCreate,
    GroupRead,
    GroupUpdate,
)
from app.schemas.common import Paginated
from app.services import academic as svc
from app.services import audit_log as audit
from app.services.scoping import (
    assert_faculty_scope,
    department_faculty_id,
    direction_faculty_id,
    group_faculty_id,
    require_university_admin,
)

# O'qish (GET) — har qanday admin (biriktirish/shartnoma formalari ma'lumotnoma sifatida ishlatadi;
# fakultet admini o'z fakulteti bilan cheklanadi), o'quv yillari — supervizor ham.
# Yozish — faqat "structure" ruxsati bilan.
router = APIRouter(prefix="/academic", tags=["academic"])


# ─── Faculty ──────────────────────────────────────────────
@router.get("/faculties", response_model=Paginated[FacultyRead])
async def list_faculties(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> Paginated[FacultyRead]:
    faculty_id = user.faculty_id if (user.role == UserRole.ADMIN and user.faculty_id) else None
    offset = (page - 1) * page_size
    items, total = await svc.list_faculties(db, offset, page_size, faculty_id)
    return Paginated(
        items=[FacultyRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/faculties", response_model=FacultyRead, status_code=status.HTTP_201_CREATED)
async def create_faculty(
    data: FacultyCreate, request: Request, db: SessionDep, user: RequireStructure
) -> FacultyRead:
    require_university_admin(user)
    read = FacultyRead.model_validate(await svc.create_faculty(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=Faculty, entity_type="faculty",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/faculties/{id_}", response_model=FacultyRead)
async def update_faculty(
    id_: UUID, data: FacultyUpdate, request: Request, db: SessionDep, user: RequireStructure
) -> FacultyRead:
    assert_faculty_scope(user, id_)
    before = await audit.snapshot_of(db, Faculty, id_)
    read = FacultyRead.model_validate(await svc.update_faculty(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=Faculty, entity_type="faculty",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/faculties/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_faculty(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> None:
    require_university_admin(user)
    before = await audit.snapshot_of(db, Faculty, id_)
    await svc.delete_faculty(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=Faculty, entity_type="faculty",
        entity_id=id_, before=before, deleted=True,
    )


# ─── Direction ────────────────────────────────────────────
@router.get("/directions", response_model=Paginated[DirectionRead])
async def list_directions(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    faculty_id: UUID | None = None,
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Paginated[DirectionRead]:
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    offset = (page - 1) * page_size
    items, total = await svc.list_directions(db, offset, page_size, faculty_id, search)
    return Paginated(
        items=[DirectionRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/directions", response_model=DirectionRead, status_code=status.HTTP_201_CREATED)
async def create_direction(
    data: DirectionCreate, request: Request, db: SessionDep, user: RequireStructure
) -> DirectionRead:
    assert_faculty_scope(user, data.faculty_id)
    read = DirectionRead.model_validate(await svc.create_direction(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=Direction, entity_type="direction",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/directions/{id_}", response_model=DirectionRead)
async def update_direction(
    id_: UUID, data: DirectionUpdate, request: Request, db: SessionDep, user: RequireStructure
) -> DirectionRead:
    assert_faculty_scope(user, await direction_faculty_id(db, id_))
    if data.faculty_id is not None:
        assert_faculty_scope(user, data.faculty_id)
    before = await audit.snapshot_of(db, Direction, id_)
    read = DirectionRead.model_validate(await svc.update_direction(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=Direction, entity_type="direction",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/directions/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_direction(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> None:
    assert_faculty_scope(user, await direction_faculty_id(db, id_))
    before = await audit.snapshot_of(db, Direction, id_)
    await svc.delete_direction(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=Direction, entity_type="direction",
        entity_id=id_, before=before, deleted=True,
    )


# ─── Department (Kafedra) ─────────────────────────────────
@router.get("/departments", response_model=Paginated[DepartmentRead])
async def list_departments(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    faculty_id: UUID | None = None,
) -> Paginated[DepartmentRead]:
    if user.role == UserRole.ADMIN and user.faculty_id:
        faculty_id = user.faculty_id
    offset = (page - 1) * page_size
    items, total = await svc.list_departments(db, offset, page_size, faculty_id)
    return Paginated(
        items=[DepartmentRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/departments", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
async def create_department(
    data: DepartmentCreate, request: Request, db: SessionDep, user: RequireStructure
) -> DepartmentRead:
    assert_faculty_scope(user, data.faculty_id)
    read = DepartmentRead.model_validate(await svc.create_department(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=Department, entity_type="department",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/departments/{id_}", response_model=DepartmentRead)
async def update_department(
    id_: UUID, data: DepartmentUpdate, request: Request, db: SessionDep, user: RequireStructure
) -> DepartmentRead:
    assert_faculty_scope(user, await department_faculty_id(db, id_))
    if data.faculty_id is not None:
        assert_faculty_scope(user, data.faculty_id)
    before = await audit.snapshot_of(db, Department, id_)
    read = DepartmentRead.model_validate(await svc.update_department(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=Department, entity_type="department",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/departments/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> None:
    assert_faculty_scope(user, await department_faculty_id(db, id_))
    before = await audit.snapshot_of(db, Department, id_)
    await svc.delete_department(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=Department, entity_type="department",
        entity_id=id_, before=before, deleted=True,
    )


# ─── AcademicYear ─────────────────────────────────────────
@router.get("/academic-years", response_model=list[AcademicYearRead])
async def list_academic_years(
    db: SessionDep, _: RequireSupervisorOrAdmin
) -> list[AcademicYearRead]:
    items = await svc.list_academic_years(db)
    return [AcademicYearRead.model_validate(i) for i in items]


@router.post(
    "/academic-years",
    response_model=AcademicYearRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_academic_year(
    data: AcademicYearCreate, request: Request, db: SessionDep, user: RequireStructure
) -> AcademicYearRead:
    require_university_admin(user)
    read = AcademicYearRead.model_validate(await svc.create_academic_year(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=AcademicYear, entity_type="academic_year",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/academic-years/{id_}", response_model=AcademicYearRead)
async def update_academic_year(
    id_: UUID, data: AcademicYearUpdate, request: Request, db: SessionDep, user: RequireStructure
) -> AcademicYearRead:
    require_university_admin(user)
    before = await audit.snapshot_of(db, AcademicYear, id_)
    read = AcademicYearRead.model_validate(await svc.update_academic_year(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=AcademicYear, entity_type="academic_year",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/academic-years/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_academic_year(
    id_: UUID, request: Request, db: SessionDep, user: RequireStructure
) -> None:
    require_university_admin(user)
    before = await audit.snapshot_of(db, AcademicYear, id_)
    await svc.delete_academic_year(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=AcademicYear, entity_type="academic_year",
        entity_id=id_, before=before, deleted=True,
    )


# ─── Group ────────────────────────────────────────────────
@router.get("/groups", response_model=Paginated[GroupRead])
async def list_groups(
    db: SessionDep,
    user: RequireAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    direction_id: UUID | None = None,
    academic_year_id: UUID | None = None,
    course: int | None = Query(None, ge=1, le=5),
    search: str | None = Query(None, min_length=1, max_length=100),
) -> Paginated[GroupRead]:
    faculty_id = user.faculty_id if (user.role == UserRole.ADMIN and user.faculty_id) else None
    offset = (page - 1) * page_size
    items, total = await svc.list_groups(
        db, offset, page_size, direction_id, academic_year_id, course, faculty_id, search
    )
    return Paginated(
        items=[GroupRead.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/groups", response_model=GroupRead, status_code=status.HTTP_201_CREATED)
async def create_group(
    data: GroupCreate, request: Request, db: SessionDep, user: RequireStructure
) -> GroupRead:
    assert_faculty_scope(user, await direction_faculty_id(db, data.direction_id))
    read = GroupRead.model_validate(await svc.create_group(db, data))
    await audit.record_change(
        db, actor=user, request=request, model=Group, entity_type="group",
        entity_id=read.id, before=None,
    )
    return read


@router.patch("/groups/{id_}", response_model=GroupRead)
async def update_group(
    id_: UUID, data: GroupUpdate, request: Request, db: SessionDep, user: RequireStructure
) -> GroupRead:
    assert_faculty_scope(user, await group_faculty_id(db, id_))
    if data.direction_id is not None:
        assert_faculty_scope(user, await direction_faculty_id(db, data.direction_id))
    before = await audit.snapshot_of(db, Group, id_)
    read = GroupRead.model_validate(await svc.update_group(db, id_, data))
    await audit.record_change(
        db, actor=user, request=request, model=Group, entity_type="group",
        entity_id=id_, before=before,
    )
    return read


@router.delete("/groups/{id_}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(id_: UUID, request: Request, db: SessionDep, user: RequireStructure) -> None:
    assert_faculty_scope(user, await group_faculty_id(db, id_))
    before = await audit.snapshot_of(db, Group, id_)
    await svc.delete_group(db, id_)
    await audit.record_change(
        db, actor=user, request=request, model=Group, entity_type="group",
        entity_id=id_, before=before, deleted=True,
    )
