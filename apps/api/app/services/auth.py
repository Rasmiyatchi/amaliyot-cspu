"""Auth business logic — authenticate, login, refresh, logout, qurilma bog'lash.

Qurilma siyosati (talaba): bitta profil = bitta qurilma. Qurilma server bergan HttpOnly `dvc`
cookie (asosiy) va brauzer `device_id`si (eski bog'lanishlar uchun) bo'yicha taniladi — qarang
`services/device_cookie.py`. Boshqa qurilma → 403 + adminlarga xabar; sozlama yoqilgan bo'lsa
xuddi shu telefon tavsifidan tanilib avtomatik qayta bog'lanadi (`same_physical_device`).
Birinchi bog'lash faqat telefondagi oddiy brauzerdan (`binding_block_reason`).
User-Agent va brauzer yuborgan device_info birlashtirilib, o'qiladigan `device_label`
("Android 14 · Chrome 130 · Samsung SM-A546E") va to'liq `device_info` JSON saqlanadi.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response, status
from jose import JWTError
from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.request_meta import client_ip
from app.core.security import (
    TokenType,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_refresh_token,
    verify_password_async,
)
from app.models.email_verification import EmailVerificationCode
from app.models.enums import NotificationType, UserRole
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services import device_cookie
from app.services.access_restriction import raise_if_restricted

# Parallel refresh (bir nechta tab / bir vaqtda 401 olgan so'rovlar) uchun yengillik:
# allaqachon almashtirilgan token shu oraliq ichida yana kelsa — xato o'rniga yangi juftlik.
REFRESH_ROTATION_GRACE = timedelta(seconds=60)

DEVICE_BLOCKED_DETAIL = (
    "Bu profil boshqa qurilmaga bog'langan. Yangi qurilmadan kirish uchun "
    "administratorga murojaat qiling (eski qurilmani o'chirishi kerak)."
)
# Telegram/Instagram ichidagi brauzer alohida xotiraga ega — talaba "boshqa qurilma" ko'rinadi
WEBVIEW_HINT = (
    " Siz ilova ichidagi brauzerdan (masalan, Telegram) kirmoqdasiz — "
    "saytni Chrome yoki Safari'da oching."
)

# Birinchi bog'lash (va avto qayta bog'lash) faqat telefondagi oddiy brauzerdan
DESKTOP_BINDING_DETAIL = (
    "Profilingiz faqat telefoningizga bog'lanadi. Saytni telefoningizdagi Chrome (Android) "
    "yoki Safari (iPhone) brauzerida oching."
)
WEBVIEW_BINDING_DETAIL = (
    "Siz Telegram (yoki boshqa ilova) ichidagi brauzerdasiz. ⋮ menyusidan «Brauzerda ochish»ni "
    "tanlang yoki havolani Chrome/Safari'ga ko'chiring."
)
# Davomat: so'rov kompyuterdan. Android Chrome'ning "Kompyuter versiyasi" rejimi ham Linux UA
# yuboradi — telefondagi talaba uchun maslahat qo'shilgan.
DESKTOP_CHECKIN_DETAIL = (
    "Davomat faqat telefondan belgilanadi. Saytni telefoningizdagi Chrome (Android) yoki "
    "Safari (iPhone) brauzerida oching. Telefondan kirgan bo'lsangiz — brauzer menyusida "
    "«Kompyuter versiyasi» (Desktop site) belgisini olib tashlang."
)
BindingBlockReason = Literal["webview", "desktop"]
BINDING_BLOCK_DETAIL: dict[BindingBlockReason, str] = {
    "desktop": DESKTOP_BINDING_DETAIL,
    "webview": WEBVIEW_BINDING_DETAIL,
}
CHECKIN_BLOCK_DETAIL: dict[BindingBlockReason, str] = {
    "desktop": DESKTOP_CHECKIN_DETAIL,
    "webview": WEBVIEW_BINDING_DETAIL,
}

# Brute-force himoyasi (jarayon ichida; ko'p worker bo'lsa har biri alohida hisoblaydi)
LOGIN_FAIL_WINDOW = timedelta(minutes=15)
LOGIN_MAX_FAILS_PER_USER = settings.LOGIN_MAX_FAILS_PER_USER
LOGIN_MAX_FAILS_PER_IP = settings.LOGIN_MAX_FAILS_PER_IP
_failed_attempts: dict[str, deque[datetime]] = defaultdict(deque)


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    return request.headers.get("user-agent"), client_ip(request)


# ─── User-Agent tahlili ───────────────────────────────────

_WINDOWS_VERSIONS = {
    "10.0": "10/11",
    "6.3": "8.1",
    "6.2": "8",
    "6.1": "7",
    "6.0": "Vista",
    "5.1": "XP",
}

_BROWSER_PATTERNS: tuple[tuple[str, str], ...] = (
    ("Edge", r"Edg[A-Za-z]*/(\d+(?:\.\d+)?)"),
    ("Opera", r"OPR/(\d+(?:\.\d+)?)"),
    ("Samsung Internet", r"SamsungBrowser/(\d+(?:\.\d+)?)"),
    ("Yandex", r"YaBrowser/(\d+(?:\.\d+)?)"),
    ("UC Browser", r"UCBrowser/(\d+(?:\.\d+)?)"),
    ("Mi Browser", r"MiuiBrowser/(\d+(?:\.\d+)?)"),
    ("Huawei Browser", r"HuaweiBrowser/(\d+(?:\.\d+)?)"),
    ("Firefox", r"(?:FxiOS|Firefox)/(\d+(?:\.\d+)?)"),
    ("Chrome", r"(?:CriOS|Chrome)/(\d+(?:\.\d+)?)"),
    ("Safari", r"Version/(\d+(?:\.\d+)?)[^)]*Safari/"),
)


def parse_user_agent(ua: str | None) -> dict[str, Any]:
    """User-Agent satridan OS, versiya, brauzer, model va qurilma turini ajratadi."""
    out: dict[str, Any] = {
        "os": None,
        "os_version": None,
        "browser": None,
        "browser_version": None,
        "model": None,
        "device_type": None,
        "webview": False,
    }
    if not ua:
        return out
    s = ua

    # ── OS ──
    if re.search(r"iPhone|iPad|iPod", s):
        out["os"] = "iOS"
        m = re.search(r"OS (\d+)[._](\d+)(?:[._](\d+))?", s)
        if m:
            out["os_version"] = ".".join(p for p in m.groups() if p)
        out["model"] = "iPad" if "iPad" in s else "iPhone"
        out["device_type"] = "tablet" if "iPad" in s else "mobile"
    elif "Android" in s:
        out["os"] = "Android"
        m = re.search(r"Android (\d+(?:\.\d+)*)", s)
        if m:
            out["os_version"] = m.group(1)
        # "(Linux; Android 14; SM-A546E Build/UP1A...)" yoki qisqartirilgan UA
        # "(Linux; Android 10; K)" — "K" model emas
        mm = re.search(r"Android [^;)]+;\s*([^;)]+?)(?:\s+Build/|\))", s)
        if mm:
            model = mm.group(1).strip()
            if model and model.lower() not in {"k", "mobile", "tablet", "wv"}:
                out["model"] = model
        out["device_type"] = "mobile" if "Mobile" in s else "tablet"
    elif "Windows" in s:
        out["os"] = "Windows"
        m = re.search(r"Windows NT (\d+\.\d+)", s)
        if m:
            out["os_version"] = _WINDOWS_VERSIONS.get(m.group(1), m.group(1))
        out["device_type"] = "desktop"
    elif "CrOS" in s:
        out["os"] = "ChromeOS"
        out["device_type"] = "desktop"
    elif "Mac OS X" in s or "Macintosh" in s:
        out["os"] = "macOS"
        m = re.search(r"Mac OS X (\d+[._]\d+(?:[._]\d+)?)", s)
        if m:
            out["os_version"] = m.group(1).replace("_", ".")
        out["device_type"] = "desktop"
    elif "Linux" in s:
        out["os"] = "Linux"
        out["device_type"] = "desktop"

    # ── Brauzer ──
    for name, pattern in _BROWSER_PATTERNS:
        m = re.search(pattern, s)
        if m:
            out["browser"] = name
            out["browser_version"] = m.group(1).split(".")[0]
            break
    if out["browser"] is None and "Safari/" in s and out["os"] == "iOS":
        out["browser"] = "Safari"
    if out["browser"] is None and "Telegram" in s:
        out["browser"] = "Telegram"
    if "; wv" in s or " wv)" in s or "Telegram" in s:
        out["webview"] = True
    # iOS: WKWebView (Telegram/Instagram ichidagi brauzer) UA'da "Safari/" bo'lmaydi
    if out["os"] == "iOS" and "Safari/" not in s and not re.search(r"(CriOS|FxiOS|EdgiOS)/", s):
        out["webview"] = True
    return out


def _clean(v: Any, limit: int = 128) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:limit] or None


def build_device_info(
    client: dict[str, Any] | None, ua: str | None, ip: str | None
) -> dict[str, Any]:
    """Brauzer yuborgan ma'lumot + server UA tahlili → yagona flat dict."""
    parsed = parse_user_agent(ua)
    client = client or {}

    platform = _clean(client.get("platform")) or parsed["os"]
    # Brauzer yuborgan versiya (userAgentData high-entropy) aniqroq — "14.0.0" → "14"
    platform_version = _clean(client.get("platform_version")) or parsed["os_version"]
    if platform_version:
        platform_version = re.sub(r"(\.0)+$", "", platform_version)

    model = _clean(client.get("model"))
    if model and model.lower() in {"k", "mobile", "tablet"}:
        model = None
    model = model or parsed["model"]

    browser = parsed["browser"] or _clean(client.get("browser"), 64)
    browser_version = parsed["browser_version"] or _clean(client.get("browser_version"), 32)
    if browser_version:
        browser_version = browser_version.split(".")[0]

    return {
        "platform": platform,
        "platform_version": platform_version,
        "model": model,
        "brand": _clean(client.get("brand"), 64),
        "browser": browser,
        "browser_version": browser_version,
        "device_type": parsed["device_type"],
        "webview": bool(parsed["webview"]),
        "screen": _clean(client.get("screen"), 32),
        "timezone": _clean(client.get("timezone"), 64),
        "language": _clean(client.get("language"), 32),
        "touch": client.get("touch") if isinstance(client.get("touch"), bool) else None,
        # WebGL renderer — kompyuter GPU'si (NVIDIA/Intel/...) birinchi bog'lashni rad etadi
        "gpu": _clean(client.get("gpu"), 128),
        # navigator.storage.persisted(): brauzer saytning xotirasini o'chirmaslikka va'da berganmi
        "persisted": (
            client.get("persisted") if isinstance(client.get("persisted"), bool) else None
        ),
        "user_agent": (ua or _clean(client.get("user_agent"), 512) or "")[:512] or None,
        "ip": ip,
    }


def build_device_label(info: dict[str, Any]) -> str | None:
    """'Android 14 · Chrome 130 · Samsung SM-A546E' ko'rinishidagi qisqa tavsif."""
    parts: list[str] = []
    if info.get("platform"):
        parts.append(
            f"{info['platform']} {info['platform_version']}".strip()
            if info.get("platform_version")
            else str(info["platform"])
        )
    if info.get("browser"):
        parts.append(
            f"{info['browser']} {info['browser_version']}".strip()
            if info.get("browser_version")
            else str(info["browser"])
        )
    if info.get("model"):
        brand = info.get("brand")
        model = str(info["model"])
        if (
            brand
            and brand.lower() not in model.lower()
            and brand.lower()
            not in {
                "chromium",
                "google chrome",
                "chrome",
                "microsoft edge",
                "opera",
                "yandex",
            }
        ):
            model = f"{brand} {model}"
        parts.append(model)
    label = " · ".join(parts)
    return label[:255] or None


# ─── Qurilma bog'lash ────────────────────────────────────

DEVICE_ALERT_COOLDOWN = timedelta(minutes=15)

# A4: birinchi bog'lash faqat telefondagi oddiy brauzerdan
DESKTOP_PLATFORMS = frozenset({"Windows", "macOS", "Linux", "ChromeOS"})
DESKTOP_GPU = re.compile(r"nvidia|geforce|radeon|\bamd\b|intel|swiftshader|llvmpipe", re.I)

# A3: xuddi shu telefon tanilsa avtomatik qayta bog'lash (faqat login'da)
REBIND_FIELDS = ("platform", "model", "browser", "screen", "timezone")
REBIND_LIMIT_30D = 2
REBIND_WINDOW = timedelta(days=30)
REBIND_AUDIT_ACTION = "device_rebind_auto"


def binding_block_reason(info: dict[str, Any]) -> BindingBlockReason | None:
    """Qurilma tavsifi (`build_device_info`) bo'yicha bog'lashga to'siq.

    `webview` — Telegram/Instagram ichidagi brauzer (alohida xotira, tez yo'qoladi);
    `desktop` — kompyuter platformasi yoki kompyuter/virtual GPU (DevTools'da telefon
    emulyatsiyasi platformani yashiradi, lekin WebGL renderer haqiqiy GPU'ni ko'rsatadi).
    """
    if info.get("webview"):
        return "webview"
    if info.get("platform") in DESKTOP_PLATFORMS:
        return "desktop"
    gpu = info.get("gpu")
    if isinstance(gpu, str) and DESKTOP_GPU.search(gpu):
        return "desktop"
    return None


def checkin_block_reason(
    user_agent: str | None, bound_info: dict[str, Any] | None
) -> BindingBlockReason | None:
    """Davomat so'rovi kompyuter yoki ilova ichidagi brauzerdanmi (faqat server UA tahlili).

    iPad Safari standart holatda "Macintosh" UA yuboradi — qurilma iOS sifatida bog'langan
    bo'lsa, macOS UA kompyuter hisoblanmaydi.
    """
    parsed = parse_user_agent(user_agent)
    if parsed["webview"]:
        return "webview"
    os_name = parsed["os"]
    if os_name in DESKTOP_PLATFORMS:
        if os_name == "macOS" and (bound_info or {}).get("platform") == "iOS":
            return None
        return "desktop"
    return None


def _major_version(value: Any) -> int | None:
    m = re.match(r"\s*(\d+)", str(value)) if value is not None else None
    return int(m.group(1)) if m else None


def same_physical_device(bound: dict[str, Any], now: dict[str, Any], *, allow_ios: bool) -> bool:
    """Bog'langan va hozirgi tavsif aynan bitta telefonnikimi (identifikatorlar yo'qolgan holat).

    - ikkalasi ham webview emas; platforma faqat Android yoki iOS (iOS — `allow_ios` bilan);
    - REBIND_FIELDS ikkalasida bo'sh emas va aynan teng (iOS'da `model` doim "iPhone" —
      solishtirilmaydi); brauzer versiyasi solishtirilmaydi (yangilanadi);
    - OS versiyasi (major) kamaymagan (yangilanish bo'lishi mumkin, orqaga qaytish — yo'q).
    """
    if bound.get("webview") or now.get("webview"):
        return False
    platform = now.get("platform")
    if platform not in ("Android", "iOS") or bound.get("platform") != platform:
        return False
    if platform == "iOS" and not allow_ios:
        return False
    fields = (
        REBIND_FIELDS if platform == "Android" else tuple(f for f in REBIND_FIELDS if f != "model")
    )
    for field in fields:
        old, new = bound.get(field), now.get(field)
        if not old or not new or old != new:
            return False
    old_v = _major_version(bound.get("platform_version"))
    new_v = _major_version(now.get("platform_version"))
    return old_v is not None and new_v is not None and new_v >= old_v


async def _device_alert_recipients(db: AsyncSession, user: User) -> list[Any]:
    """Super adminlar + talaba fakultetining admini (yoki fakultetga biriktirilmagan admin)."""
    from app.models.academic import Direction, Group
    from app.models.student import Student

    student_faculty = (
        await db.execute(
            select(Direction.faculty_id)
            .select_from(Student)
            .join(Group, Group.id == Student.group_id)
            .join(Direction, Direction.id == Group.direction_id)
            .where(Student.user_id == user.id)
        )
    ).scalar_one_or_none()
    admin_scope: ColumnElement[bool] = User.faculty_id.is_(None)
    if student_faculty is not None:
        admin_scope = or_(admin_scope, User.faculty_id == student_faculty)
    rows = await db.execute(
        select(User.id).where(
            User.is_active.is_(True),
            or_(
                User.role == UserRole.SUPER_ADMIN,
                and_(User.role == UserRole.ADMIN, admin_scope),
            ),
        )
    )
    return list(rows.scalars().all())


async def _recent_device_alert_exists(
    db: AsyncSession, user: User, kind: str = "device_blocked"
) -> bool:
    """Bir talaba qayta-qayta urinsa adminlar xabarga ko'milib ketmasin (15 daqiqada bir marta)."""
    from app.models.notification import Notification

    since = datetime.now(UTC) - DEVICE_ALERT_COOLDOWN
    found = (
        await db.execute(
            select(Notification.id)
            .where(
                Notification.type == NotificationType.GENERIC,
                Notification.created_at >= since,
                Notification.data["kind"].astext == kind,
                Notification.data["user_id"].astext == str(user.id),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return found is not None


async def allows_desktop_binding(db: AsyncSession, user_id: Any) -> bool:
    """`students.allow_desktop_binding` — admin talabaga kompyuterni ruxsat berganmi."""
    from app.models.student import Student

    flag = (
        await db.execute(select(Student.allow_desktop_binding).where(Student.user_id == user_id))
    ).scalar_one_or_none()
    return bool(flag)


async def _binding_block(
    db: AsyncSession, user: User, info: dict[str, Any]
) -> BindingBlockReason | None:
    """A4 + admin istisnosi: `allow_desktop_binding` faqat `desktop` sababini bekor qiladi."""
    reason = binding_block_reason(info)
    if reason == "desktop" and await allows_desktop_binding(db, user.id):
        return None
    return reason


def _assign_new_device(
    user: User,
    device_id: str,
    info: dict[str, Any],
    label: str | None,
    ua: str | None,
    now: datetime,
) -> str:
    """Foydalanuvchini yangi qurilmaga bog'laydi; yangi `dvc` token qaytaradi (cookie uchun)."""
    token = device_cookie.new_device_token()
    user.device_id = device_id
    user.device_cookie_hash = device_cookie.token_hash(token)
    user.device_label = label or (ua or "")[:255] or None
    user.device_info = {**info, "bound_at": now.isoformat()}
    user.device_bound_at = now
    return token


async def _auto_rebind_settings(db: AsyncSession) -> tuple[bool, bool]:
    from app.models.system_settings import SystemSettings

    row = (
        await db.execute(
            select(
                SystemSettings.device_auto_rebind_enabled,
                SystemSettings.device_auto_rebind_ios,
            ).limit(1)
        )
    ).first()
    if row is None:
        return False, False
    return bool(row[0]), bool(row[1])


async def _recent_auto_rebinds(db: AsyncSession, user: User) -> int:
    from app.models.audit_log import AuditLog

    since = datetime.now(UTC) - REBIND_WINDOW
    count = (
        await db.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.actor_user_id == user.id,
                AuditLog.action == REBIND_AUDIT_ACTION,
                AuditLog.created_at >= since,
            )
        )
    ).scalar_one()
    return int(count or 0)


async def _try_auto_rebind(
    db: AsyncSession,
    user: User,
    device_id: str,
    info: dict[str, Any],
    label: str | None,
    request: Request,
    response: Response,
) -> bool:
    """A3: identifikatorlar mos kelmadi, lekin tavsif xuddi shu telefonniki — qayta bog'lash.

    Shartlar: sozlama yoqiq (iOS — alohida sozlama), `same_physical_device`, A4 to'sig'i yo'q,
    oxirgi 30 kunda avto qayta bog'lash 2 martadan kam. O'tsa: yangi `device_id` + `dvc`,
    eski qurilma sessiyalari yopiladi, audit va adminlarga ma'lumot xabari. Commit qiladi.
    """
    enabled, allow_ios = await _auto_rebind_settings(db)
    if not enabled:
        return False
    if not same_physical_device(dict(user.device_info or {}), info, allow_ios=allow_ios):
        return False
    if await _binding_block(db, user, info) is not None:
        return False
    if await _recent_auto_rebinds(db, user) >= REBIND_LIMIT_30D:
        return False

    from app.models.student import Student
    from app.services import audit_log as audit
    from app.services import notification as notification_svc

    ua, ip = _client_meta(request)
    now = datetime.now(UTC)
    old_device_id = user.device_id or ""
    old_label = user.device_label
    token = _assign_new_device(user, device_id, info, label, ua, now)
    # Eski qurilmadagi sessiyalar yopiladi (admin "qurilmani o'chirish" kabi); yangi sessiya
    # login oxirida beriladi
    await revoke_all_refresh_tokens(db, user.id)

    student_id = (
        await db.execute(select(Student.id).where(Student.user_id == user.id))
    ).scalar_one_or_none()
    await audit.log(
        db,
        actor=user,
        action=REBIND_AUDIT_ACTION,
        entity_type="student",
        entity_id=student_id or user.id,
        summary=f"Qurilma avtomatik qayta bog'landi (xuddi shu telefon): {user.username}",
        metadata={
            "old_device_id": old_device_id[:8] or None,
            "new_device_id": device_id[:8],
            "label": user.device_label,
            "previous_label": old_label,
            "ip": ip,
        },
        request=request,
    )

    admin_ids = await _device_alert_recipients(db, user)
    if admin_ids and not await _recent_device_alert_exists(db, user, "device_rebound"):
        await notification_svc.create_bulk(
            db,
            user_ids=list(admin_ids),
            type=NotificationType.GENERIC,
            title="Qurilma avtomatik qayta bog'landi",
            body=(
                f"{user.full_name} ({user.username}) qurilmasi avtomatik qayta bog'landi — "
                f"xuddi shu telefon: {user.device_label or '—'}. Hech narsa qilish shart emas; "
                f"shubhali bo'lsa, talaba kartasida qurilmani o'chiring."
            ),
            data={
                "kind": "device_rebound",
                "user_id": str(user.id),
                "username": user.username,
                "device": user.device_label,
                "ip": ip,
            },
        )
    await db.commit()
    device_cookie.set_device_cookie(response, token)
    return True


async def enforce_device_binding(
    db: AsyncSession,
    user: User,
    device_id: str | None,
    request: Request,
    response: Response,
    device_info: dict[str, Any] | None = None,
) -> None:
    """Talaba uchun bitta-qurilma siyosati (login'da).

    1. Bog'lanmagan → A4 (faqat telefondagi oddiy brauzer; admin ruxsati bilan kompyuter) →
       `device_id` + yangi `dvc` cookie (xeshi bazada) + tavsif yoziladi.
    2. Bog'langan qurilma (`device_cookie.device_matches`) → o'tadi:
       cookie mos, `device_id` boshqa (localStorage tozalangan) → `device_id` yangilanadi;
       cookie hali berilmagan eski bog'lanish → yangi cookie; har holda muddati yangilanadi.
    3. Mos kelmadi → A3 avto qayta bog'lash (sozlama bilan) → bo'lmasa adminlarga xabar + 403.

    Faqat talaba rolga tegishli. device_id berilmasa — 400.
    """
    if user.role != UserRole.STUDENT:
        return
    if not device_id or len(device_id) < 8:
        # Veb-ilova har doim yuboradi; yo'q bo'lsa — curl/Postman orqali qoidani chetlab o'tishga
        # urinish yoki juda eski sahifa. Bog'lanmasdan kirishga ruxsat berilmaydi.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Qurilma aniqlanmadi. Sahifani yangilab, qayta urinib ko'ring.",
        )

    ua, ip = _client_meta(request)
    info = build_device_info(device_info, ua, ip)
    label = build_device_label(info)
    now = datetime.now(UTC)
    cookie = device_cookie.read_device_cookie(request)

    if user.device_id is None:
        reason = await _binding_block(db, user, info)
        if reason is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=BINDING_BLOCK_DETAIL[reason]
            )
        token = _assign_new_device(user, device_id, info, label, ua, now)
        await db.commit()
        device_cookie.set_device_cookie(response, token)
        return

    if device_cookie.device_matches(user, cookie, device_id):
        if cookie is not None and device_cookie.cookie_matches(user, cookie):
            token = cookie
        else:
            # Cookie hali berilmagan eski bog'lanish (device_id bo'yicha tanildi)
            token = device_cookie.new_device_token()
            user.device_cookie_hash = device_cookie.token_hash(token)
        if user.device_id != device_id:
            # localStorage tozalangan — brauzer yangi ID yaratgan; login javobida qaytariladi
            user.device_id = device_id
        # Shu qurilma — oldingi ma'lumot ustiga faqat yangi (bo'sh bo'lmagan) qiymatlar yoziladi,
        # brauzer bu safar device_info yubormasa ham brand/ekran/vaqt zonasi yo'qolmaydi.
        previous = dict(user.device_info or {})
        merged = {**previous, **{k: v for k, v in info.items() if v is not None}}
        merged["bound_at"] = previous.get("bound_at") or (
            user.device_bound_at.isoformat() if user.device_bound_at else now.isoformat()
        )
        merged["last_seen_at"] = now.isoformat()
        user.device_info = merged
        new_label = build_device_label(merged) or user.device_label
        if new_label != user.device_label:
            user.device_label = new_label
        await db.commit()
        device_cookie.set_device_cookie(response, token)
        return

    if await _try_auto_rebind(db, user, device_id, info, label, request, response):
        return

    # Boshqa qurilma — adminlarga xabar + blok
    from app.services import notification as notification_svc

    admin_ids = await _device_alert_recipients(db, user)
    if admin_ids and not await _recent_device_alert_exists(db, user):
        await notification_svc.create_bulk(
            db,
            user_ids=list(admin_ids),
            type=NotificationType.GENERIC,
            title="Boshqa qurilmadan kirishga urinish",
            body=(
                f"{user.full_name} ({user.username}) boshqa qurilmadan kirishga urindi: "
                f"{label or 'noma`lum qurilma'}. Bog'langan qurilma: "
                f"{user.device_label or '—'}. Yangi qurilmaga ruxsat berish uchun talaba "
                f"kartasida eski qurilmani o'chiring."
            ),
            data={
                "kind": "device_blocked",
                "user_id": str(user.id),
                "username": user.username,
                "attempted_device": label,
                "attempted_user_agent": ua,
                "attempted_ip": ip,
                "bound_device": user.device_label,
            },
        )
        await db.commit()

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=DEVICE_BLOCKED_DETAIL + (WEBVIEW_HINT if info.get("webview") else ""),
    )


# ─── Login ───────────────────────────────────────────────


def _prune(key: str, now: datetime) -> deque[datetime]:
    q = _failed_attempts[key]
    while q and now - q[0] > LOGIN_FAIL_WINDOW:
        q.popleft()
    if not q:
        _failed_attempts.pop(key, None)
        return deque()
    return q


def _check_rate_limit(username: str, ip: str | None) -> None:
    now = datetime.now(UTC)
    user_q = _prune(f"u:{username.lower()}", now)
    ip_q = _prune(f"ip:{ip}", now) if ip else deque()
    blocked_q = None
    if len(user_q) >= LOGIN_MAX_FAILS_PER_USER:
        blocked_q = user_q
    elif ip and len(ip_q) >= LOGIN_MAX_FAILS_PER_IP:
        blocked_q = ip_q
    if blocked_q:
        retry_in = LOGIN_FAIL_WINDOW - (now - blocked_q[0])
        minutes = max(1, int(retry_in.total_seconds() // 60) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Juda ko'p urinish. {minutes} daqiqadan keyin qayta urinib ko'ring",
            headers={"Retry-After": str(int(retry_in.total_seconds()) + 1)},
        )


def _record_failure(username: str, ip: str | None) -> None:
    now = datetime.now(UTC)
    _failed_attempts[f"u:{username.lower()}"].append(now)
    if ip:
        _failed_attempts[f"ip:{ip}"].append(now)


def _clear_failures(username: str) -> None:
    _failed_attempts.pop(f"u:{username.lower()}", None)


async def _find_user_by_username(db: AsyncSession, username: str) -> User | None:
    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is not None:
        return user
    # Katta-kichik harf farqi bilan yozilgan login (admin/supervizor uchun qulaylik)
    return (
        await db.execute(select(User).where(func.lower(User.username) == username.lower()).limit(1))
    ).scalar_one_or_none()


async def authenticate(
    db: AsyncSession, username: str, password: str, request: Request | None = None
) -> User:
    """Login + parolni tekshiradi. Xatolar aniq ajratiladi:

    401 "Bunday login topilmadi" · 401 "Parol noto'g'ri" · 403 "Hisob bloklangan" ·
    429 "Juda ko'p urinish". Muvaffaqiyatda urinishlar hisobi tozalanadi.
    """
    username = username.strip()
    _ip = _client_meta(request)[1] if request else None
    _check_rate_limit(username, _ip)

    user = await _find_user_by_username(db, username)
    if not user:
        _record_failure(username, _ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bunday login topilmadi",
        )

    password_ok = await verify_password_async(password, user.password_hash)
    if not password_ok:
        # Vaqtinchalik parol tekshiruvi (TZ item 5: bir martalik, 15 daqiqa amal qiladi)
        now = datetime.now(UTC)
        if (
            user.temp_password_hash
            and not user.temp_password_used
            and user.temp_password_expires_at
            and user.temp_password_expires_at > now
            and await verify_password_async(password, user.temp_password_hash)
        ):
            password_ok = True
            # Bir martalik: darhol bekor qilish
            user.temp_password_used = True
            user.temp_password_hash = None
            user.must_change_password = True
            user.password_reset_required = True
            await db.commit()

    if not password_ok:
        _record_failure(username, _ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Parol noto'g'ri",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hisob bloklangan. Admin bilan bog'laning.",
        )
    # Parol to'g'ri, lekin super admin kirishni vaqtincha to'xtatgan — login sahifasi
    # "texnik ishlar" yoki "kirish cheklangan" ekranini ko'rsatadi (423)
    await raise_if_restricted(db, user)
    _clear_failures(username)
    return user


async def must_change_password_now(db: AsyncSession, user: User) -> bool:
    """Foydalanuvchi hozir parolni almashtirishga majburmi.

    `users.must_change_password` bayrog'i saqlanadi, lekin talaba/supervizor uchun u faqat
    tizim sozlamasi (force_password_change_*) yoqilgan bo'lsa amal qiladi. Adminlar uchun va
    vaqtinchalik parol bilan kirganlar uchun (password_reset_required) — doim.
    """
    if not user.must_change_password:
        return False
    if getattr(user, "password_reset_required", False):
        return True
    if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        return True
    from app.models.system_settings import SystemSettings

    col = (
        SystemSettings.force_password_change_students
        if user.role == UserRole.STUDENT
        else SystemSettings.force_password_change_supervisors
    )
    flag = (await db.execute(select(col).limit(1))).scalar_one_or_none()
    return bool(flag)


async def issue_tokens_for(db: AsyncSession, user: User, request: Request) -> tuple[str, str, int]:
    """Yangi access + refresh yaratib, refresh'ni DB'ga yozadi.

    `(access_token, refresh_token, access_ttl_seconds)` qaytaradi.
    """
    session_id = uuid4()
    access_token, _ = create_access_token(user.id, user.role.value, session_id=session_id)
    refresh_token, _jti, expires_at = create_refresh_token(user.id)

    ua, ip = _client_meta(request)
    now = datetime.now(UTC)
    db.add(
        RefreshToken(
            user_id=user.id,
            session_id=session_id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=expires_at,
            last_used_at=now,
            user_agent=(ua or "")[:500] or None,
            ip_address=(ip or "")[:45] or None,
        )
    )
    user.last_login_at = now
    await db.commit()

    return access_token, refresh_token, settings.JWT_ACCESS_TTL_MIN * 60


async def refresh_tokens(
    db: AsyncSession, refresh_token: str, request: Request
) -> tuple[str, str, int]:
    """Refresh'ni tekshirib, yangi juftlik beradi. Rotation: eskisi bekor qilinadi.

    Grace: eskisi hozirgina (REFRESH_ROTATION_GRACE ichida) almashtirilgan bo'lsa — bu
    parallel so'rov/tab; xato o'rniga yana yangi juftlik beriladi (foydalanuvchi chiqib ketmaydi).
    """
    unauth = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Refresh token yaroqsiz",
    )

    try:
        decode_token(refresh_token, expected_type=TokenType.REFRESH)
    except JWTError as e:
        raise unauth from e

    token_hash = hash_refresh_token(refresh_token)
    db_token = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()

    now = datetime.now(UTC)
    if not db_token or db_token.expires_at <= now:
        raise unauth
    if db_token.revoked_at is not None:
        recently_rotated = (
            db_token.replaced_by_id is not None
            and now - db_token.revoked_at <= REFRESH_ROTATION_GRACE
        )
        if not recently_rotated:
            raise unauth

    user = await db.get(User, db_token.user_id)
    if not user or not user.is_active:
        raise unauth

    # Sessiya identifikatori rotation davomida saqlanadi (eski tokenlarda None bo'lsa —
    # yangi sessiya yaratiladi, lekin keyingi refreshlarda barqaror qoladi).
    session_id = db_token.session_id or uuid4()

    # Yangi juftlik
    new_access, _ = create_access_token(user.id, user.role.value, session_id=session_id)
    new_refresh, _jti, new_expires_at = create_refresh_token(user.id)

    ua, ip = _client_meta(request)
    new_row = RefreshToken(
        user_id=user.id,
        session_id=session_id,
        token_hash=hash_refresh_token(new_refresh),
        expires_at=new_expires_at,
        last_used_at=now,
        user_agent=(ua or "")[:500] or None,
        ip_address=(ip or "")[:45] or None,
    )
    db.add(new_row)
    await db.flush()  # new_row.id uchun

    # Eskisini bekor qilish va rotation chain (grace holatida allaqachon bekor qilingan)
    if db_token.revoked_at is None:
        db_token.revoked_at = now
        db_token.replaced_by_id = new_row.id

    await db.commit()
    return new_access, new_refresh, settings.JWT_ACCESS_TTL_MIN * 60


async def logout(db: AsyncSession, refresh_token: str | None) -> None:
    """Refresh token'ni DB da bekor qilinadi. Token bo'lmasa — jim o'tadi."""
    if not refresh_token:
        return

    token_hash = hash_refresh_token(refresh_token)
    db_token = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()

    if db_token and db_token.revoked_at is None:
        db_token.revoked_at = datetime.now(UTC)
        await db.commit()


async def revoke_all_refresh_tokens(
    db: AsyncSession, user_id: Any, *, keep_token: str | None = None, commit: bool = False
) -> int:
    """Foydalanuvchining barcha aktiv sessiyalarini yopadi (parol/qurilma o'zgarganda).

    `keep_token` — joriy brauzerning refresh cookie'si; u saqlanadi (foydalanuvchi
    parolni o'zgartirgach o'zi chiqib ketmasin).
    """
    stmt = (
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    if keep_token:
        stmt = stmt.where(RefreshToken.token_hash != hash_refresh_token(keep_token))
    result = await db.execute(stmt)
    if commit:
        await db.commit()
    return int(getattr(result, "rowcount", 0) or 0)


# ─── Sessiyalar (faol qurilmalar) boshqaruvi — TZ item 11 ──────


async def session_is_active(db: AsyncSession, user_id: UUID, session_id: UUID) -> bool:
    """Shu sessiyada bekor qilinmagan, muddati o'tmagan refresh token bormi.

    get_current_user shu orqali: sessiya bekor qilinsa, access token ham rad etiladi.
    """
    now = datetime.now(UTC)
    found = (
        await db.execute(
            select(RefreshToken.id)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.session_id == session_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return found is not None


async def list_sessions(
    db: AsyncSession, user_id: UUID, current_token: str | None
) -> list[dict[str, Any]]:
    """Foydalanuvchining faol sessiyalari — har sessiya bo'yicha eng so'nggi yozuv."""
    now = datetime.now(UTC)
    rows = (
        (
            await db.execute(
                select(RefreshToken)
                .where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.session_id.is_not(None),
                    RefreshToken.revoked_at.is_(None),
                    RefreshToken.expires_at > now,
                )
                .order_by(RefreshToken.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    current_hash = hash_refresh_token(current_token) if current_token else None
    by_session: dict[UUID, dict[str, Any]] = {}
    for r in rows:
        sid = r.session_id
        if sid is None:
            continue
        is_current = current_hash is not None and r.token_hash == current_hash
        lu = r.last_used_at or r.created_at
        existing = by_session.get(sid)
        if existing is None:
            # created_at DESC bo'yicha birinchisi — eng so'nggi yozuv
            by_session[sid] = {
                "session_id": sid,
                "user_agent": r.user_agent,
                "ip_address": r.ip_address,
                "created_at": r.created_at,
                "last_used_at": lu,
                "is_current": is_current,
            }
        else:
            if is_current:
                existing["is_current"] = True
            if lu > existing["last_used_at"]:
                existing["last_used_at"] = lu
    return list(by_session.values())


async def session_id_for_token(db: AsyncSession, token: str | None) -> UUID | None:
    """Refresh cookie bo'yicha joriy sessiya id'sini qaytaradi."""
    if not token:
        return None
    return (
        await db.execute(
            select(RefreshToken.session_id).where(
                RefreshToken.token_hash == hash_refresh_token(token)
            )
        )
    ).scalar_one_or_none()


async def revoke_session(db: AsyncSession, user_id: UUID, session_id: UUID) -> int:
    """Shu sessiyaning barcha refresh tokenlarini bekor qiladi (access ham rad etiladi)."""
    result = await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.session_id == session_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    await db.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def revoke_other_sessions(
    db: AsyncSession, user_id: UUID, keep_session_id: UUID | None
) -> int:
    """Joriy sessiyadan boshqa barcha sessiyalarni bekor qiladi."""
    stmt = update(RefreshToken).where(
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
    )
    if keep_session_id is not None:
        stmt = stmt.where(RefreshToken.session_id != keep_session_id)
    result = await db.execute(stmt.values(revoked_at=datetime.now(UTC)))
    await db.commit()
    return int(getattr(result, "rowcount", 0) or 0)


# ─── Email tasdiqlash va Parol tiklash — TZ ─────────────────

EMAIL_REGEX = re.compile(r"^[\w\.-]+@([\w-]+\.)+[\w-]{2,}$")
EMAIL_TAKEN_DETAIL = "Ushbu email manzili boshqa foydalanuvchi profiliga biriktirilgan"


async def _other_email_holders(db: AsyncSession, user: User, email: str) -> list[User]:
    """Shu emailni (katta-kichik harfsiz) ushlab turgan BOSHQA foydalanuvchilar."""
    rows = await db.execute(
        select(User).where(func.lower(User.email) == email, User.id != user.id)
    )
    return list(rows.scalars().all())


def _blocks_email(holder: User) -> bool:
    """Bu hisobdagi email bo'shatilmaydi: tasdiqlangan, yoki talaba emas (admin/supervizor
    emailini admin kiritgan). Faqat TASDIQLANMAGAN talaba emaili egasi tasdiqlaganda
    bo'shatiladi — aks holda kimdir boshqaning emailini yozib qo'yib, uni "egallab" olardi."""
    return holder.is_email_verified or holder.role != UserRole.STUDENT


async def send_email_verification_code(
    db: AsyncSession, user: User, email: str
) -> dict[str, Any]:
    """Email manzilini tasdiqlash uchun 6-xonali kod yuborish (TZ item 3)."""
    email = email.strip().lower()
    if not EMAIL_REGEX.match(email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Email manzili formati noto'g'ri",
        )

    # Bitta emailni bir nechta akkauntga bog'lash taqiqlanadi (tasdiqlanmagan talaba emaili
    # bundan mustasno — u egasi tasdiqlaganda bo'shatiladi, qarang verify_email_code)
    if any(_blocks_email(h) for h in await _other_email_holders(db, user, email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN_DETAIL)

    now = datetime.now(UTC)
    # Qayta yuborish cooldown (60 soniya)
    last_code = (
        await db.execute(
            select(EmailVerificationCode)
            .where(
                EmailVerificationCode.user_id == user.id,
                EmailVerificationCode.email == email,
            )
            .order_by(EmailVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if last_code and (now - last_code.created_at).total_seconds() < 60:
        wait_sec = int(60 - (now - last_code.created_at).total_seconds())
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Qayta kod yuborish uchun {wait_sec} soniya kuting",
        )

    import secrets

    code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = now + timedelta(minutes=10)

    verif = EmailVerificationCode(
        user_id=user.id,
        email=email,
        code=code,
        expires_at=expires_at,
        attempts=0,
        is_verified=False,
    )
    db.add(verif)
    await db.commit()

    from app.services import email as email_svc

    sent = await email_svc.send_verification_email(email, user.full_name, code)
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Emailga tasdiqlash kodini yuborib bo'lmadi. Email manzili to'g'riligini yoki "
                "internet aloqasini tekshiring."
            ),
        )

    return {
        "message": "Tasdiqlash kodi emailingizga yuborildi",
        "email": email,
        "expires_in": 600,
    }


async def verify_email_code(
    db: AsyncSession, user: User, email: str, code: str
) -> User:
    """Emailga yuborilgan 6-xonali kodni tekshirib tasdiqlash (TZ item 3)."""
    email = email.strip().lower()
    code = code.strip()
    now = datetime.now(UTC)

    verif = (
        await db.execute(
            select(EmailVerificationCode)
            .where(
                EmailVerificationCode.user_id == user.id,
                func.lower(EmailVerificationCode.email) == email,
                EmailVerificationCode.is_verified.is_(False),
                EmailVerificationCode.expires_at > now,
            )
            .order_by(EmailVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if not verif:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tasdiqlash kodi topilmadi yoki muddati (10 daqiqa) tugagan. Yangi kod so'rang.",
        )

    if verif.attempts >= 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Urinishlar soni tugadi. Yangi kod so'rang.",
        )

    if verif.code != code:
        verif.attempts += 1
        await db.commit()
        remaining = 5 - verif.attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tasdiqlash kodi noto'g'ri. Qolgan urinishlar: {remaining}",
        )

    # Email egaligi kod bilan isbotlandi. Shu emailni tasdiqlamay yozib qo'ygan boshqa talaba
    # hisobidan bo'shatamiz (users.email unikal — aks holda 500 bo'lardi).
    holders = await _other_email_holders(db, user, email)
    if any(_blocks_email(h) for h in holders):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN_DETAIL)
    if holders:
        for holder in holders:
            holder.email = None
            holder.is_email_verified = False
            holder.email_verified_at = None
        # Bo'shatish UPDATE'i avval bajarilsin — keyin shu emailni joriy foydalanuvchiga yozamiz
        await db.flush()

    verif.is_verified = True
    user.email = email
    user.is_email_verified = True
    user.email_verified_at = now
    try:
        await db.commit()
    except IntegrityError as e:
        # Parallel so'rov shu orada emailni egallagan bo'lsa
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN_DETAIL
        ) from e
    await db.refresh(user)
    return user


def mask_email(email: str) -> str:
    """Xavfsizlik uchun emailni qisman niqoblaydi: a***@gmail.com (TZ item 6)."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    masked_local = local[0] + "***" if len(local) <= 2 else local[0] + "***" + local[-1]
    return f"{masked_local}@{domain}"


# "Parolni unutdim" — bitta IP'dan 15 daqiqada ko'pi bilan shuncha so'rov (har qanday login
# uchun). Universitet Wi-Fi'da ko'p talaba bitta IP ortida — shuning uchun juda past emas.
# Har bir login uchun alohida 1 daqiqalik cheklov request_password_reset ichida.
RESET_MAX_PER_IP = 30
RESET_WINDOW = timedelta(minutes=15)
_reset_requests: dict[str, deque[datetime]] = defaultdict(deque)


def _check_reset_rate_limit(ip: str | None) -> None:
    """IP bo'yicha cheklov: begona odam turli loginlarga cheksiz so'rov yuborib, talabalar
    pochtasini to'ldira olmasin. So'rov hisobga shu yerda qo'shiladi (natijasidan qat'i nazar)."""
    if not ip:
        return
    now = datetime.now(UTC)
    if len(_reset_requests) > 10_000:  # xotira o'smasin — eski IP'larni tozalaymiz
        for key in [k for k, q in _reset_requests.items() if not q or now - q[-1] > RESET_WINDOW]:
            _reset_requests.pop(key, None)
    q = _reset_requests[ip]
    while q and now - q[0] > RESET_WINDOW:
        q.popleft()
    if len(q) >= RESET_MAX_PER_IP:
        retry_in = RESET_WINDOW - (now - q[0])
        minutes = max(1, int(retry_in.total_seconds() // 60) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Juda ko'p urinish. {minutes} daqiqadan keyin qayta urinib ko'ring",
            headers={"Retry-After": str(int(retry_in.total_seconds()) + 1)},
        )
    q.append(now)


async def request_password_reset(
    db: AsyncSession, username: str, request: Request | None = None
) -> dict[str, str]:
    """12-xonali amaliyot ID (login) orqali vaqtinchalik parol yuborish (TZ item 5/6)."""
    _check_reset_rate_limit(_client_meta(request)[1] if request else None)
    username = username.strip()
    user = await _find_user_by_username(db, username)
    if not user or user.role != UserRole.STUDENT:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bunday Amaliyot ID (login) ga ega talaba topilmadi.",
        )

    if not user.email or not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Ushbu talaba profilida tasdiqlangan email manzil mavjud emas. Iltimos, fakultet "
                "administratoriga murojaat qiling."
            ),
        )

    now = datetime.now(UTC)
    # Rate limit: 60 soniya ichida qayta so'rov qilinmasin
    if (
        user.temp_password_expires_at
        and (user.temp_password_expires_at - timedelta(minutes=14)) > now
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Vaqtinchalik parol yaqinda yuborilgan. Iltimos, 1 daqiqadan so'ng qayta "
                "urinib ko'ring."
            ),
        )

    import secrets
    import string

    # Tasodifiy 8 belgili xavfsiz vaqtinchalik parol
    chars = string.ascii_letters + string.digits
    temp_pw = "".join(secrets.choice(chars) for _ in range(8))

    from app.core.security import hash_password_async

    user.temp_password_hash = await hash_password_async(temp_pw)
    user.temp_password_expires_at = now + timedelta(minutes=15)
    user.temp_password_used = False
    await db.commit()

    from app.services import email as email_svc

    sent = await email_svc.send_password_reset_email(user.email, user.full_name, temp_pw)
    if not sent:
        # Parol hech kimga yetib bormadi — bekor qilamiz, talaba darhol qayta so'ray olsin
        # (aks holda 1 daqiqalik cheklov behuda ishlardi)
        user.temp_password_hash = None
        user.temp_password_expires_at = None
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Vaqtinchalik parolni emailga yuborishda xatolik yuz berdi. Iltimos, keyinroq "
                "qayta urinib ko'ring."
            ),
        )

    masked = mask_email(user.email)
    return {
        "message": f"Vaqtinchalik bir martalik parol {masked} manziliga muvaffaqiyatli yuborildi.",
        "masked_email": masked,
    }
