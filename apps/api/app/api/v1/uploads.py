"""Uploads endpoints — fayl yuklash, attachment biriktirish, fayl serve qilish.

Oqim:
1. POST /uploads/entity/{kind}/{entity_id} — multipart fayl, RBAC tekshirilib
   diskka saqlanadi va entity'ning attachments JSONB ga qo'shiladi.
2. DELETE /uploads/entity/{kind}/{entity_id}/{attachment_id} — biriktirmani o'chiradi.
3. GET /uploads/file/{path:path} — auth bilan fayl beradi (download/inline). Istisno: joriy
   avatarlar (`users.avatar_url`) login'siz — `<img src>` token yubora olmaydi.

Kind: "task" | "journal" | "analysis".
RBAC:
- Student: o'ziniki bo'lgan task/journal/analysis ga yuklashi mumkin
- Supervisor: o'ziga biriktirilgan assignmentlar ichida
- Admin / Super admin: hammasi
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi import Path as FPath
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.db.session import SessionDep
from app.models.enums import UserRole
from app.models.task import JournalEntry, LessonAnalysis, Task
from app.models.user import User
from app.services import grading_lock
from app.services import uploads as svc
from app.services.scoping import assert_assignment_access
from app.services.task import (
    _check_student_owns,
    _check_supervisor_owns,
    assert_task_submission_open,
)

router = APIRouter(prefix="/uploads", tags=["uploads"])

# /file/... uchun: token bo'lmasa xato bermaydi — avatar tekshiruvidan keyin talab qilinadi
_optional_bearer = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


async def _check_entity_access(  # type: ignore[no-untyped-def]
    db, kind: str, entity_id: UUID, user, *, write: bool = False
) -> None:
    """Foydalanuvchi entity'ga ruxsati borligini tekshiradi.

    Super admin — hammasi; fakultet admini — faqat o'z fakulteti talabalarining yozuvlari
    (boshqa fakultet → 404, fayl diskka yozilmaydi ham); talaba/supervizor — o'ziniki.
    """
    if user.role == UserRole.SUPER_ADMIN:
        return

    if kind == "task":
        entity = await db.get(Task, entity_id)
    elif kind == "journal":
        entity = await db.get(JournalEntry, entity_id)
    elif kind == "analysis":
        entity = await db.get(LessonAnalysis, entity_id)
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Noto'g'ri turi")

    if not entity:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Yozuv topilmadi")

    if user.role == UserRole.ADMIN:
        await assert_assignment_access(db, user, entity.assignment_id)
    elif user.role == UserRole.STUDENT:
        await _check_student_owns(db, entity.assignment_id, user.id)
        if write and kind == "task":
            # Deadline o'tgach talaba fayl qo'sha yoki o'chira olmaydi (2026-12-23)
            await assert_task_submission_open(db, entity_id)
    elif user.role == UserRole.SUPERVISOR:
        owned = await _check_supervisor_owns(db, entity.assignment_id, user.id)
        if write:
            # Kirishi cheklangan talaba yoki baholash muddati o'tgan — rahbar fayl qo'sha
            # yoki o'chira olmaydi (2026-12-23)
            await grading_lock.assert_supervisor_can_grade(db, user, owned)
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN)


async def _check_assignment_access(  # type: ignore[no-untyped-def]
    db, assignment_id: UUID, user
) -> None:
    """Assignment bo'yicha ko'rish ruxsati: super admin — hammasi, fakultet admini — o'z
    fakulteti (boshqa fakultet → 404), talaba/supervizor — o'ziniki."""
    if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        await assert_assignment_access(db, user, assignment_id)
        return
    if user.role == UserRole.STUDENT:
        await _check_student_owns(db, assignment_id, user.id)
    elif user.role == UserRole.SUPERVISOR:
        await _check_supervisor_owns(db, assignment_id, user.id)
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN)


@router.get(
    "/assignments/{assignment_id}/all",
    summary="Assignment bo'yicha barcha hujjatlar (topshiriq + kundalik + tahlil)",
)
async def list_assignment_attachments(
    assignment_id: UUID, db: SessionDep, user: CurrentUser
) -> list[dict]:
    await _check_assignment_access(db, assignment_id, user)
    return await svc.list_all_for_assignment(db, assignment_id)


@router.post(
    "/standalone",
    summary="Mustaqil fayl yuklash (Document yoki Avatar uchun)",
)
async def upload_standalone(
    db: SessionDep,
    user: CurrentUser,
    file: UploadFile = File(...),
) -> dict:
    """Faylni saqlaydi va attachment metadata qaytaradi.

    Document yoki har qanday entity'ga keyinchalik biriktirish uchun ishlatiladi.
    """
    attachment = await svc.save_file(db, file, user)
    return {"attachment": attachment}


@router.post(
    "/entity/{kind}/{entity_id}",
    summary="Fayl yuklash va task/journal/analysis ga biriktirish",
)
async def upload_attachment(
    kind: str,
    entity_id: UUID,
    db: SessionDep,
    user: CurrentUser,
    file: UploadFile = File(...),
) -> dict:
    if kind not in {"task", "journal", "analysis"}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "kind: task | journal | analysis"
        )
    await _check_entity_access(db, kind, entity_id, user, write=True)
    attachment = await svc.save_file(db, file, user)
    attachments = await svc.attach_to_entity(db, kind, entity_id, attachment)
    return {"attachment": attachment, "all": attachments}


@router.delete(
    "/entity/{kind}/{entity_id}/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Biriktirmani o'chirish",
)
async def delete_attachment(
    kind: str,
    entity_id: UUID,
    attachment_id: str,
    db: SessionDep,
    user: CurrentUser,
) -> None:
    if kind not in {"task", "journal", "analysis"}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "kind: task | journal | analysis"
        )
    await _check_entity_access(db, kind, entity_id, user, write=True)
    await svc.detach_from_entity(db, kind, entity_id, attachment_id)


AVATAR_URL_PREFIX = "/api/v1/uploads/file/"


async def _is_avatar_path(db: AsyncSession, path: str) -> bool:
    """Bu yo'l biror foydalanuvchining joriy avatari (`users.avatar_url`) mi.

    Avatar `<img src>` orqali ko'rsatiladi — brauzer rasm so'roviga Bearer token qo'sha
    olmaydi, shuning uchun FAQAT avatarlar login'siz beriladi. Qolgan hamma fayl (topshiriq,
    kundalik, tahlil, hujjat) faqat tizimga kirganlarga.
    """
    try:
        rel = (
            svc.uploads_path(path).relative_to(svc.STORAGE_ROOT.parent.resolve()).as_posix()
        )
    except (HTTPException, ValueError):
        return False
    # Eski (Windows'da yozilgan) yozuvlarda teskari chiziq bo'lishi mumkin
    variants = [AVATAR_URL_PREFIX + rel, AVATAR_URL_PREFIX + rel.replace("/", "\\")]
    found = (
        await db.execute(select(User.id).where(User.avatar_url.in_(variants)).limit(1))
    ).scalar_one_or_none()
    return found is not None


@router.get(
    "/file/{path:path}",
    summary="Yuklab olingan faylni qaytarish (avatar — ochiq, qolgani — auth talab qilinadi)",
)
async def serve_file(
    request: Request,
    db: SessionDep,
    token: Annotated[str | None, Depends(_optional_bearer)],
    path: str = FPath(..., description="Storage'ga nisbiy yo'l"),
) -> FileResponse:
    is_avatar = await _is_avatar_path(db, path)
    if not is_avatar:
        # Avval auth — login'siz so'rovga fayl bor-yo'qligi ham bildirilmaydi (doim 401)
        if not token:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Noto'g'ri yoki muddati o'tgan token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        await get_current_user(request, token, db)

    abs_path = svc.uploads_path(path)
    if not abs_path.exists() or not abs_path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fayl topilmadi")

    ext = abs_path.suffix.lower()
    media_type = "application/octet-stream"
    if ext == ".pdf":
        media_type = "application/pdf"
    elif ext in [".jpg", ".jpeg"]:
        media_type = "image/jpeg"
    elif ext == ".png":
        media_type = "image/png"
    elif ext == ".webp":
        media_type = "image/webp"

    return FileResponse(
        path=abs_path,
        filename=abs_path.name,
        media_type=media_type,
        content_disposition_type="inline",
        # Avatar yo'li har yuklashda yangi (tasodifiy nom) — mazmuni o'zgarmaydi, brauzer keshlaydi
        headers={"Cache-Control": "private, max-age=86400"} if is_avatar else None,
    )
