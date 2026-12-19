"""Baholash qaydnomasining ommaviy QR tekshiruvi (TZ 2026-12-17, B bosqichi) — AUTH YO'Q.

`/verify/q/{token}` shartnoma tekshiruvi (`/verify/{qr_token}`, `/verify/{qr_token}/pdf`)
bilan to'qnashmasligi uchun router `contracts.public_router` dan OLDIN ulanadi. Profilaktika
rejimida ham ochiq: `core/maintenance.py` dagi `/api/v1/verify/` prefiksi qamrab oladi.
"""

from fastapi import APIRouter

from app.db.session import SessionDep
from app.schemas.grade_sheet import GradeSheetVerifyRead
from app.services import grade_sheet as svc

public_router = APIRouter(tags=["public"])


@public_router.get("/verify/q/{token}", response_model=GradeSheetVerifyRead)
async def verify_grade_sheet(token: str, db: SessionDep) -> GradeSheetVerifyRead:
    """QR kod skanerlanganda: qaydnoma raqami, sanasi, rahbar va jadval (talaba «Familiya I.»)."""
    return await svc.get_public(db, token)
