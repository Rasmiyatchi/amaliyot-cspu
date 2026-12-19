"""Biriktirish qaysi semestrga tegishli — kuzgi yoki bahorgi (TZ 2026-12-19, B).

Bazada 4+2 semestrlarga bo'lingan: kuzgi biriktirish (14.09–28.12) va bahorgi alohida.
Kuzgi biriktirishning yakuniy hisoboti — «Kuzgi semestr hisoboti», bahorginiki —
«Yakuniy hisobot (bahorgi)». Alohida jadval yo'q, mavjud yozuvlarga tegilmaydi.

Qoida (Python va SQL uchun bitta):
- `semester` ustuni to'ldirilgan bo'lsa — o'sha;
- bo'sh bo'lsa, sanadan: avgust–dekabrda boshlanib, keyingi yil 31-yanvargacha tugasa — kuzgi;
  yanvar–iyulda boshlanib, shu yil avgust oxirigacha tugasa — bahorgi; aks holda — noma'lum.
"""

from datetime import date
from typing import Any

from sqlalchemy import Integer, and_, cast, extract, func, or_

from app.models.enums import Semester
from app.models.practice_assignment import PracticeAssignment

FALL_START_MONTHS = range(8, 13)  # avgust–dekabr
SPRING_START_MONTHS = range(1, 8)  # yanvar–iyul


def effective_semester(
    semester: Semester | str | None, start_date: date | None, end_date: date | None
) -> Semester | None:
    if semester:
        return Semester(semester)
    if not start_date or not end_date:
        return None
    if start_date.month in FALL_START_MONTHS and end_date < date(start_date.year + 1, 2, 1):
        return Semester.FALL
    if start_date.month in SPRING_START_MONTHS and end_date < date(start_date.year, 9, 1):
        return Semester.SPRING
    return None


def semester_filter(target: Semester) -> Any:
    """`WHERE` sharti: biriktirish `target` semestrga tegishli."""
    pa = PracticeAssignment
    start_year = cast(extract("year", pa.start_date), Integer)
    start_month = extract("month", pa.start_date)
    if target == Semester.FALL:
        by_dates = and_(start_month >= 8, pa.end_date < func.make_date(start_year + 1, 2, 1))
    else:
        by_dates = and_(start_month <= 7, pa.end_date < func.make_date(start_year, 9, 1))
    return or_(pa.semester == target, and_(pa.semester.is_(None), by_dates))
