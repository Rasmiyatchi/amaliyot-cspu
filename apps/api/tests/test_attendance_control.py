"""Davomat nazorati (2026-11-26): sozlamalar (extra JSONB), chegara qoidasi, ogohlantirishlar
va FAQAT tasdiq bilan kirish cheklovi. DB talab qilinmaydi."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from app.models.enums import RestrictionMode, RestrictionTarget
from app.schemas.attendance_control import AttendanceWarningConfirm, AttendanceWarnings
from app.schemas.system_settings import SystemSettingsUpdate
from app.services import attendance_control as svc
from app.services import system_settings as settings_svc
from fastapi import HTTPException
from pydantic import ValidationError


def _settings(extra: dict[str, Any] | None) -> SimpleNamespace:
    return SimpleNamespace(extra=extra)


class TestSettings:
    def test_standart_ochiq_emas_60(self) -> None:
        assert settings_svc.attendance_control(_settings({})) == (False, 60)  # type: ignore[arg-type]
        assert settings_svc.attendance_control(_settings(None)) == (False, 60)  # type: ignore[arg-type]

    def test_buzuq_extra(self) -> None:
        bad = _settings({"attendance_control": {"enabled": True, "threshold": "x"}})
        assert settings_svc.attendance_control(bad) == (True, 60)  # type: ignore[arg-type]
        bad2 = _settings({"attendance_control": "yo'q"})
        assert settings_svc.attendance_control(bad2) == (False, 60)  # type: ignore[arg-type]

    def test_yangilash_extra_ga_yoziladi_boshqalar_saqlanadi(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        s = SimpleNamespace(
            id=uuid4(),
            site_name="X",
            site_description=None,
            max_file_size_mb=10,
            allowed_file_types=["pdf"],
            email_notifications_enabled=True,
            maintenance_mode=False,
            maintenance_message=None,
            min_practice_minutes=240,
            force_password_change_students=False,
            force_password_change_supervisors=False,
            device_auto_rebind_enabled=False,
            device_auto_rebind_ios=False,
            extra={"other": 1},
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        original_extra = s.extra

        async def ensure(db: Any) -> Any:
            return s

        class _Db:
            async def commit(self) -> None: ...
            async def refresh(self, obj: Any) -> None: ...

        monkeypatch.setattr(settings_svc, "ensure_settings", ensure)
        monkeypatch.setattr(settings_svc, "_cache", None)
        out = asyncio.run(
            settings_svc.update_settings(
                _Db(),  # type: ignore[arg-type]
                SystemSettingsUpdate(attendance_control_enabled=True, attendance_threshold=55),
            )
        )
        assert out["attendance_control_enabled"] is True
        assert out["attendance_threshold"] == 55
        assert s.extra == {"other": 1, "attendance_control": {"enabled": True, "threshold": 55}}
        # Yangi dict tayinlangan (JSONB o'zgarishi aniqlanishi uchun), eskisi buzilmagan
        assert s.extra is not original_extra
        assert original_extra == {"other": 1}
        assert not hasattr(s, "attendance_threshold")  # ustun sifatida yozilmadi

    def test_chegara_oraligi(self) -> None:
        with pytest.raises(ValidationError):
            SystemSettingsUpdate(attendance_threshold=0)
        with pytest.raises(ValidationError):
            SystemSettingsUpdate(attendance_threshold=101)


class TestSelectLow:
    def test_qatiy_kichik_va_boshlanmaganlar_yoq(self) -> None:
        rows = [
            {"assignment_id": 1, "percent": 59},
            {"assignment_id": 2, "percent": 60},
            {"assignment_id": 3, "percent": None},
            {"assignment_id": 4, "percent": 0},
        ]
        assert [r["assignment_id"] for r in svc.select_low(rows, 60)] == [4, 1]


def _item(percent: int = 40, *, restricted: bool = False, user_id: Any = None) -> dict[str, Any]:
    return {
        "assignment_id": uuid4(),
        "student_id": uuid4(),
        "user_id": user_id or uuid4(),
        "student_full_name": "Aliyev Vali",
        "student_hemis_id": "123",
        "practice_type_name": "4+2",
        "start_date": date(2026, 11, 1),
        "end_date": date(2027, 3, 1),
        "percent": percent,
        "green_days": 4,
        "expected_days": 10,
        "red_count": 6,
        "restricted": restricted,
        "restriction_id": uuid4() if restricted else None,
    }


@pytest.fixture
def created(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def fake_create(db: Any, data: dict[str, Any], actor: Any) -> dict[str, Any]:
        calls.append(data)
        return {"id": uuid4()}

    monkeypatch.setattr(svc.restriction_svc, "create_restriction", fake_create)
    return calls


def _with_warnings(monkeypatch: pytest.MonkeyPatch, items: list[dict[str, Any]], **kw: Any) -> None:
    async def fake_list(db: Any) -> dict[str, Any]:
        return {
            "enabled": kw.get("enabled", True),
            "threshold": kw.get("threshold", 60),
            "items": items,
        }

    monkeypatch.setattr(svc, "list_warnings", fake_list)


def _confirm(ids: list[Any], **kw: Any) -> dict[str, Any]:
    return asyncio.run(
        svc.confirm(
            object(),  # type: ignore[arg-type]
            assignment_ids=ids,
            message=kw.get("message"),
            ends_at=kw.get("ends_at"),
            actor=SimpleNamespace(id=uuid4()),  # type: ignore[arg-type]
        )
    )


class TestConfirm:
    def test_cheklov_yaratiladi_standart_xabar(
        self, monkeypatch: pytest.MonkeyPatch, created: list[dict[str, Any]]
    ) -> None:
        it = _item(45)
        _with_warnings(monkeypatch, [it], threshold=60)
        out = _confirm([it["assignment_id"]])
        assert len(out["restricted"]) == 1 and out["skipped"] == []
        data = created[0]
        assert data["target_type"] == RestrictionTarget.USER
        assert data["user_id"] == it["user_id"]
        assert data["mode"] == RestrictionMode.RESTRICTED
        assert "60%" in data["message"]
        assert data["note"] == "Davomat 45% (<60%) — 4+2"

    def test_ozgartirilgan_xabar(
        self, monkeypatch: pytest.MonkeyPatch, created: list[dict[str, Any]]
    ) -> None:
        it = _item()
        _with_warnings(monkeypatch, [it])
        _confirm([it["assignment_id"]], message="  Dekanatga keling  ")
        assert created[0]["message"] == "Dekanatga keling"

    def test_otkazib_yuborish_sabablari(
        self, monkeypatch: pytest.MonkeyPatch, created: list[dict[str, Any]]
    ) -> None:
        already = _item(restricted=True)
        uid = uuid4()
        a, b = _item(user_id=uid), _item(user_id=uid)  # bitta talaba, ikki amaliyot
        _with_warnings(monkeypatch, [already, a, b])
        unknown = uuid4()  # endi chegaradan past emas (davomat tuzatilgan)
        out = _confirm([already["assignment_id"], a["assignment_id"], b["assignment_id"], unknown])
        reasons = {s["assignment_id"]: s["reason"] for s in out["skipped"]}
        assert reasons[already["assignment_id"]] == "already_restricted"
        assert (
            reasons[b["assignment_id"]] == "already_restricted"
        )  # bitta foydalanuvchi — bir marta
        assert reasons[unknown] == "not_below_threshold"
        assert len(created) == 1

    def test_takror_id(
        self, monkeypatch: pytest.MonkeyPatch, created: list[dict[str, Any]]
    ) -> None:
        it = _item()
        _with_warnings(monkeypatch, [it])
        out = _confirm([it["assignment_id"], it["assignment_id"]])
        assert len(out["restricted"]) == 1 and out["skipped"] == []

    def test_ochirilgan_bolsa_409(
        self, monkeypatch: pytest.MonkeyPatch, created: list[dict[str, Any]]
    ) -> None:
        _with_warnings(monkeypatch, [], enabled=False)
        with pytest.raises(HTTPException) as exc:
            _confirm([uuid4()])
        assert exc.value.status_code == 409
        assert created == []


class TestListWarnings:
    def test_ochiq_bolmasa_bosh_va_hisob_yoq(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def ensure(db: Any) -> Any:
            return _settings({})

        async def must_not_run(*a: Any, **k: Any) -> Any:
            raise AssertionError("o'chiq holatda davomat hisoblanmasligi kerak")

        monkeypatch.setattr(svc.settings_svc, "ensure_settings", ensure)
        monkeypatch.setattr(svc.dashboard_svc, "load_rows", must_not_run)
        out = asyncio.run(svc.list_warnings(object()))  # type: ignore[arg-type]
        assert out == {"enabled": False, "threshold": 60, "items": []}

    def test_ogohlantirish_avtomatik_cheklamaydi(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Ro'yxatni olish hech qachon cheklov yaratmaydi (faqat tasdiq)."""

        async def ensure(db: Any) -> Any:
            return _settings({"attendance_control": {"enabled": True, "threshold": 60}})

        async def rows(db: Any, **k: Any) -> list[dict[str, Any]]:
            return [
                {
                    "assignment_id": uuid4(),
                    "student_id": uuid4(),
                    "percent": 10,
                    "group_id": None,
                    "group_name": None,
                    "course": 2,
                    "direction_name": None,
                    "faculty_name": None,
                    "green_to_date": 1,
                    "expected_days": 10,
                }
            ]

        async def details(db: Any, ids: list[Any]) -> dict[Any, Any]:
            return {
                i: {
                    "assignment_id": i,
                    "user_id": uuid4(),
                    "student_hemis_id": "1",
                    "student_full_name": "A B",
                    "practice_type_name": "4+2",
                    "start_date": date(2026, 11, 1),
                    "end_date": date(2027, 1, 1),
                    "red_count": 9,
                }
                for i in ids
            }

        async def no_restrictions(db: Any, u: Any, g: Any) -> tuple[dict, dict]:
            return {}, {}

        async def forbidden(*a: Any, **k: Any) -> Any:
            raise AssertionError("cheklov avtomatik yaratilmasligi kerak")

        monkeypatch.setattr(svc.settings_svc, "ensure_settings", ensure)
        monkeypatch.setattr(svc.dashboard_svc, "load_rows", rows)
        monkeypatch.setattr(svc, "_details", details)
        monkeypatch.setattr(svc, "_active_restrictions", no_restrictions)
        monkeypatch.setattr(svc.restriction_svc, "create_restriction", forbidden)
        out = asyncio.run(svc.list_warnings(object()))  # type: ignore[arg-type]
        AttendanceWarnings.model_validate(out)
        assert len(out["items"]) == 1
        assert out["items"][0]["restricted"] is False


class TestConfirmSchema:
    def test_otgan_muddat(self) -> None:
        with pytest.raises(ValidationError):
            AttendanceWarningConfirm(
                assignment_ids=[uuid4()], ends_at=datetime.now(UTC) - timedelta(hours=1)
            )

    def test_bosh_royxat(self) -> None:
        with pytest.raises(ValidationError):
            AttendanceWarningConfirm(assignment_ids=[])

    def test_zonasiz_vaqt_toshkent(self) -> None:
        future = (datetime.now(UTC) + timedelta(days=3)).replace(tzinfo=None)
        c = AttendanceWarningConfirm(assignment_ids=[uuid4()], ends_at=future)
        assert c.ends_at is not None and c.ends_at.utcoffset() == timedelta(hours=5)
