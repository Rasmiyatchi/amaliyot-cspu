"""Ommaviy sozlamalar: fayl hajmi chegarasi (2026-12-20).

Sayt faylni yuborishdan OLDIN hajmini tekshiradi — sekin internetda talaba katta faylni
daqiqalab yuborib, oxirida rad javobini olmasin. Chegara serverdagi tekshiruv
(`services/uploads.py`: `max_file_size_mb or 10`) bilan bir xil bo'lishi kerak.
"""

from __future__ import annotations

from typing import Any

import pytest
from app.api.v1 import system_settings as api
from app.schemas.system_settings import SystemSettingsPublic
from app.services import system_settings as settings_svc


def _settings(max_mb: int | None) -> dict[str, Any]:
    return {
        "site_name": "CHDPU",
        "site_description": None,
        "maintenance_mode": False,
        "maintenance_message": None,
        "max_file_size_mb": max_mb,
    }


@pytest.mark.parametrize(("stored", "expected"), [(20, 20), (10, 10), (0, 10), (None, 10)])
async def test_public_settings_max_file_size(
    monkeypatch: pytest.MonkeyPatch, stored: int | None, expected: int
) -> None:
    async def fake_get_settings(_db: Any) -> dict[str, Any]:
        return _settings(stored)

    monkeypatch.setattr(settings_svc, "get_settings", fake_get_settings)
    session: Any = None
    result = await api.get_public(session)
    assert result.max_file_size_mb == expected
    assert result.site_name == "CHDPU"


def test_schema_default_keeps_old_clients_working() -> None:
    public = SystemSettingsPublic(
        site_name="CHDPU",
        site_description=None,
        maintenance_mode=False,
        maintenance_message=None,
    )
    assert public.max_file_size_mb == 10
