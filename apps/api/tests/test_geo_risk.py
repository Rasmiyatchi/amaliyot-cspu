"""Soxta GPS kuzatuvi: o'lchovlar tavsifi va seriya belgilari (bazasiz)."""

from typing import Any

import pytest
from app.schemas.attendance import CheckInRequest
from app.services import geo_risk
from pydantic import ValidationError

T0 = 1_765_430_000_000.0  # ms, epoch


def _series(
    points: list[tuple[float, float, float | None]], step_ms: float = 1000
) -> list[dict[str, Any]]:
    return [
        {"lat": lat, "lng": lng, "acc": acc, "alt": 560.0, "speed": 0.0, "t": T0 + i * step_ms}
        for i, (lat, lng, acc) in enumerate(points)
    ]


#: Fake GPS: bir nuqta, bir xil aniqlik
FROZEN = _series([(41.469, 69.582, 5.0)] * 6)
#: "Titratish" rejimidagi Fake GPS: nuqta o'zgaradi, aniqlik o'zgarmaydi
JITTER_CONST_ACC = _series([(41.469 + i * 1e-5, 69.582 - i * 1e-5, 5.0) for i in range(6)])
#: Haqiqiy GPS: nuqta ham, aniqlik ham o'zgarib turadi
HONEST = _series(
    [
        (41.46901, 69.58203, 18.4),
        (41.46907, 69.58199, 12.9),
        (41.46904, 69.58208, 9.6),
        (41.46899, 69.58201, 8.1),
        (41.46902, 69.58204, 7.7),
    ]
)


def _flags(samples: list[dict[str, Any]]) -> list[str]:
    return geo_risk.series_flags(geo_risk.summarize_samples(samples))


class TestSeriesFlags:
    def test_frozen_series(self) -> None:
        meta = geo_risk.summarize_samples(FROZEN, T0 + 6000)
        assert meta is not None
        assert meta["n"] == 6
        assert meta["unique_points"] == 1
        assert meta["acc_distinct"] == 1
        assert meta["span_s"] == 5.0
        assert meta["spread_m"] == 0
        assert meta["age_s"] == 1.0
        assert geo_risk.series_flags(meta) == [geo_risk.FLAG_FROZEN]

    def test_constant_accuracy(self) -> None:
        assert _flags(JITTER_CONST_ACC) == [geo_risk.FLAG_CONST_ACC]

    def test_honest_gps_not_flagged(self) -> None:
        meta = geo_risk.summarize_samples(HONEST)
        assert meta is not None and meta["unique_points"] == 5 and meta["acc_distinct"] == 5
        assert meta["spread_m"] > 1
        assert geo_risk.series_flags(meta) == []

    def test_few_samples_not_flagged(self) -> None:
        # Sekin GPS'li halol talaba kam o'lchov beradi — ma'lumot yetarli emas, belgi yo'q
        assert _flags(FROZEN[:3]) == []

    def test_short_span_not_flagged(self) -> None:
        assert _flags(_series([(41.469, 69.582, 5.0)] * 6, step_ms=200)) == []

    def test_without_samples(self) -> None:
        assert geo_risk.summarize_samples(None) is None
        assert geo_risk.summarize_samples([]) is None
        assert geo_risk.series_flags(None) == []


class TestSampleCleaning:
    def test_same_fix_twice_counted_once(self) -> None:
        meta = geo_risk.summarize_samples([FROZEN[0], dict(FROZEN[0]), FROZEN[1]])
        assert meta is not None and meta["n"] == 2

    def test_invalid_samples_dropped(self) -> None:
        raw: list[Any] = [
            {"lat": float("nan"), "lng": 69.5, "t": T0},
            {"lat": 91.0, "lng": 69.5, "t": T0},
            {"lat": "41.4", "lng": 69.5, "t": T0},
            {"lat": True, "lng": 69.5, "t": T0},
            "not a sample",
            {"lat": 41.469, "lng": 69.582, "acc": -3.0, "alt": float("inf"), "t": T0 + 1000},
        ]
        meta = geo_risk.summarize_samples(raw)
        assert meta is not None
        assert meta["n"] == 1
        assert meta["acc_min"] is None
        assert meta["alt_n"] == 0
        assert geo_risk.summarize_samples([{"lat": None, "lng": None}]) is None
        assert geo_risk.summarize_samples("41.469,69.582") is None

    def test_sample_limit(self) -> None:
        many = _series([(41.469 + i * 1e-6, 69.582, 5.0 + i) for i in range(100)])
        meta = geo_risk.summarize_samples(many)
        assert meta is not None and meta["n"] == geo_risk.MAX_SAMPLES


class TestEvaluatePayload:
    def test_no_samples(self) -> None:
        assert geo_risk.evaluate_payload({"lat": 41.469, "lng": 69.582}) == (None, None)

    def test_meta_without_flags(self) -> None:
        meta, flags = geo_risk.evaluate_payload({"geo_samples": HONEST, "client_time": T0 + 5000})
        assert meta is not None and meta["n"] == 5
        assert flags is None

    def test_frozen(self) -> None:
        meta, flags = geo_risk.evaluate_payload({"geo_samples": FROZEN})
        assert meta is not None and flags == [geo_risk.FLAG_FROZEN]

    def test_never_breaks_attendance(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def boom(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("kutilmagan")

        monkeypatch.setattr(geo_risk, "summarize_samples", boom)
        assert geo_risk.evaluate_payload({"geo_samples": FROZEN}) == (None, None)


class TestCheckInRequest:
    def test_samples_accepted_with_nulls(self) -> None:
        req = CheckInRequest(
            lat=41.469,
            lng=69.582,
            accuracy_m=7.5,
            geo_samples=[{"lat": 41.469, "lng": 69.582, "acc": None, "heading": None, "t": T0}],
            client_time=T0 + 1000,
        )
        assert req.geo_samples is not None and req.geo_samples[0].acc is None

    def test_old_client_without_samples(self) -> None:
        assert CheckInRequest(lat=41.469, lng=69.582).geo_samples is None

    def test_too_many_samples_rejected(self) -> None:
        with pytest.raises(ValidationError):
            CheckInRequest(geo_samples=[{"lat": 41.469, "lng": 69.582}] * 61)
