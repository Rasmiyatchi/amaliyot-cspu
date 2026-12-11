"""Soxta GPS: talabaga tashkilot koordinatasi berilmaydi; hududdan tashqari xabarida masofa bor."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.core.i18n import translate_detail
from app.models.enums import UserRole
from app.services import attendance as attendance_svc
from app.services import practice_assignment as pa_svc
from fastapi import HTTPException
from loguru import logger

GEO = {
    "organization_geo_lat": 41.469,
    "organization_geo_lng": 69.582,
    "organization_geo_radius_m": 120,
}


def _row() -> dict[str, Any]:
    return {
        "id": uuid4(),
        "organization_name": "12-maktab",
        "organization_address": "Chirchiq, Amir Temur ko'chasi 5",
        **GEO,
    }


async def _my(role: UserRole, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    async def same(_db: Any, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return items

    monkeypatch.setattr(pa_svc, "_hydrate_reads", same)
    result = MagicMock()
    result.mappings.return_value.all.return_value = [_row()]
    result.scalar_one_or_none.return_value = None
    db = AsyncMock()
    db.execute.return_value = result
    user = SimpleNamespace(id=uuid4(), role=role)
    return await pa_svc.list_my_assignments(db, user, academic_year_id="all")


class TestStudentGeoHidden:
    def test_hide_keeps_name_and_address(self) -> None:
        out = pa_svc.hide_geo_for_student(_row())
        assert all(out[k] is None for k in GEO)
        assert out["organization_name"] == "12-maktab"
        assert out["organization_address"].startswith("Chirchiq")

    async def test_student_my_assignments_null(self, monkeypatch: pytest.MonkeyPatch) -> None:
        items = await _my(UserRole.STUDENT, monkeypatch)
        assert items and all(items[0][k] is None for k in GEO)

    async def test_supervisor_my_assignments_unchanged(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        items = await _my(UserRole.SUPERVISOR, monkeypatch)
        assert {k: items[0][k] for k in GEO} == GEO


OUTSIDE_WITH_ACCURACY = (
    "Tashkilot hududidan tashqaridasiz: masofa 438 m, ruxsat etilgan radius 120 m "
    "(GPS aniqligi ±35 m). Binoga yaqinroq borib qayta urinib ko'ring."
)


class TestOutsideFenceMessage:
    """Masofa talabaga aytiladi: u GPS uni qayerda ko'rsatayotganini bilmasligi mumkin."""

    def test_message_shows_distance_and_is_logged(self) -> None:
        org = SimpleNamespace(geo_radius_m=120)
        records: list[str] = []
        sink = logger.add(records.append, level="INFO", format="{message}")
        user_id, assignment_id = uuid4(), uuid4()
        try:
            with pytest.raises(HTTPException) as exc:
                attendance_svc._raise_outside_fence(
                    437.6, org, 35.2, user_id=user_id, assignment_id=assignment_id
                )
        finally:
            logger.remove(sink)
        assert exc.value.status_code == 400
        assert exc.value.detail == OUTSIDE_WITH_ACCURACY
        log = "".join(records)
        assert str(user_id) in log and str(assignment_id) in log
        assert "distance_m=438" in log and "radius_m=120" in log and "accuracy_m=35" in log

    def test_message_without_accuracy(self) -> None:
        with pytest.raises(HTTPException) as exc:
            attendance_svc._raise_outside_fence(250.2, None, None)
        assert exc.value.detail == (
            "Tashkilot hududidan tashqaridasiz: masofa 250 m, ruxsat etilgan radius 100 m. "
            "Binoga yaqinroq borib qayta urinib ko'ring."
        )

    def test_no_gps_message_unchanged(self) -> None:
        with pytest.raises(HTTPException) as exc:
            attendance_svc._raise_outside_fence(None, None, None)
        assert "Joylashuv (GPS) ma'lumoti kelmadi" in str(exc.value.detail)

    def test_ru_translation(self) -> None:
        out = translate_detail(OUTSIDE_WITH_ACCURACY, "ru")
        assert out == (
            "Вы находитесь вне территории организации: расстояние 438 м, допустимый радиус 120 м "
            "(точность GPS ±35 м). Подойдите ближе к зданию и попробуйте снова."
        )
