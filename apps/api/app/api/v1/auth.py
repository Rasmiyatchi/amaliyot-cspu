"""Auth endpoints: /login, /refresh, /logout, /me + profile + password + avatar."""

import re
from typing import Annotated, Any
from uuid import UUID

from fastapi import (
    APIRouter,
    Cookie,
    File,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, RequireAdmin
from app.core.config import settings
from app.core.security import hash_password_async, verify_password_async
from app.db.session import SessionDep
from app.models.enums import UserRole
from app.models.student import Student
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForceChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RevokeResult,
    SendEmailCodeRequest,
    SessionRead,
    TokenResponse,
    UserMeResponse,
    VerifyEmailCodeRequest,
)
from app.services import audit_log as audit
from app.services.auth import (
    _find_user_by_username as find_user_by_username,
)
from app.services.auth import (
    authenticate,
    enforce_device_binding,
    issue_tokens_for,
    list_sessions,
    must_change_password_now,
    refresh_tokens,
    request_password_reset,
    revoke_all_refresh_tokens,
    revoke_other_sessions,
    revoke_session,
    send_email_verification_code,
    session_id_for_token,
    verify_email_code,
)
from app.services.auth import (
    logout as logout_service,
)

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "rt"
COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.JWT_REFRESH_TTL_DAYS * 86400,
        httponly=True,
        samesite="strict",
        secure=settings.APP_ENV != "development",
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


async def _failed_login_identity(db: SessionDep, typed: str) -> tuple[str, list[UUID]]:
    """Muvaffaqiyatsiz kirishda jurnalga yoziladigan login va talaba (2026-12-23).

    Mavjud login ochiq yoziladi (qo'llab-quvvatlash uchun) va talaba «Tarix»iga tushadi.
    Topilmagan login niqoblanadi: u adashib login maydoniga yozilgan parol bo'lishi mumkin.
    """
    try:
        await db.rollback()
        known = await find_user_by_username(db, typed) if typed else None
        if known is None:
            return audit.mask_login(typed), []
        return typed, await audit.resolve_subjects(db, "session", known.id)
    except Exception:  # noqa: BLE001 — jurnal yozuvi login xatosini almashtirmasin
        return audit.mask_login(typed), []


async def _log_account(
    db: SessionDep,
    request: Request,
    user: User,
    action: str,
    summary: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    await audit.log(
        db,
        actor=user,
        action=action,
        entity_type="account",
        entity_id=user.id,
        summary=summary,
        metadata=metadata,
        request=request,
    )
    await db.commit()


@router.post("/login", response_model=TokenResponse, summary="Login")
async def login(
    data: LoginRequest,
    request: Request,
    response: Response,
    db: SessionDep,
) -> TokenResponse:
    try:
        user = await authenticate(db, data.username, data.password, request)
        await enforce_device_binding(
            db,
            user,
            data.device_id,
            request,
            response,
            data.device_info.model_dump() if data.device_info else None,
        )
    except HTTPException as e:
        # Muvaffaqiyatsiz urinish ham jurnalga tushadi (parol yozilmaydi). 429 (urinishlar
        # limiti) yozilmaydi — brute-force paytida jurnalni to'ldirib yubormasin.
        if e.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            raise
        shown, subjects = await _failed_login_identity(db, data.username.strip()[:64])
        await audit.log_committed(
            db,
            actor=None,
            action="login_failed",
            entity_type="session",
            entity_id=None,
            summary=f"Kirish muvaffaqiyatsiz: {shown} — {e.detail}",
            metadata={
                "username": shown,
                "reason": str(e.detail),
                "status": e.status_code,
                "device_id": (data.device_id or "")[:16] or None,
            },
            request=request,
            subjects=subjects,
        )
        raise
    await audit.log(
        db,
        actor=user,
        action="login",
        entity_type="session",
        entity_id=user.id,
        summary=f"Tizimga kirdi: {user.username}",
        metadata={"role": user.role.value, "device": user.device_label},
        request=request,
    )
    access, refresh, ttl = await issue_tokens_for(db, user, request)
    _set_refresh_cookie(response, refresh)
    return TokenResponse(
        access_token=access,
        expires_in=ttl,
        must_change_password=await must_change_password_now(db, user),
        device_id=user.device_id if user.role == UserRole.STUDENT else None,
    )


@router.post("/refresh", response_model=TokenResponse, summary="Refresh access token")
async def refresh(
    request: Request,
    response: Response,
    db: SessionDep,
    rt: Annotated[str | None, Cookie()] = None,
) -> TokenResponse:
    if not rt:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh cookie topilmadi",
        )
    access, new_refresh, ttl = await refresh_tokens(db, rt, request)
    _set_refresh_cookie(response, new_refresh)
    return TokenResponse(access_token=access, expires_in=ttl)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Logout")
async def logout(
    response: Response,
    db: SessionDep,
    rt: Annotated[str | None, Cookie()] = None,
) -> None:
    await logout_service(db, rt)
    _clear_refresh_cookie(response)


# ─── Faol sessiyalar (qurilmalar) boshqaruvi — TZ item 11 (admin profillari) ──────


@router.get("/sessions", response_model=list[SessionRead], summary="Faol sessiyalar")
async def list_my_sessions(
    db: SessionDep,
    user: RequireAdmin,
    rt: Annotated[str | None, Cookie()] = None,
) -> list[SessionRead]:
    items = await list_sessions(db, user.id, rt)
    return [SessionRead.model_validate(i) for i in items]


@router.post(
    "/sessions/revoke-others",
    response_model=RevokeResult,
    summary="Joriydan boshqa barcha sessiyalarni uzish",
)
async def revoke_other_my_sessions(
    request: Request,
    db: SessionDep,
    user: RequireAdmin,
    rt: Annotated[str | None, Cookie()] = None,
) -> RevokeResult:
    current_sid = await session_id_for_token(db, rt)
    count = await revoke_other_sessions(db, user.id, current_sid)
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="session",
        entity_id=user.id,
        summary=f"Boshqa sessiyalar uzildi: {count} ta",
        metadata={"revoked": count, "scope": "others"},
        request=request,
    )
    await db.commit()
    return RevokeResult(revoked=count)


@router.post(
    "/sessions/{session_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Bitta sessiyani uzish",
)
async def revoke_my_session(
    session_id: UUID,
    request: Request,
    db: SessionDep,
    user: RequireAdmin,
) -> None:
    count = await revoke_session(db, user.id, session_id)
    if count == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sessiya topilmadi")
    await audit.log(
        db,
        actor=user,
        action="delete",
        entity_type="session",
        entity_id=user.id,
        summary="Sessiya uzildi",
        metadata={"session_id": str(session_id), "revoked": count},
        request=request,
    )
    await db.commit()


async def _me_response(db: SessionDep, user: User) -> UserMeResponse:
    """`must_change_password` — bayroq emas, hozir amal qiladigan talab (sozlamaga qarab)."""
    out = UserMeResponse.model_validate(user)
    out.must_change_password = await must_change_password_now(db, user)
    out.is_email_verified = bool(user.is_email_verified)
    out.is_profile_complete = bool(user.is_profile_complete)
    if user.role == UserRole.STUDENT:
        exempt = (
            await db.execute(select(Student.practice_exempt).where(Student.user_id == user.id))
        ).scalar_one_or_none()
        out.practice_exempt = bool(exempt)
    if user.avatar_url:
        out.avatar_url = user.avatar_url.replace("\\", "/")
    return out


@router.get("/me", response_model=UserMeResponse, summary="Current user info")
async def me(db: SessionDep, user: CurrentUser) -> UserMeResponse:
    return await _me_response(db, user)


@router.patch(
    "/me",
    response_model=UserMeResponse,
    summary="O'z profilini tahrirlash (ism, email, telefon)",
)
async def update_me(
    data: ProfileUpdateRequest, request: Request, db: SessionDep, user: CurrentUser
) -> UserMeResponse:
    payload = data.model_dump(exclude_unset=True)
    if user.role == UserRole.STUDENT:
        # Talaba familiya, ism va otasining ismini o'zgartira olmaydi — faqat email va telefon
        for restricted_key in ("first_name", "last_name", "middle_name"):
            payload.pop(restricted_key, None)

    # Telefon raqami tekshiruvi (TZ item 2: +998 XX XXX XX XX)
    if "phone" in payload and payload["phone"]:
        raw_phone = str(payload["phone"]).strip()
        phone_digits = re.sub(r"[^\d+]", "", raw_phone)
        if not re.match(r"^\+998\d{9}$", phone_digits):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Telefon raqami O'zbekiston formatida (+998 XX XXX XX XX) bo'lishi shart",
            )
        payload["phone"] = phone_digits

    # Email o'zgarsa — yangi email qayta tasdiqlanishi shart (TZ item 3)
    if "email" in payload:
        new_email = (payload["email"] or "").strip().lower() or None
        if new_email != (user.email or "").lower():
            user.is_email_verified = False
            user.email_verified_at = None
        payload["email"] = new_email

    before = {key: getattr(user, key, None) for key in payload}
    for key, value in payload.items():
        setattr(user, key, value)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email allaqachon band") from e
    await db.refresh(user)
    changes = audit.diff(before, {key: getattr(user, key, None) for key in payload})
    if changes:
        await _log_account(
            db, request, user, "update", f"Profilini tahrirladi: {user.username}",
            {"changes": changes},
        )
    return await _me_response(db, user)


@router.post(
    "/me/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="O'z parolini o'zgartirish",
)
async def change_my_password(
    data: ChangePasswordRequest,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
    rt: Annotated[str | None, Cookie()] = None,
) -> None:
    if not await verify_password_async(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Joriy parol noto'g'ri")
    if data.new_password == user.username:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Yangi parol login bilan bir xil bo'lmasin"
        )
    user.password_hash = await hash_password_async(data.new_password)
    user.must_change_password = False
    user.password_reset_required = False
    # Boshqa qurilma/brauzerlardagi sessiyalar yopiladi; joriy brauzer saqlanadi
    await revoke_all_refresh_tokens(db, user.id, keep_token=rt)
    await db.commit()
    await _log_account(
        db, request, user, "password_change", f"Parolini o'zgartirdi: {user.username}"
    )


@router.post(
    "/me/force-change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Birinchi kirishda majburiy parol almashtirish (joriy parolsiz)",
)
async def force_change_my_password(
    data: ForceChangePasswordRequest,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
    rt: Annotated[str | None, Cookie()] = None,
) -> None:
    if not user.must_change_password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Sizdan parol almashtirish talab qilinmaydi — oddiy /me/change-password ishlatilsin",
        )
    if data.new_password == user.username:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Yangi parol login bilan bir xil bo'lmasin"
        )
    user.password_hash = await hash_password_async(data.new_password)
    user.must_change_password = False
    user.password_reset_required = False
    await revoke_all_refresh_tokens(db, user.id, keep_token=rt)
    await db.commit()
    await _log_account(
        db,
        request,
        user,
        "password_change",
        f"Majburiy parol almashtirildi: {user.username}",
        {"forced": True},
    )


@router.post(
    "/me/avatar",
    response_model=UserMeResponse,
    summary="Avatar yuklash",
)
async def upload_avatar(
    db: SessionDep,
    user: CurrentUser,
    file: UploadFile = File(...),
) -> UserMeResponse:
    from app.services import uploads as uploads_svc

    ext = (file.filename or "").split(".")[-1].lower()
    content_type = (file.content_type or "").lower()
    if not content_type.startswith("image/") and ext not in ("jpg", "jpeg", "png", "webp"):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Faqat rasm fayllari (jpg, png, webp)",
        )
    attachment = await uploads_svc.save_file(
        db, file, user, allowed_extensions={"jpg", "jpeg", "png", "webp"}
    )
    posix_path = attachment["path"].replace("\\", "/")
    user.avatar_url = f"/api/v1/uploads/file/{posix_path}"
    await db.commit()
    await db.refresh(user)
    return await _me_response(db, user)


@router.post(
    "/email/send-code",
    summary="Email tasdiqlash uchun 6-xonali kod yuborish (TZ item 3)",
)
async def send_email_code(
    data: SendEmailCodeRequest,
    db: SessionDep,
    user: CurrentUser,
) -> dict[str, Any]:
    return await send_email_verification_code(db, user, data.email)


@router.post(
    "/email/verify-code",
    response_model=UserMeResponse,
    summary="Email kodini tekshirib tasdiqlash (TZ item 3)",
)
async def verify_code(
    data: VerifyEmailCodeRequest,
    db: SessionDep,
    user: CurrentUser,
) -> UserMeResponse:
    updated = await verify_email_code(db, user, data.email, data.code)
    return await _me_response(db, updated)


@router.post(
    "/forgot-password",
    summary="Amaliyot ID (login) orqali vaqtinchalik parol so'rash (TZ item 5)",
)
async def forgot_password(
    data: ForgotPasswordRequest,
    db: SessionDep,
    request: Request,
) -> dict[str, str]:
    result = await request_password_reset(db, data.username, request)
    known = await find_user_by_username(db, data.username.strip())
    if known is not None:
        await audit.log(
            db,
            actor=None,
            action="password_reset_request",
            entity_type="account",
            entity_id=known.id,
            summary=f"Vaqtinchalik parol emailga yuborildi: {known.username}",
            metadata={"masked_email": result.get("masked_email")},
            request=request,
        )
        await db.commit()
    return result
