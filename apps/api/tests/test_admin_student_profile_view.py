"""Admin "Talabalar" (2026-11-27): talaba profilida rasm, telefon, email va email tasdiq holati.

HEMIS importga tegilmaydi — faqat admin talabalar ro'yxati/kartasi so'rovi va javob sxemasi.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.schemas.student import StudentRead
from app.services import student as student_svc
from sqlalchemy.dialects import postgresql


def _row(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": uuid4(),
        "user_id": uuid4(),
        "hemis_id": "382211100001",
        "username": "382211100001",
        "first_name": "Ali",
        "last_name": "Valiyev",
        "middle_name": None,
        "full_name": "Valiyev Ali",
        "email": "ali@mail.uz",
        "phone": "+998901234567",
        "avatar_url": "/api/v1/uploads/file/uploads/u/x/2026/11/a.jpg",
        "is_active": True,
        "last_login_at": None,
        "gender": None,
        "region": None,
        "district": None,
        "group_id": None,
        "group_name": None,
        "direction_id": None,
        "direction_code": None,
        "direction_name": None,
        "faculty_id": None,
        "faculty_name": None,
        "course": None,
        "current_semester": None,
        "is_graduating": False,
        "enrollment_year": None,
        "education_language": None,
        "education_form": None,
        "degree_type": None,
        "status": "studying",
        "min_practice_minutes": None,
        "has_contract": False,
        "created_at": datetime.now(UTC),
    }
    base.update(kw)
    return base


def test_sorovda_tasdiq_holati_bor() -> None:
    sql = str(student_svc._student_base_select().compile(dialect=postgresql.dialect()))
    assert "users.is_email_verified" in sql
    assert "users.avatar_url" in sql and "users.phone" in sql and "users.email" in sql


def test_javobda_rasm_telefon_email_va_tasdiq() -> None:
    out = StudentRead.model_validate(_row(is_email_verified=True))
    assert out.is_email_verified is True
    assert out.avatar_url and out.phone == "+998901234567" and out.email == "ali@mail.uz"


def test_eski_qator_tasdiqsiz_ham_ishlaydi() -> None:
    """Kalit bo'lmasa (eski kod yo'li) — xato emas, "tasdiqlanmagan"."""
    out = StudentRead.model_validate(_row())
    assert out.is_email_verified is False
