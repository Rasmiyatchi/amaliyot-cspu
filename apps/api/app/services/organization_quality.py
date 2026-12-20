"""Tashkilotlar ma'lumot sifati — bitta qoida ikki joy uchun (TZ «Monitoring kengaytirish» 3.3):

- Monitoring → «Obyektlar holati» → «Ma'lumot sifati» bloki (sonlar);
- Obyektlar katalogi → `GET /organizations?issue=...` («Tuzatish» havolasi ochadigan ro'yxat).

Qoidalar Python'da: monitoring va katalog bir xil tashkilotlarni ko'rsatishi uchun
(SQL va Python'ning bo'shliq/registr farqlari chalg'itmasin). Faqat faol tashkilotlar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AssignmentStatus
from app.models.organization import Organization
from app.models.practice_assignment import PracticeAssignment
from app.services.search_utils import normalize_term

#: Davomat geo-zonasi radiusi shundan katta bo'lsa — «juda keng» (metr)
LARGE_RADIUS_M = 300
#: Shartnoma uchun majburiy rekvizitlar (STIR = `inn`)
REQUISITE_FIELDS: tuple[str, ...] = (
    "inn",
    "bank_name",
    "bank_account",
    "bank_mfo",
    "director_full_name",
)
REQUISITE_LABELS: dict[str, str] = {
    "inn": "STIR",
    "bank_name": "Bank nomi",
    "bank_account": "Hisob raqami",
    "bank_mfo": "MFO",
    "director_full_name": "Rahbar F.I.Sh.",
}

OrganizationIssue = Literal["no_geo", "large_radius", "incomplete_requisites", "duplicates"]
ORGANIZATION_ISSUES: tuple[OrganizationIssue, ...] = (
    "no_geo",
    "large_radius",
    "incomplete_requisites",
    "duplicates",
)

#: Katalogdagi «biriktirilgan talabalar» soni shu holatlar bo'yicha (`organization.py` dagidek)
CATALOG_ASSIGNED_STATUSES = (AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE)

_SPACES = re.compile(r"\s+")


def compact_key(value: str | None) -> str:
    """Solishtirish kaliti: kichik harf, apostroflarsiz, bo'shliqlarsiz."""
    return _SPACES.sub("", normalize_term(value or ""))


def duplicate_key(name: str | None, district: str | None, region: str | None) -> tuple[str, str]:
    """(joy, nom): bir tumandagi bir xil nomli tashkilotlar — ehtimoliy dublikat.
    Tuman ko'rsatilmagan bo'lsa viloyat olinadi."""
    place = compact_key(district)
    return (place if place else "r:" + compact_key(region)), compact_key(name)


def missing_requisites(row: Any) -> list[str]:
    """Bo'sh rekvizitlar (maydon nomlari, `REQUISITE_FIELDS` tartibida)."""
    return [f for f in REQUISITE_FIELDS if not str(getattr(row, f, None) or "").strip()]


def has_geo(row: Any) -> bool:
    return row.geo_lat is not None and row.geo_lng is not None


def large_radius(row: Any) -> bool:
    return (row.geo_radius_m or 0) > LARGE_RADIUS_M


def duplicate_ids(rows: Iterable[Any]) -> set[UUID]:
    """Ehtimoliy dublikatlar: bir xil (joy, nom) kalitli 2+ tashkilot — barchasi."""
    groups: dict[tuple[str, str], list[UUID]] = {}
    for r in rows:
        key = duplicate_key(r.name, r.district, r.region)
        if key[1]:
            groups.setdefault(key, []).append(r.id)
    return {i for ids in groups.values() if len(ids) > 1 for i in ids}


#: Sifat tekshiruvi uchun kerakli ustunlar
QUALITY_COLUMNS = (
    Organization.id,
    Organization.name,
    Organization.region,
    Organization.district,
    Organization.geo_lat,
    Organization.geo_lng,
    Organization.geo_radius_m,
    *(getattr(Organization, f) for f in REQUISITE_FIELDS),
)


async def issue_organization_ids(db: AsyncSession, issue: OrganizationIssue) -> set[UUID]:
    """Katalog filtri: shu muammosi bor faol tashkilotlar.

    «Joylashuvi yo'q» — faqat hozir talabasi borlar (katalog jadvalidagi «biriktirilgan»
    soni: qoralama yoki faol biriktirish). Monitoringda esa tanlangan qamrov talabalari olinadi.
    """
    rows = (
        await db.execute(select(*QUALITY_COLUMNS).where(Organization.is_active.is_(True)))
    ).all()
    match issue:
        case "duplicates":
            return duplicate_ids(rows)
        case "large_radius":
            return {r.id for r in rows if large_radius(r)}
        case "incomplete_requisites":
            return {r.id for r in rows if missing_requisites(r)}
        case "no_geo":
            hosting = set(
                (
                    await db.execute(
                        select(PracticeAssignment.organization_id)
                        .where(
                            PracticeAssignment.organization_id.is_not(None),
                            PracticeAssignment.status.in_(CATALOG_ASSIGNED_STATUSES),
                        )
                        .distinct()
                    )
                ).scalars()
            )
            return {r.id for r in rows if not has_geo(r) and r.id in hosting}
