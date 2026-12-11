"""Qurilma bog'lash (dvc cookie, A3 avto qayta bog'lash, A4) — HAQIQIY PostgreSQL'da (2026-12-10).

Login route funksiyasi to'g'ridan-to'g'ri chaqiriladi (authenticate → enforce_device_binding →
audit → tokenlar). Faqat `TEST_DATABASE_URL` berilganda ishlaydi (bo'sh, migratsiyalangan TEST
bazasi — hech qachon ishlab turgan baza emas!), aks holda o'tkazib yuboriladi:

    set TEST_DATABASE_URL=postgresql+asyncpg://t:t@127.0.0.1:55433/t
    pytest tests/test_auth_device_db.py
"""

import os
from collections.abc import AsyncIterator, Awaitable, Callable
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.api.v1.auth import login as login_route
from app.api.v1.students import update_student_device_policy
from app.core.security import hash_password_async
from app.models.audit_log import AuditLog
from app.models.enums import UserRole
from app.models.notification import Notification
from app.models.refresh_token import RefreshToken
from app.models.student import Student
from app.models.user import User
from app.schemas.auth import DeviceInfo, LoginRequest, TokenResponse
from app.schemas.student import StudentDevicePolicyUpdate
from app.services import attendance as attendance_svc
from app.services import auth as auth_svc
from app.services import device_cookie as dc
from app.services import student as student_svc
from app.services import student_merge as merge_svc
from app.services.system_settings import ensure_settings
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request
from starlette.responses import Response

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL berilmagan")

PASSWORD = "secret123"  # noqa: S105 — test paroli

UA_ANDROID = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Mobile Safari/537.36"
)
UA_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
UA_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)
UA_TELEGRAM = (
    "Mozilla/5.0 (Linux; Android 12; M2101K6G Build/SKQ1.211006.001; wv) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Version/4.0 Chrome/120.0.6099.230 Mobile Safari/537.36"
)

ANDROID_INFO: dict[str, Any] = {
    "platform": "Android",
    "platform_version": "14",
    "model": "SM-A546E",
    "brand": "Google Chrome",
    "screen": "412x915@2.63",
    "timezone": "Asia/Tashkent",
    "language": "uz-UZ",
    "touch": True,
    "gpu": "Adreno (TM) 642L",
}
IPHONE_INFO: dict[str, Any] = {
    "platform": "iOS",
    "platform_version": "17.5.1",
    "model": "iPhone",
    "screen": "390x844@3",
    "timezone": "Asia/Tashkent",
    "touch": True,
    "gpu": "Apple GPU",
}
WINDOWS_INFO: dict[str, Any] = {
    "platform": "Windows",
    "platform_version": "11",
    "screen": "1920x1080@1",
    "timezone": "Asia/Tashkent",
    "gpu": "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
}


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    assert URL
    engine = create_async_engine(URL)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def admin(db: AsyncSession) -> User:
    """Faol super admin — qurilma xabarlarini oladi va device-policy'ni o'zgartiradi."""
    u = User(
        username=f"adm{uuid4().hex[:10]}",
        password_hash="x",
        role=UserRole.SUPER_ADMIN,
        first_name="Admin",
        last_name="Test",
        is_active=True,
    )
    db.add(u)
    await db.commit()
    return u


SetRebind = Callable[..., Awaitable[None]]


@pytest.fixture
async def rebind(db: AsyncSession) -> AsyncIterator[SetRebind]:
    """Avto qayta bog'lash sozlamalari — test boshida o'chiq, oxirida avvalgi holatga qaytadi."""
    s = await ensure_settings(db)
    before = (s.device_auto_rebind_enabled, s.device_auto_rebind_ios)

    async def set_(enabled: bool, ios: bool = False) -> None:
        s.device_auto_rebind_enabled, s.device_auto_rebind_ios = enabled, ios
        await db.commit()

    await set_(False)
    yield set_
    await set_(*before)


async def _student(db: AsyncSession, *, tag: str | None = None, **user_kw: Any) -> User:
    tag = tag or uuid4().hex[:10]
    user = User(
        username=f"st{uuid4().hex[:12]}",
        password_hash=await hash_password_async(PASSWORD),
        role=UserRole.STUDENT,
        first_name="Ali",
        last_name=f"Qurilma{tag}",
        is_active=True,
        **user_kw,
    )
    db.add(user)
    await db.flush()
    db.add(Student(user_id=user.id, hemis_id=uuid4().hex[:12]))
    await db.commit()
    return user


def _request(ua: str, cookie: str | None = None, path: str = "/api/v1/auth/login") -> Request:
    headers = [(b"user-agent", ua.encode())]
    if cookie:
        headers.append((b"cookie", f"{dc.DEVICE_COOKIE}={cookie}".encode()))
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": path,
            "headers": headers,
            "query_string": b"",
            "client": ("10.1.2.3", 5555),
            "server": ("test", 80),
            "scheme": "http",
        }
    )


def _dvc(resp: Response) -> str | None:
    for header in resp.headers.getlist("set-cookie"):
        if header.startswith(f"{dc.DEVICE_COOKIE}="):
            return header.split(";", 1)[0].split("=", 1)[1]
    return None


def _dvc_header(resp: Response) -> str:
    return next(h for h in resp.headers.getlist("set-cookie") if h.startswith("dvc="))


async def _login(
    db: AsyncSession,
    user: User,
    device_id: str,
    *,
    ua: str = UA_ANDROID,
    info: dict[str, Any] | None = None,
    cookie: str | None = None,
) -> tuple[TokenResponse, Response]:
    resp = Response()
    data = LoginRequest(
        username=user.username,
        password=PASSWORD,
        device_id=device_id,
        device_info=DeviceInfo(**(ANDROID_INFO if info is None else info)),
    )
    out = await login_route(data, _request(ua, cookie), resp, db)
    return out, resp


async def _login_fails(db: AsyncSession, user: User, device_id: str, **kw: Any) -> HTTPException:
    with pytest.raises(HTTPException) as exc:
        await _login(db, user, device_id, **kw)
    # Muvaffaqiyatsiz login audit'i rollback qiladi — prod'da har so'rov yangi sessiya, testda
    # esa sessiya umumiy: obyektni qayta yuklaymiz
    await db.refresh(user)
    return exc.value


async def _audit_count(db: AsyncSession, user: User, action: str) -> int:
    return int(
        (
            await db.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.actor_user_id == user.id, AuditLog.action == action
                )
            )
        ).scalar_one()
    )


async def _notified(db: AsyncSession, user: User, kind: str) -> bool:
    found = (
        await db.execute(
            select(Notification.id)
            .where(
                Notification.data["kind"].astext == kind,
                Notification.data["user_id"].astext == str(user.id),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return found is not None


def _new_id() -> str:
    return f"dev-{uuid4()}"


# ─── A1: dvc cookie ─────────────────────────────────────────


async def test_birinchi_login_httponly_cookie_va_xesh(db: AsyncSession) -> None:
    user = await _student(db)
    device_id = _new_id()
    out, resp = await _login(db, user, device_id)

    token = _dvc(resp)
    header = _dvc_header(resp)
    assert token and "HttpOnly" in header and "Path=/api/v1" in header
    await db.refresh(user)
    assert user.device_id == device_id and out.device_id == device_id
    assert user.device_cookie_hash == dc.token_hash(token)
    assert user.device_info and user.device_info["gpu"] == "Adreno (TM) 642L"


async def test_cookie_togri_device_id_boshqa_otadi_va_yangilanadi(db: AsyncSession) -> None:
    user = await _student(db)
    _, resp = await _login(db, user, _new_id())
    token = _dvc(resp)
    assert token

    fresh_id = _new_id()  # localStorage tozalangan — brauzer yangi ID yaratdi
    out, resp2 = await _login(db, user, fresh_id, cookie=token)
    await db.refresh(user)
    assert user.device_id == fresh_id and out.device_id == fresh_id
    assert _dvc(resp2) == token  # o'sha cookie, muddati yangilandi
    assert user.device_cookie_hash == dc.token_hash(token)


async def test_eski_boglanish_cookie_siz_device_id_bilan_otadi(db: AsyncSession) -> None:
    device_id = _new_id()
    user = await _student(db, device_id=device_id, device_info=dict(ANDROID_INFO))
    assert user.device_cookie_hash is None

    _, resp = await _login(db, user, device_id)
    token = _dvc(resp)
    await db.refresh(user)
    assert token and user.device_cookie_hash == dc.token_hash(token)


async def test_qatiy_cookie_berilgach_kochirilgan_device_id_otmaydi(
    db: AsyncSession, rebind: SetRebind
) -> None:
    user = await _student(db)
    device_id = _new_id()
    await _login(db, user, device_id)

    # Talaba device_id'ni JS orqali o'qib, boshqa brauzerga ko'chirdi (dvc cookie'siz)
    err = await _login_fails(db, user, device_id, ua=UA_WINDOWS, info=WINDOWS_INFO)
    assert err.status_code == 403
    assert err.detail == auth_svc.DEVICE_BLOCKED_DETAIL


async def test_ikkalasi_notogri_tavsif_boshqa_403_va_xabar(
    db: AsyncSession, admin: User, rebind: SetRebind
) -> None:
    await rebind(True, True)
    user = await _student(db)
    await _login(db, user, _new_id())

    other = {**ANDROID_INFO, "model": "Redmi Note 12", "screen": "393x873@2.75"}
    err = await _login_fails(db, user, _new_id(), info=other)
    assert err.status_code == 403 and err.detail == auth_svc.DEVICE_BLOCKED_DETAIL
    assert await _notified(db, user, "device_blocked")
    assert await _audit_count(db, user, auth_svc.REBIND_AUDIT_ACTION) == 0


# ─── A3: avto qayta bog'lash ─────────────────────────────────


async def test_avto_qayta_boglash_yoqiq(db: AsyncSession, admin: User, rebind: SetRebind) -> None:
    await rebind(True)
    user = await _student(db)
    old_id = _new_id()
    await _login(db, user, old_id)
    old_session = (
        await db.execute(select(RefreshToken).where(RefreshToken.user_id == user.id))
    ).scalar_one()

    new_id = _new_id()  # tozalash dasturi: localStorage ham, cookie ham yo'q
    out, resp = await _login(db, user, new_id)
    await db.refresh(user)
    await db.refresh(old_session)
    token = _dvc(resp)
    assert user.device_id == new_id and out.device_id == new_id
    assert token and user.device_cookie_hash == dc.token_hash(token)
    assert old_session.revoked_at is not None  # eski qurilma sessiyasi yopildi
    assert await _audit_count(db, user, auth_svc.REBIND_AUDIT_ACTION) == 1
    assert await _notified(db, user, "device_rebound")
    log = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.actor_user_id == user.id,
                AuditLog.action == auth_svc.REBIND_AUDIT_ACTION,
            )
        )
    ).scalar_one()
    meta = log.metadata_json or {}
    assert meta["old_device_id"] == old_id[:8] and meta["new_device_id"] == new_id[:8]


async def test_avto_qayta_boglash_ochiq_403(db: AsyncSession, rebind: SetRebind) -> None:
    user = await _student(db)
    await _login(db, user, _new_id())
    err = await _login_fails(db, user, _new_id())
    assert err.status_code == 403
    assert await _audit_count(db, user, auth_svc.REBIND_AUDIT_ACTION) == 0


async def test_avto_qayta_boglash_30_kunda_2_marta(db: AsyncSession, rebind: SetRebind) -> None:
    await rebind(True)
    user = await _student(db)
    await _login(db, user, _new_id())
    await _login(db, user, _new_id())  # 1-avto
    await _login(db, user, _new_id())  # 2-avto
    err = await _login_fails(db, user, _new_id())  # 3-urinish
    assert err.status_code == 403
    assert await _audit_count(db, user, auth_svc.REBIND_AUDIT_ACTION) == 2


async def test_avto_qayta_boglash_ios_alohida_sozlama(db: AsyncSession, rebind: SetRebind) -> None:
    await rebind(True, ios=False)
    user = await _student(db)
    await _login(db, user, _new_id(), ua=UA_IPHONE, info=IPHONE_INFO)
    err = await _login_fails(db, user, _new_id(), ua=UA_IPHONE, info=IPHONE_INFO)
    assert err.status_code == 403

    await rebind(True, ios=True)
    await _login(db, user, _new_id(), ua=UA_IPHONE, info=IPHONE_INFO)
    assert await _audit_count(db, user, auth_svc.REBIND_AUDIT_ACTION) == 1


# ─── A4: birinchi bog'lash faqat telefondan ─────────────────


@pytest.mark.parametrize(
    ("ua", "info", "detail"),
    [
        (UA_TELEGRAM, ANDROID_INFO, auth_svc.WEBVIEW_BINDING_DETAIL),
        (UA_WINDOWS, WINDOWS_INFO, auth_svc.DESKTOP_BINDING_DETAIL),
        # DevTools telefon emulyatsiyasi: UA va platforma Android, GPU esa NVIDIA
        (
            UA_ANDROID,
            {**ANDROID_INFO, "gpu": "ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 Direct3D11)"},
            auth_svc.DESKTOP_BINDING_DETAIL,
        ),
    ],
)
async def test_birinchi_boglash_kompyuter_va_webview_rad(
    db: AsyncSession, ua: str, info: dict[str, Any], detail: str
) -> None:
    user = await _student(db)
    err = await _login_fails(db, user, _new_id(), ua=ua, info=info)
    assert err.status_code == 403 and err.detail == detail
    await db.refresh(user)
    assert user.device_id is None and user.device_cookie_hash is None


async def test_allow_desktop_binding_windows_otadi_webview_yoq(db: AsyncSession) -> None:
    user = await _student(db)
    student = (await db.execute(select(Student).where(Student.user_id == user.id))).scalar_one()
    student.allow_desktop_binding = True
    await db.commit()

    err = await _login_fails(db, user, _new_id(), ua=UA_TELEGRAM)
    assert err.detail == auth_svc.WEBVIEW_BINDING_DETAIL

    await _login(db, user, _new_id(), ua=UA_WINDOWS, info=WINDOWS_INFO)
    await db.refresh(user)
    assert user.device_id is not None and user.device_cookie_hash is not None


# ─── Davomat (check-in/out) qurilma tekshiruvi ───────────────


async def test_checkin_cookie_va_user_agent(db: AsyncSession) -> None:
    user = await _student(db)
    _, resp = await _login(db, user, _new_id())
    token = _dvc(resp)
    verify = attendance_svc._verify_bound_device

    # cookie to'g'ri + device_id boshqa (localStorage tozalangan) → o'tadi
    await verify(db, user.id, _new_id(), token, UA_ANDROID)

    with pytest.raises(HTTPException) as exc:  # kompyuterdan
        await verify(db, user.id, user.device_id, token, UA_WINDOWS)
    assert exc.value.status_code == 403
    assert exc.value.detail == auth_svc.DESKTOP_CHECKIN_DETAIL

    with pytest.raises(HTTPException) as exc:  # Telegram ichidan
        await verify(db, user.id, user.device_id, token, UA_TELEGRAM)
    assert exc.value.detail == auth_svc.WEBVIEW_BINDING_DETAIL

    with pytest.raises(HTTPException) as exc:  # ko'chirilgan device_id, cookie yo'q
        await verify(db, user.id, user.device_id, None, UA_ANDROID)
    assert exc.value.detail == "Davomat faqat hisobingiz bog'langan qurilmadan belgilanadi"

    student = (await db.execute(select(Student).where(Student.user_id == user.id))).scalar_one()
    student.allow_desktop_binding = True
    await db.commit()
    await verify(db, user.id, user.device_id, token, UA_WINDOWS)  # admin ruxsati


async def test_checkin_eski_boglanish_device_id_bilan(db: AsyncSession) -> None:
    device_id = _new_id()
    user = await _student(db, device_id=device_id)
    await attendance_svc._verify_bound_device(db, user.id, device_id, None, UA_ANDROID)
    with pytest.raises(HTTPException):
        await attendance_svc._verify_bound_device(db, user.id, _new_id(), None, UA_ANDROID)


# ─── Admin: qurilmani o'chirish, filtr, ruxsat, birlashtirish ─


async def _student_row(db: AsyncSession, user: User) -> Student:
    return (await db.execute(select(Student).where(Student.user_id == user.id))).scalar_one()


async def test_admin_qurilmani_ochirsa_cookie_xeshi_ham_null(
    db: AsyncSession, admin: User
) -> None:
    one, many = await _student(db), await _student(db)
    for u in (one, many):
        await _login(db, u, _new_id())

    await student_svc.reset_device(db, (await _student_row(db, one)).id)
    scope = SimpleNamespace(
        scope="students",
        student_ids=[(await _student_row(db, many)).id],
        faculty_id=None,
        group_id=None,
        dry_run=False,
    )
    res = await student_svc.bulk_reset_devices(db, scope, admin)
    await db.commit()
    assert res["reset"] == 1
    for u in (one, many):
        await db.refresh(u)
        assert u.device_id is None and u.device_cookie_hash is None and u.device_info is None


async def test_kompyuterga_boglanganlar_filtri(db: AsyncSession) -> None:
    tag = uuid4().hex[:8]
    phone = await _student(db, tag=tag)
    await _login(db, phone, _new_id())
    pc = await _student(
        db, tag=tag, device_id=_new_id(), device_info={"platform": "Windows", "webview": False}
    )
    tg = await _student(
        db, tag=tag, device_id=_new_id(), device_info={"platform": "Android", "webview": True}
    )

    found, total = await student_svc.list_students(
        db, 0, 50, search=f"qurilma{tag}", desktop_device=True
    )
    assert total == 2 and {r["user_id"] for r in found} == {pc.id, tg.id}
    found, _ = await student_svc.list_students(
        db, 0, 50, search=f"qurilma{tag}", desktop_device=False
    )
    assert {r["user_id"] for r in found} == {phone.id}


async def test_device_policy_audit(db: AsyncSession, admin: User) -> None:
    user = await _student(db)
    sid = (await _student_row(db, user)).id
    out = await update_student_device_policy(
        sid,
        StudentDevicePolicyUpdate(allow_desktop_binding=True),
        _request(UA_WINDOWS, path=f"/api/v1/students/{sid}/device-policy"),
        db,
        admin,
    )
    assert out.allow_desktop_binding is True
    log = (
        await db.execute(
            select(AuditLog).where(AuditLog.entity_id == sid, AuditLog.action == "update")
        )
    ).scalar_one()
    assert (log.metadata_json or {})["changes"] == [
        {"field": "allow_desktop_binding", "before": False, "after": True}
    ]


async def test_birlashtirish_cookie_xeshini_kochiradi(db: AsyncSession) -> None:
    tag = uuid4().hex[:8]
    primary = await _student(db, tag=tag)
    secondary = await _student(db, tag=tag)
    _, resp = await _login(db, secondary, _new_id())
    token = _dvc(resp)
    assert token

    p_id = (await _student_row(db, primary)).id
    s_id = (await _student_row(db, secondary)).id
    plan = await merge_svc.plan_merge(db, p_id, s_id)
    assert "device" in plan["fills"]
    await merge_svc.merge_students(db, p_id, s_id)
    await db.refresh(primary)
    assert primary.device_cookie_hash == dc.token_hash(token)
