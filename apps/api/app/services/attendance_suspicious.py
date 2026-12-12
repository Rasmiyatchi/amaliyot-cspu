"""Shubhali davomatlar (soxta GPS kuzatuvi, 2026-12-11) — ro'yxat va "shubhasiz" belgisi.

Belgilar `geo_risk.py`da. Bu modul faqat o'qiydi va super admin uchun "shubhasiz" belgisini
qo'yadi/olib tashlaydi. Kun holatini (qizil/yashil) avvalgidek mavjud endpointlar o'zgartiradi.

Holat filtri (`state`):
- open — hali ko'rilmagan: shubhasiz deb belgilanmagan va qizil emas (standart);
- red — qizil qilingan kunlar; dismissed — shubhasiz deb belgilanganlar; all — hammasi.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import AttendanceDay, AttendanceEvent
from app.models.enums import AttendanceDayStatus
from app.models.organization import Organization
from app.models.student import Student
from app.models.user import User
from app.services import geo_risk
from app.services.attendance import (
    _base_day_select,
    _exclude_cancelled_archived,
    _faculty_scope,
    _hydrate_approver_name,
    _search_clause,
    today_uzb,
)

#: Sana berilmasa — oxirgi shuncha kun
DEFAULT_RANGE_DAYS = 30


def _col(flag: str) -> str:
    return f"f_{flag}"


def _num(value: Any) -> float | None:
    return None if value is None else float(value)


async def _user_names(db: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    if not ids:
        return {}
    rows = await db.execute(
        select(User.id, User.last_name, User.first_name).where(User.id.in_(ids))
    )
    return {uid: f"{last or ''} {first or ''}".strip() for uid, last, first in rows.all()}


async def _events_for_days(
    db: AsyncSession, day_ids: list[UUID]
) -> dict[UUID, list[dict[str, Any]]]:
    """Sahifadagi kunlarning barcha kelish/ketishlari — har biri o'z belgilari bilan."""
    ev = AttendanceEvent
    points = geo_risk.repeated_points(
        select(AttendanceDay.assignment_id).where(AttendanceDay.id.in_(day_ids))
    )
    flags = geo_risk.flag_columns(points)
    rows = (
        (
            await db.execute(
                select(
                    ev.id,
                    ev.attendance_day_id,
                    ev.kind,
                    ev.event_at,
                    ev.lat,
                    ev.lng,
                    ev.accuracy_m,
                    ev.distance_m,
                    ev.geo_meta,
                    (points.c.cnt - 1).label("repeat_count"),
                    *(expr.label(_col(name)) for name, expr in flags.items()),
                )
                .select_from(ev)
                .outerjoin(points, geo_risk.point_join(points))
                .where(ev.attendance_day_id.in_(day_ids))
                .order_by(ev.event_at.asc())
            )
        )
        .mappings()
        .all()
    )
    by_day: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_day[r["attendance_day_id"]].append(
            {
                "id": r["id"],
                "kind": r["kind"],
                "event_at": r["event_at"],
                "lat": _num(r["lat"]),
                "lng": _num(r["lng"]),
                "accuracy_m": _num(r["accuracy_m"]),
                "distance_m": _num(r["distance_m"]),
                "flags": [name for name in geo_risk.ALL_FLAGS if r[_col(name)]],
                "repeat_count": int(r["repeat_count"] or 0),
                "geo_meta": r["geo_meta"],
            }
        )
    return by_day


async def list_suspicious(
    db: AsyncSession,
    offset: int,
    limit: int,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    faculty_id: UUID | None = None,
    search: str | None = None,
    flag: str | None = None,
    state: str = "open",
    sort: str = "student",
) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    """Kamida bitta belgisi bor kunlar (kun = talaba + sana), jami va belgilar bo'yicha sanoq.

    Takror nuqta biriktirishning BARCHA kunlari bilan solishtiriladi (sana oralig'i faqat
    ko'rsatiladigan kunlarni cheklaydi).
    """
    date_to = date_to or today_uzb()
    date_from = date_from or (date_to - timedelta(days=DEFAULT_RANGE_DAYS))
    in_range = (AttendanceDay.date >= date_from, AttendanceDay.date <= date_to)

    ev = AttendanceEvent
    points = geo_risk.repeated_points(select(AttendanceDay.assignment_id).where(*in_range))
    flags = geo_risk.flag_columns(points)
    ev_flags = (
        select(
            ev.attendance_day_id.label("day_id"),
            *(expr.label(_col(name)) for name, expr in flags.items()),
        )
        .select_from(ev)
        .join(AttendanceDay, AttendanceDay.id == ev.attendance_day_id)
        .outerjoin(points, geo_risk.point_join(points))
        .where(*in_range)
        .subquery("ev_flags")
    )
    day_any = {name: func.bool_or(ev_flags.c[_col(name)]) for name in geo_risk.ALL_FLAGS}
    day_flags = (
        select(ev_flags.c.day_id, *(agg.label(_col(name)) for name, agg in day_any.items()))
        .group_by(ev_flags.c.day_id)
        .having(or_(*day_any.values()))
        .subquery("day_flags")
    )

    base = (
        _base_day_select()
        .add_columns(
            Organization.geo_lat.label("organization_geo_lat"),
            Organization.geo_lng.label("organization_geo_lng"),
            Organization.geo_radius_m.label("organization_geo_radius_m"),
            AttendanceDay.geo_dismissed_at,
            AttendanceDay.geo_dismissed_by_id,
            *(day_flags.c[_col(name)] for name in geo_risk.ALL_FLAGS),
        )
        .join(day_flags, day_flags.c.day_id == AttendanceDay.id)
    )
    base = _exclude_cancelled_archived(base)
    if faculty_id:
        base = _faculty_scope(base, faculty_id)
    if search:
        base = base.where(_search_clause(search))
    if state == "open":
        base = base.where(
            AttendanceDay.geo_dismissed_at.is_(None),
            AttendanceDay.status != AttendanceDayStatus.RED,
        )
    elif state == "red":
        base = base.where(AttendanceDay.status == AttendanceDayStatus.RED)
    elif state == "dismissed":
        base = base.where(AttendanceDay.geo_dismissed_at.is_not(None))

    # Belgilar bo'yicha sanoq belgi filtrisiz — boshqa belgiga o'tish uchun raqamlar ko'rinsin
    every = base.order_by(None).subquery("suspicious_all")
    counts = (
        await db.execute(
            select(
                func.count(),
                func.count(distinct(every.c.student_id)),
                *(
                    func.count().filter(every.c[_col(name)].is_(True))
                    for name in geo_risk.ALL_FLAGS
                ),
            )
        )
    ).one()
    summary = {
        "days": int(counts[0]),
        "students": int(counts[1]),
        "by_flag": {name: int(counts[2 + i]) for i, name in enumerate(geo_risk.ALL_FLAGS)},
    }

    stmt = base
    if flag:
        stmt = stmt.where(day_flags.c[_col(flag)].is_(True))
    student_days = func.count().over(partition_by=Student.id).label("student_flagged_days")
    stmt = stmt.add_columns(student_days)
    total = (
        await db.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
    ).scalar_one()

    if sort == "recent":
        order: tuple[Any, ...] = (
            AttendanceDay.date.desc(),
            User.last_name.asc(),
            User.first_name.asc(),
            AttendanceDay.id,
        )
    else:
        # Eng ko'p shubhali kuni bor talabalar birinchi, har birining kunlari ketma-ket
        order = (
            student_days.desc(),
            User.last_name.asc(),
            User.first_name.asc(),
            Student.id,
            AttendanceDay.date.desc(),
            AttendanceDay.id,
        )
    rows = (await db.execute(stmt.order_by(*order).offset(offset).limit(limit))).mappings().all()
    items = [dict(r) for r in rows]
    if not items:
        return [], total, summary

    events = await _events_for_days(db, [i["id"] for i in items])
    dismissed_names = await _user_names(
        db, {i["geo_dismissed_by_id"] for i in items if i.get("geo_dismissed_by_id")}
    )
    for item in items:
        item["flags"] = [name for name in geo_risk.ALL_FLAGS if item.pop(_col(name), False)]
        item["events"] = events.get(item["id"], [])
        item["organization_geo_lat"] = _num(item.get("organization_geo_lat"))
        item["organization_geo_lng"] = _num(item.get("organization_geo_lng"))
        dismissed_by = item.get("geo_dismissed_by_id")
        item["geo_dismissed_by_name"] = dismissed_names.get(dismissed_by) if dismissed_by else None
    items = await _hydrate_approver_name(db, items)
    return items, total, summary


async def set_dismissed(db: AsyncSession, day_id: UUID, user_id: UUID, *, dismissed: bool) -> None:
    """Super admin: kunni "shubhasiz" deb belgilash yoki belgini olib tashlash."""
    day = await db.get(AttendanceDay, day_id)
    if day is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kun topilmadi")
    if dismissed:
        day.geo_dismissed_at = datetime.now(UTC)
        day.geo_dismissed_by_id = user_id
    else:
        day.geo_dismissed_at = None
        day.geo_dismissed_by_id = None
    await db.commit()
