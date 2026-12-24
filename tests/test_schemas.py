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
    assert forecast.term_structure is None
    assert forecast.fundamentals is None


def test_forecast_accepts_optional_curve_and_fundamentals():
    payload = _forecast(
        term_structure={
            "status": "ok",
            "as_of": date(2026, 1, 3),
            "points": [
                {
                    "contract": "ZCH26",
                    "label": "Mar 2026",
                    "delivery_month": "2026-03",
                    "month_code": "H",
                    "price": 403.0,
                    "spread_vs_front_cents": 0.0,
                    "spread_vs_front_pct": 0.0,
                    "crop": "old_crop",
                },
                {
                    "contract": "ZCZ26",
                    "label": "Dec 2026",
                    "delivery_month": "2026-12",
                    "month_code": "Z",
                    "price": 430.0,
                    "spread_vs_front_cents": 27.0,
                    "spread_vs_front_pct": 6.7,
                    "crop": "new_crop",
                },
            ],
            "front_contract": "ZCH26",
            "deferred_contract": "ZCZ26",
            "front_to_12m_spread_cents": 27.0,
            "front_to_12m_spread_pct": 6.7,
            "structure": "contango",
            "old_crop_contract": "ZCH26",
            "new_crop_contract": "ZCZ26",
            "old_new_spread_cents": -27.0,
            "old_new_spread_pct": -6.7,
        },
        fundamentals={
            "status": "ok",
            "report_date": date(2026, 1, 1),
            "report_label": "January 2026",
            "unit": "Million Bushels",
            "years": [],
            "old_crop": {
                "market_year": "2025/26",
                "crop": "old_crop",
                "production": 17000.0,
                "exports": 3000.0,
                "total_use": 16000.0,
                "ending_stocks": 2000.0,
                "stocks_to_use_pct": 12.5,
                "export_share_pct": 18.75,
            },
            "new_crop": None,
            "prior": None,
        },
    )
    forecast = ForecastResponse(**payload)
    assert forecast.term_structure is not None
    assert forecast.term_structure.structure == "contango"
    assert forecast.fundamentals is not None
    assert forecast.fundamentals.old_crop.stocks_to_use_pct == 12.5
