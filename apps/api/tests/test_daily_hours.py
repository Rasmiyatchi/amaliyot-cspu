"""TZ "oxirgisi" item 5: talaba uchun per-sana soat majburiyati.

required_practice_minutes tartibi: per-sana override → talaba individual →
umumiy sozlama → default. Mock DB bilan tartib tekshiriladi.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.services.attendance import DEFAULT_MIN_PRACTICE_MINUTES, required_practice_minutes

_DAY = date(2026, 11, 1)


def _res(val: object) -> MagicMock:
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    return r


@pytest.mark.asyncio
async def test_per_date_override_wins() -> None:
    db = AsyncMock()
    db.execute.side_effect = [_res(360)]  # per-sana 6 soat
    out = await required_practice_minutes(db, uuid4(), _DAY)
    assert out == 360
    # Per-sana topilsa — qolgan so'rovlar yuborilmaydi
    assert db.execute.await_count == 1


@pytest.mark.asyncio
async def test_falls_back_to_student_individual() -> None:
    db = AsyncMock()
    db.execute.side_effect = [_res(None), _res(300)]
    out = await required_practice_minutes(db, uuid4(), _DAY)
    assert out == 300
    assert db.execute.await_count == 2


@pytest.mark.asyncio
async def test_falls_back_to_common_setting() -> None:
    db = AsyncMock()
    db.execute.side_effect = [_res(None), _res(None), _res(180)]
    out = await required_practice_minutes(db, uuid4(), _DAY)
    assert out == 180


@pytest.mark.asyncio
async def test_falls_back_to_default() -> None:
    db = AsyncMock()
    db.execute.side_effect = [_res(None), _res(None), _res(None)]
    out = await required_practice_minutes(db, uuid4(), _DAY)
    assert out == DEFAULT_MIN_PRACTICE_MINUTES
