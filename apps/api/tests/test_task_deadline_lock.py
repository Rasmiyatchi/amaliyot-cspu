"""Topshiriq deadline qulfi (2026-12-23) — bazasiz qoidalar."""

from datetime import date

import pytest
from app.services.task import submission_locked, submission_open_until

D = date(2026, 12, 28)


@pytest.mark.parametrize(
    ("due", "extension", "today", "locked", "until"),
    [
        (None, None, date(2027, 1, 5), False, None),  # deadline yo'q — cheklov yo'q
        (None, date(2027, 1, 10), date(2027, 1, 5), False, None),
        (D, None, D, False, D),  # deadline kuni ham ochiq
        (D, None, date(2026, 12, 29), True, D),
        (D, date(2027, 1, 10), date(2027, 1, 5), False, date(2027, 1, 10)),
        (D, date(2027, 1, 10), date(2027, 1, 10), False, date(2027, 1, 10)),
        (D, date(2027, 1, 10), date(2027, 1, 11), True, date(2027, 1, 10)),
        # Uzaytirish deadline'dan oldingi sana — deadline o'zi amal qiladi
        (D, date(2026, 12, 20), date(2026, 12, 25), False, D),
    ],
)
def test_submission_lock_rules(
    due: date | None, extension: date | None, today: date, locked: bool, until: date | None
) -> None:
    assert submission_open_until(due, extension) == until
    assert submission_locked(due, extension, today) is locked
