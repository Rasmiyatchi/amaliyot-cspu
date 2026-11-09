"""Audit log UIda yashirish (owner so'rovi / item 10) — yordamchi testlar.

To'liq oqim (hide -> default'dan chiqadi -> ROOT show_hidden ko'radi -> unhide)
throwaway Postgres'da tasdiqlandi; bu yerda DBsiz yordamchi tekshiriladi.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.services.audit_log import hidden_ids_for


@pytest.mark.asyncio
async def test_hidden_ids_for_empty_input_no_query() -> None:
    db = AsyncMock()
    result = await hidden_ids_for(db, [])
    assert result == set()
    db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_hidden_ids_for_returns_set() -> None:
    a, b = uuid4(), uuid4()
    r = MagicMock()
    r.scalars.return_value.all.return_value = [a, b]
    db = AsyncMock()
    db.execute = AsyncMock(return_value=r)
    result = await hidden_ids_for(db, [a, b, uuid4()])
    assert result == {a, b}
