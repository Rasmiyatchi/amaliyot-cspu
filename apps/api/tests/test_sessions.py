"""TZ "oxirgisi" item 11: sessiya boshqaruvi + access-token sid tekshiruvi."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.core.security import TokenType, create_access_token, decode_token
from app.services.auth import session_is_active


def test_access_token_carries_sid() -> None:
    sid = uuid4()
    token, _ = create_access_token(uuid4(), "admin", session_id=sid)
    payload = decode_token(token, expected_type=TokenType.ACCESS)
    assert payload["sid"] == str(sid)


def test_access_token_without_sid_backward_compatible() -> None:
    token, _ = create_access_token(uuid4(), "admin")
    payload = decode_token(token, expected_type=TokenType.ACCESS)
    assert "sid" not in payload


def _exec(val: object) -> MagicMock:
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    return r


@pytest.mark.asyncio
async def test_session_is_active_true_when_token_found() -> None:
    db = AsyncMock()
    db.execute = AsyncMock(return_value=_exec(uuid4()))
    assert await session_is_active(db, uuid4(), uuid4()) is True


@pytest.mark.asyncio
async def test_session_is_active_false_when_none() -> None:
    db = AsyncMock()
    db.execute = AsyncMock(return_value=_exec(None))
    assert await session_is_active(db, uuid4(), uuid4()) is False
