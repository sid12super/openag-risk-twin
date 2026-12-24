from datetime import date

import pytest
from pydantic import ValidationError

from backend.schemas import ForecastResponse, Interval80, Regime


def _history(n: int = 3):
    return [
        {"date": date(2026, 1, d), "close": 400.0 + d}
        for d in range(1, n + 1)
    ]


def _forecast(**overrides):
    payload = {
        "as_of": date(2026, 1, 3),
        "horizon_days": 30,
        "last_price": 403.0,
        "point": 403.0,
        "interval_80": {"low": 380.0, "high": 430.0},
        "regime": {"label": "low_23_26", "vol_pct": 55.0},
        "history": _history(),
    }
    payload.update(overrides)
    return payload


def test_interval_must_be_ordered():
    with pytest.raises(ValidationError):
        Interval80(low=10.0, high=10.0)


def test_vol_pct_rejects_unit_interval_overflow():
    with pytest.raises(ValidationError):
        Regime(label="low_23_26", vol_pct=120.0)


def test_forecast_rejects_cone_date_mismatch():
    with pytest.raises(ValidationError, match="history tail date"):
        ForecastResponse(**_forecast(as_of=date(2026, 1, 2)))


def test_forecast_rejects_point_outside_band():
    with pytest.raises(ValidationError, match="outside interval"):
        ForecastResponse(**_forecast(point=500.0))


def test_forecast_rejects_duplicate_history_dates():
    history = [
        {"date": date(2026, 1, 1), "close": 401.0},
        {"date": date(2026, 1, 1), "close": 402.0},
        {"date": date(2026, 1, 3), "close": 403.0},
    ]
    with pytest.raises(ValidationError, match="strictly ascending"):
        ForecastResponse(**_forecast(history=history))


def test_forecast_accepts_coherent_payload():
    forecast = ForecastResponse(**_forecast())
    assert forecast.history[-1].close == forecast.last_price
    assert forecast.interval_80.low < forecast.interval_80.high
