"""Admin service — admin va super_admin foydalanuvchilar CRUD.

Faqat super_admin chaqira oladi (RBAC endpoint'da).
"""

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.security import hash_password_async
from app.models.academic import Faculty
from app.models.enums import UserRole
from app.models.user import User


def _to_dict(
    u: User, faculty_name: str | None = None, created_by_name: str | None = None
) -> dict[str, Any]:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "phone": u.phone,
        "first_name": u.first_name,
        "last_name": u.last_name,
        "middle_name": u.middle_name,
        "full_name": u.full_name,
        "role": u.role,
        "is_active": u.is_active,
        "is_root": u.is_root,
        "last_login_at": u.last_login_at,
        "created_at": u.created_at,
        "created_by_name": created_by_name,
        "faculty_id": u.faculty_id,
        "faculty_name": faculty_name,
        "permissions": u.permissions or [],
    }


def _creator_name_col(creator: Any) -> Any:
    """Yaratuvchi F.I.Sh. (bo'sh bo'lsa NULL)."""
    return func.nullif(
        func.trim(
            func.concat(
                func.coalesce(creator.last_name, ""), " ", func.coalesce(creator.first_name, "")
            )
        ),
        "",
    )


def _assert_root_protected(user: User, current_user_id: UUID | None, *, hard: bool) -> None:
    """ROOT (asosiy administrator) himoyasi — TZ item 10.

    `hard=True` (o'chirish/bloklash/demote): hech kim bajara olmaydi.
    `hard=False` (tahrir/credentials): faqat ROTning o'zi bajara oladi.
    """
    if not user.is_root:
        return
    if hard:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Asosiy administrator (ROOT) hisobini o'chirish, bloklash yoki rolini "
            "o'zgartirish mumkin emas",
        )
    if current_user_id is None or current_user_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Asosiy administrator (ROOT) hisobini faqat o'zi tahrirlay oladi",
        )


async def list_admins(
    db: AsyncSession,
    *,
    offset: int = 0,
    limit: int = 50,
    search: str | None = None,
    is_active: bool | None = None,
) -> tuple[list[dict[str, Any]], int]:
    creator = aliased(User)
    base = (
        select(
            User,
            Faculty.name.label("faculty_name"),
            _creator_name_col(creator).label("created_by_name"),
        )
        .outerjoin(Faculty, Faculty.id == User.faculty_id)
        .outerjoin(creator, creator.id == User.created_by_id)
        .where(User.role.in_([UserRole.ADMIN, UserRole.SUPER_ADMIN]))
    )
    count_stmt = select(func.count(User.id)).where(
        User.role.in_([UserRole.ADMIN, UserRole.SUPER_ADMIN])
    )

    if search:
        like = f"%{search.lower()}%"
        cond = or_(
            func.lower(User.username).like(like),
            func.lower(User.first_name).like(like),
            func.lower(User.last_name).like(like),
        )
        base = base.where(cond)
        count_stmt = count_stmt.where(cond)

    if is_active is not None:
        base = base.where(User.is_active.is_(is_active))
        count_stmt = count_stmt.where(User.is_active.is_(is_active))

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(
            base.order_by(User.role, User.last_name, User.first_name).offset(offset).limit(limit)
        )
    ).all()
    return [_to_dict(u, fname, cname) for u, fname, cname in rows], total


async def get_admin(db: AsyncSession, admin_id: UUID) -> dict[str, Any]:
    creator = aliased(User)
    stmt = (
        select(
            User,
            Faculty.name.label("faculty_name"),
            _creator_name_col(creator).label("created_by_name"),
        )
        .outerjoin(Faculty, Faculty.id == User.faculty_id)
        .outerjoin(creator, creator.id == User.created_by_id)
        .where(User.id == admin_id)
    )
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin topilmadi")
    user, faculty_name, created_by_name = row
    if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin topilmadi")
    return _to_dict(user, faculty_name, created_by_name)


async def create_admin(
    db: AsyncSession, data: BaseModel, created_by_id: UUID | None = None
) -> dict[str, Any]:
    payload = data.model_dump()
    role = payload.get("role") or UserRole.ADMIN
    if role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Faqat 'admin' yoki 'super_admin' rol qo'llab-quvvatlanadi"
        )

    if payload.get("faculty_id") is not None and await db.get(Faculty, payload["faculty_id"]) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Fakultet topilmadi")

    user = User(
        username=payload["username"],
        password_hash=await hash_password_async(payload["password"]),
        email=payload.get("email") or None,
        phone=payload.get("phone") or None,
        first_name=payload["first_name"],
        last_name=payload["last_name"],
        middle_name=payload.get("middle_name") or None,
        role=role,
        is_active=True,
        faculty_id=payload.get("faculty_id") if role == UserRole.ADMIN else None,
        permissions=(payload.get("permissions") or []) if role == UserRole.ADMIN else [],
        created_by_id=created_by_id,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bu username yoki email allaqachon mavjud",
        ) from e
    await db.refresh(user)

    faculty_name = None
    if user.faculty_id:
        fac = await db.get(Faculty, user.faculty_id)
        faculty_name = fac.name if fac else None

    return _to_dict(user, faculty_name)


async def update_admin(
    db: AsyncSession, admin_id: UUID, data: BaseModel, current_user_id: UUID | None = None
) -> dict[str, Any]:
    user = await db.get(User, admin_id)
    if not user or user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin topilmadi")

    payload = data.model_dump(exclude_unset=True)
    payload.pop("is_root", None)  # is_root API orqali o'zgartirilmaydi
    demotes = payload.get("role") not in (None, UserRole.SUPER_ADMIN)
    deactivates = payload.get("is_active") is False

    # ROOT himoyasi (item 10): bloklash/demote hech kim, boshqa tahrir faqat o'zi.
    _assert_root_protected(user, current_user_id, hard=demotes or deactivates)

    if user.role == UserRole.SUPER_ADMIN and (demotes or deactivates):
        if current_user_id is not None and user.id == current_user_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "O'zingizni super admin rolidan chiqarib yoki bloklab bo'lmaydi",
            )
        remaining = (
            await db.execute(
                select(func.count(User.id)).where(
                    User.role == UserRole.SUPER_ADMIN,
                    User.is_active.is_(True),
                    User.id != user.id,
                )
            )
        ).scalar_one()
        if remaining == 0:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Tizimda kamida bitta faol super admin qolishi kerak",
            )
    new_faculty = payload.get("faculty_id")
    if new_faculty is not None and await db.get(Faculty, new_faculty) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Fakultet topilmadi")
    if "role" in payload and payload["role"] not in (
        UserRole.ADMIN,
        UserRole.SUPER_ADMIN,
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Rolni faqat admin/super_admin oralig'ida o'zgartirish mumkin",
        )

    for key, value in payload.items():
        setattr(user, key, value)

    # Super admin uchun faculty_id doim None
    if user.role == UserRole.SUPER_ADMIN:
        user.faculty_id = None
        user.permissions = []

    if deactivates:
        from app.services.auth import revoke_all_refresh_tokens

        await revoke_all_refresh_tokens(db, user.id)

    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email band") from e
    await db.refresh(user)

    faculty_name = None
    if user.faculty_id:
        fac = await db.get(Faculty, user.faculty_id)
        faculty_name = fac.name if fac else None

    return _to_dict(user, faculty_name)


async def delete_admin(
    db: AsyncSession, admin_id: UUID, current_user_id: UUID
) -> None:
    user = await db.get(User, admin_id)
    if not user or user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin topilmadi")

    # ROOT (asosiy administrator) o'chirilmaydi — hech kim tomonidan (item 10).
    _assert_root_protected(user, current_user_id, hard=True)

    if user.id == current_user_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "O'zingizni o'chirib bo'lmaydi"
        )

    # Oxirgi super_admin'ni o'chirish bo'lmasin
    if user.role == UserRole.SUPER_ADMIN:
        remaining = (
            await db.execute(
                select(func.count(User.id)).where(
                    User.role == UserRole.SUPER_ADMIN, User.id != user.id
                )
            )
        ).scalar_one()
        if remaining == 0:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Tizimda kamida bitta super admin qolishi kerak",
            )

    await db.delete(user)
    await db.commit()


async def update_credentials(
    db: AsyncSession, admin_id: UUID, data: BaseModel, current_user_id: UUID | None = None
) -> dict[str, Any]:
    """Username va/yoki password yangilash (super admin only)."""
    user = await db.get(User, admin_id)
    if not user or user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin topilmadi")

    # ROOT credentials'ini faqat o'zi o'zgartiradi (item 10).
    _assert_root_protected(user, current_user_id, hard=False)

    payload = data.model_dump(exclude_unset=True)
    new_username = payload.get("username")
    new_password = payload.get("password")
    if not new_username and not new_password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Kamida username yoki parolni kiriting",
        )
    if new_username and new_username != user.username:
        user.username = new_username
    if new_password:
        user.password_hash = await hash_password_async(new_password)
        from app.services.auth import revoke_all_refresh_tokens

        await revoke_all_refresh_tokens(db, user.id)

    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu username band") from e
    await db.refresh(user)
    return _to_dict(user)
