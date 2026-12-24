"""Amaliyotga tegishli talaba qoidasi (2026-12-24).

Yagona qoida: talaba amaliyotga biriktiriladi va «biriktirilmagan» statistikasida sanaladi —
faqat status «O'qiyapti» VA 2-OTM (saytda amaliyot o'tmaydi) emas bo'lsa.

- Bitirgan / haydalgan / akademik ta'tildagi talaba yangi biriktirishga qo'shilmaydi.
- 2-OTM talaba faol (status o'zgarmaydi, xabarnoma va shartnoma oladi), faqat biriktirilmaydi.
- Status o'zgarganda faol biriktirish AVTOMATIK bekor qilinmaydi — admin ro'yxatni ko'rib,
  o'zi bekor qiladi (`stale_assignments`).
"""

import re
from typing import Any

from sqlalchemy import and_, or_, select

from app.models.enums import AssignmentStatus, StudentStatus
from app.models.practice_assignment import PracticeAssignment
from app.models.student import Student

#: «MaxP logo (2-otm)-24/1» — HEMIS importida avtomatik belgilash (migratsiya ham shu qoida)
SECOND_OTM_GROUP_RE = re.compile(r"2\s*-\s*otm", re.IGNORECASE)

#: Hali tugamagan biriktirishlar — status o'zgarganda admin ko'rib chiqadi
OPEN_ASSIGNMENT_STATUSES = (AssignmentStatus.DRAFT, AssignmentStatus.ACTIVE)

STATUS_LABELS: dict[StudentStatus, str] = {
    StudentStatus.STUDYING: "O'qiyapti",
    StudentStatus.GRADUATED: "Bitirgan",
    StudentStatus.EXPELLED: "Haydalgan",
    StudentStatus.ACADEMIC_LEAVE: "Akademik ta'til",
}

EXEMPT_DETAIL = "Talaba 2-OTM — amaliyot saytda o'tkazilmaydi, biriktirilmaydi"


def is_second_otm_group(group_name: str | None) -> bool:
    return bool(group_name and SECOND_OTM_GROUP_RE.search(group_name))


def eligible_expr() -> Any:
    """SQL: amaliyotga tegishli talaba."""
    return and_(Student.status == StudentStatus.STUDYING, Student.practice_exempt.is_(False))


def ineligible_expr() -> Any:
    return or_(Student.status != StudentStatus.STUDYING, Student.practice_exempt.is_(True))


def open_assignment_exists() -> Any:
    return (
        select(PracticeAssignment.id)
        .where(
            PracticeAssignment.student_id == Student.id,
            PracticeAssignment.status.in_(OPEN_ASSIGNMENT_STATUSES),
        )
        .exists()
    )


def ineligible_reason(student: Student) -> str | None:
    """Yangi biriktirish yaratib bo'lmasa — sababi (foydalanuvchiga ko'rsatiladi)."""
    if student.status != StudentStatus.STUDYING:
        label = STATUS_LABELS.get(student.status, str(student.status))
        return f"Talaba amaliyotga biriktirilmaydi: statusi «{label}»"
    if student.practice_exempt:
        return EXEMPT_DETAIL
    return None
