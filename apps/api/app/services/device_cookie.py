"""Server beradigan HttpOnly qurilma cookie'si (`dvc`) — bitta-qurilma siyosati uchun.

Brauzer yaratgan `device_id` (localStorage + JS cookie) telefon tozalash dasturlari, iOS'ning
JS-ma'lumotni o'chirishi va h.k. sabab yo'qoladi, uni JS orqali o'qib ko'chirish ham oson.
`dvc` esa server yozadi: JS uni o'qiy ham, o'chira ham olmaydi. Bazada faqat SHA-256 xeshi
(`users.device_cookie_hash`) saqlanadi.

Qat'iy qoida (2026-12-10 qarori): talaba bir marta `dvc` olgach (xesh bor), qurilma faqat cookie
bilan taniladi — ko'chirilgan `device_id` yetarli emas. `device_id` yolg'iz faqat hali cookie
olmagan eski bog'lanishlarda (xesh NULL) o'tadi; shunday talaba keyingi login'da cookie oladi.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import TYPE_CHECKING

from fastapi import Request, Response

from app.core.config import settings

if TYPE_CHECKING:
    from app.models.user import User

DEVICE_COOKIE = "dvc"
#: auth (/api/v1/auth/login) va attendance (/api/v1/attendance/...) endpointlariga yetib borsin
DEVICE_COOKIE_PATH = "/api/v1"
#: 400 kun — brauzerlar ruxsat beradigan eng uzun muddat; har login/check-in'da yangilanadi
DEVICE_COOKIE_MAX_AGE = 400 * 24 * 60 * 60
_TOKEN_MIN_LEN = 20
_TOKEN_MAX_LEN = 128


def new_device_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Cookie qiymatining SHA-256 hex xeshi (64 belgi) — bazada faqat shu saqlanadi."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def read_device_cookie(request: Request) -> str | None:
    """So'rovdagi `dvc` — uzunligi 20–128 bo'lmasa (buzuq/soxta) e'tiborga olinmaydi."""
    raw = request.cookies.get(DEVICE_COOKIE)
    if not raw or not _TOKEN_MIN_LEN <= len(raw) <= _TOKEN_MAX_LEN:
        return None
    return raw


def _secure() -> bool:
    return settings.APP_ENV != "development"


def set_device_cookie(response: Response, token: str) -> None:
    """Cookie'ni qo'yadi yoki muddatini (Max-Age) yangilaydi."""
    response.set_cookie(
        DEVICE_COOKIE,
        token,
        max_age=DEVICE_COOKIE_MAX_AGE,
        httponly=True,
        secure=_secure(),
        samesite="lax",
        path=DEVICE_COOKIE_PATH,
    )


def clear_device_cookie(response: Response) -> None:
    response.delete_cookie(
        DEVICE_COOKIE,
        path=DEVICE_COOKIE_PATH,
        secure=_secure(),
        httponly=True,
        samesite="lax",
    )


def _same(a: str, b: str) -> bool:
    # str bilan compare_digest ASCII bo'lmagan belgida TypeError beradi — device_id klientdan keladi
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def cookie_matches(user: User, cookie: str | None) -> bool:
    """`dvc` foydalanuvchining saqlangan xeshiga mosmi."""
    stored = user.device_cookie_hash
    return bool(cookie and stored and _same(token_hash(cookie), stored))


def device_matches(user: User, cookie: str | None, device_id: str | None) -> bool:
    """So'rov bog'langan qurilmadanmi.

    - `dvc` mos → ha (localStorage tozalangan bo'lsa ham).
    - `device_id` mos → faqat cookie hali berilmagan bo'lsa (eski bog'lanish, xesh NULL).
      Cookie berilgandan keyin JS'da ochiq `device_id` yolg'iz yetarli emas.
    """
    if cookie_matches(user, cookie):
        return True
    if user.device_cookie_hash is not None:
        return False
    return bool(device_id and user.device_id and _same(device_id, user.device_id))
