"""TZ "oxirgisi" item 10: asosiy administrator (ROOT) himoyasi.

_assert_root_protected qoidalari:
- non-root: hech qachon bloklanmaydi.
- root + hard (o'chirish/bloklash/demote): hech kim (o'zi ham) bajara olmaydi.
- root + soft (tahrir/credentials): faqat ROTning o'zi.
"""

from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from app.models.user import User
from app.services.admin import _assert_root_protected
from fastapi import HTTPException


def _u(is_root: bool, uid: object) -> User:
    return cast(User, SimpleNamespace(is_root=is_root, id=uid))


def test_non_root_never_blocked() -> None:
    _assert_root_protected(_u(False, uuid4()), uuid4(), hard=True)
    _assert_root_protected(_u(False, uuid4()), None, hard=False)


def test_root_hard_blocked_even_for_self() -> None:
    root_id = uuid4()
    with pytest.raises(HTTPException) as exc:
        _assert_root_protected(_u(True, root_id), root_id, hard=True)
    assert exc.value.status_code == 403


def test_root_soft_blocked_for_others() -> None:
    with pytest.raises(HTTPException) as exc:
        _assert_root_protected(_u(True, uuid4()), uuid4(), hard=False)
    assert exc.value.status_code == 403


def test_root_soft_allowed_for_self() -> None:
    root_id = uuid4()
    _assert_root_protected(_u(True, root_id), root_id, hard=False)
