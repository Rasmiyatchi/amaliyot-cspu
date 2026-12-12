"""Soxta GPS kuzatuvi (2026-12-11) — "kuzatish" rejimi: hech narsa bloklanmaydi.

Telefondagi Fake GPS ilovasi joylashuvni butun tizim uchun almashtiradi va brauzer buni bila
olmaydi (bunday API yo'q). Shuning uchun soxta joylashuv IZLARI qidiriladi va "Shubhali
davomatlar" sahifasida adminlarga ko'rsatiladi (`attendance_suspicious.py`).

Belgilar (har biri — ehtimol, isbot emas; qarorni super admin qiladi):

Seriya belgilari — kelish/ketish oldidan telefon ~8 soniyada yuborgan o'lchovlardan, davomat
paytida hisoblanib `attendance_events.risk_flags`ga yoziladi:
- `frozen_series` — barcha o'lchovlar aynan bir nuqtada va aniqlik o'zgarmagan. Haqiqiy GPS
  har o'lchovda biroz "titraydi".
- `constant_accuracy` — nuqta o'zgaradi, aniqlik esa har safar aynan bir xil (nuqtani
  sun'iy titratadigan soxta GPS ilovalari).

Nuqta belgilari — bazadagi kelish/ketishlardan so'rov paytida hisoblanadi (eski kunlar ham):
- `zero_accuracy` — aniqlik 0 m (haqiqiy qurilma bermaydi).
- `at_center` — nuqta obyekt markazidan AT_CENTER_M dan yaqin (koordinata ko'chirib qo'yilgan).
- `repeated_point` — aynan shu nuqta (≈1 sm aniqlikda) shu biriktirishning boshqa kelish/
  ketishida ham uchragan. Haqiqiy GPS ikki marta bir xil nuqta bermaydi; lekin bino ichida
  faqat Wi-Fi bo'yicha aniqlangan joylashuv takrorlanishi mumkin — aniqlik ham ko'rsatiladi.

Chegaralar kuzatuv natijasida sozlanadi; keyin aniq holatlarni rad etish alohida qaror.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any, NamedTuple

from loguru import logger
from sqlalchemy import Select, and_, false, func, select
from sqlalchemy.sql.elements import ColumnElement

from app.models.attendance import AttendanceEvent

FLAG_FROZEN = "frozen_series"
FLAG_CONST_ACC = "constant_accuracy"
FLAG_ZERO_ACC = "zero_accuracy"
FLAG_AT_CENTER = "at_center"
FLAG_REPEATED = "repeated_point"

#: Sahifadagi tartib: kuchliroq belgilar oldinda
ALL_FLAGS: tuple[str, ...] = (
    FLAG_REPEATED,
    FLAG_FROZEN,
    FLAG_ZERO_ACC,
    FLAG_AT_CENTER,
    FLAG_CONST_ACC,
)
SERIES_FLAGS: frozenset[str] = frozenset({FLAG_FROZEN, FLAG_CONST_ACC})

#: Bir so'rovdagi o'lchovlar (ortig'i tashlanadi; klient 30 tagacha yuboradi)
MAX_SAMPLES = 60
#: Seriya belgilari uchun kamida shuncha o'lchov va shuncha soniya kerak — sekin GPS'li
#: halol talaba (kam o'lchov) belgilanmaydi, soxta ilova esa darhol ko'p o'lchov beradi
MIN_SERIES_SAMPLES = 4
MIN_SERIES_SPAN_S = 3.0
#: Obyekt markazidan shundan yaqin nuqta — "xarita belgisining aynan ustida"
AT_CENTER_M = 2.0
#: Bir xil nuqta takrori: guruhdagi birinchi va oxirgi o'lchov orasidagi minimal vaqt
#: (bir bosishda ikki marta yuborilgan so'rov takror hisoblanmasin)
REPEAT_MIN_GAP = timedelta(minutes=10)


class _Sample(NamedTuple):
    lat: float
    lng: float
    acc: float | None
    alt: float | None
    speed: float | None
    t: float | None


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine — `attendance.haversine_m` bilan bir xil (aylanma import bo'lmasin)."""
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _clean_samples(raw: Sequence[Any]) -> list[_Sample]:
    """Yaroqsiz o'lchovlarni tashlaydi; bir xil fix ikki marta kelsa — bittasi qoladi."""
    out: list[_Sample] = []
    seen: set[tuple[float, float, float]] = set()
    for item in raw[:MAX_SAMPLES]:
        if not isinstance(item, Mapping):
            continue
        lat, lng = _finite(item.get("lat")), _finite(item.get("lng"))
        if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        acc = _finite(item.get("acc"))
        if acc is not None and acc < 0:
            acc = None
        t = _finite(item.get("t"))
        if t is not None:
            key = (t, lat, lng)
            if key in seen:
                continue
            seen.add(key)
        out.append(_Sample(lat, lng, acc, _finite(item.get("alt")), _finite(item.get("speed")), t))
    return out


def summarize_samples(raw: Any, client_time: Any = None) -> dict[str, Any] | None:
    """O'lchovlar seriyasining qisqa tavsifi (`attendance_events.geo_meta`).

    n — o'lchovlar soni; span_s — birinchi va oxirgisi orasidagi vaqt; spread_m — o'rtacha
    nuqtadan eng uzoq o'lchov; unique_points — turli nuqtalar (≈1 sm); acc_* — aniqlik;
    alt_n / speed_n — balandlik / tezlik berilgan o'lchovlar; age_s — oxirgi o'lchovdan
    so'rov yuborilguncha o'tgan vaqt (brauzer soati bo'yicha).
    """
    if not isinstance(raw, Sequence) or isinstance(raw, str | bytes) or not raw:
        return None
    samples = _clean_samples(raw)
    if not samples:
        return None
    n = len(samples)
    times = sorted(s.t for s in samples if s.t is not None)
    span_s = (times[-1] - times[0]) / 1000 if len(times) >= 2 else 0.0
    mid_lat = sum(s.lat for s in samples) / n
    mid_lng = sum(s.lng for s in samples) / n
    spread_m = max(_distance_m(mid_lat, mid_lng, s.lat, s.lng) for s in samples)
    accuracies = [s.acc for s in samples if s.acc is not None]
    sent_at = _finite(client_time)
    return {
        "n": n,
        "span_s": round(span_s, 1),
        "spread_m": round(spread_m, 2),
        "unique_points": len({(round(s.lat, 7), round(s.lng, 7)) for s in samples}),
        "acc_min": round(min(accuracies), 2) if accuracies else None,
        "acc_max": round(max(accuracies), 2) if accuracies else None,
        "acc_distinct": len({round(a, 3) for a in accuracies}),
        "alt_n": sum(1 for s in samples if s.alt is not None),
        "speed_n": sum(1 for s in samples if s.speed is not None),
        "age_s": round((sent_at - times[-1]) / 1000, 1) if sent_at is not None and times else None,
    }


def series_flags(meta: Mapping[str, Any] | None) -> list[str]:
    """Seriya belgilari. O'lchovlar kam yoki qisqa bo'lsa — belgi yo'q (ma'lumot yetarli emas)."""
    if not meta:
        return []
    if int(meta.get("n") or 0) < MIN_SERIES_SAMPLES:
        return []
    if float(meta.get("span_s") or 0) < MIN_SERIES_SPAN_S:
        return []
    acc_distinct = int(meta.get("acc_distinct") or 0)
    if meta.get("unique_points") == 1 and acc_distinct <= 1:
        return [FLAG_FROZEN]
    if acc_distinct == 1:
        return [FLAG_CONST_ACC]
    return []


def evaluate_payload(data: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[str] | None]:
    """Kelish/ketish payload'i (`model_dump`) → (geo_meta, risk_flags).

    Kuzatish rejimi: tahlildagi har qanday xato davomatni to'xtatmaydi — faqat log.
    """
    try:
        meta = summarize_samples(data.get("geo_samples"), data.get("client_time"))
        flags = series_flags(meta)
    except Exception:
        logger.exception("Soxta GPS tahlilida kutilmagan xato — davomat odatdagidek davom etadi")
        return None, None
    return meta, (flags or None)


# ─── SQL: bazadagi nuqtalardan belgilar (eski kunlar ham) ──────────────


def repeated_points(assignment_ids: Select[Any]) -> Any:
    """(assignment_id, lat, lng) → takror soni: shu biriktirishda kamida 2 marta, vaqt oralig'i
    REPEAT_MIN_GAP dan katta. `assignment_ids` — tekshiriladigan biriktirishlar (subquery)."""
    ev = AttendanceEvent
    return (
        select(
            ev.assignment_id.label("assignment_id"),
            ev.lat.label("lat"),
            ev.lng.label("lng"),
            func.count().label("cnt"),
        )
        .where(
            ev.lat.is_not(None),
            ev.lng.is_not(None),
            ev.assignment_id.in_(assignment_ids),
        )
        .group_by(ev.assignment_id, ev.lat, ev.lng)
        .having(
            func.count() >= 2,
            func.max(ev.event_at) - func.min(ev.event_at) > REPEAT_MIN_GAP,
        )
        .subquery("geo_repeated_points")
    )


def point_join(points: Any) -> ColumnElement[bool]:
    ev = AttendanceEvent
    return and_(
        points.c.assignment_id == ev.assignment_id,
        points.c.lat == ev.lat,
        points.c.lng == ev.lng,
    )


def flag_columns(points: Any) -> dict[str, ColumnElement[bool]]:
    """Har bir belgi uchun AttendanceEvent qatoriga mantiqiy ifoda (`points` — outer join)."""
    ev = AttendanceEvent
    return {
        FLAG_REPEATED: points.c.cnt.is_not(None),
        FLAG_FROZEN: func.coalesce(ev.risk_flags.has_key(FLAG_FROZEN), false()),
        FLAG_ZERO_ACC: and_(ev.accuracy_m.is_not(None), ev.accuracy_m == 0),
        FLAG_AT_CENTER: and_(ev.distance_m.is_not(None), ev.distance_m < AT_CENTER_M),
        FLAG_CONST_ACC: func.coalesce(ev.risk_flags.has_key(FLAG_CONST_ACC), false()),
    }
