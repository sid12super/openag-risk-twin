from datetime import date

import pandas as pd
import pytest

from pipeline.sources import curve_yf


def test_upcoming_contracts_skip_expired_december():
    contracts = curve_yf.upcoming_contracts(date(2026, 12, 24))
    codes = [c["contract"] for c in contracts]
    assert codes == ["ZCH27", "ZCK27", "ZCN27", "ZCU27", "ZCZ27"]
    assert contracts[0]["yahoo"] == "ZCH27.CBT"
    assert contracts[0]["crop"] == "old_crop"
    assert contracts[-1]["crop"] == "new_crop"
    assert contracts[-1]["label"] == "Dec 2027"


def test_upcoming_contracts_include_nearby_before_expiry():
    contracts = curve_yf.upcoming_contracts(date(2026, 5, 1))
    assert contracts[0]["contract"] == "ZCK26"
    assert [c["month_code"] for c in contracts] == ["K", "N", "U", "Z", "H"]


def test_last_trade_date_is_business_day_before_15th():
    # 15 Mar 2026 is a Sunday → Friday 13th is the 15th's prior calendar day,
    # which is already a weekday.
    assert curve_yf.last_trade_date(2026, 3) == date(2026, 3, 13)
    # 15 Aug 2026 is a Saturday → prior calendar day is Friday 14th.
    assert curve_yf.last_trade_date(2026, 8) == date(2026, 8, 14)


def test_spread_math_and_contango_classification():
    as_of = date(2026, 12, 24)
    contracts = curve_yf.upcoming_contracts(as_of)
    quotes = {
        "ZCH27.CBT": 447.25,
        "ZCK27.CBT": 458.25,
        "ZCN27.CBT": 467.50,
        "ZCU27.CBT": 469.50,
        "ZCZ27.CBT": 485.00,
    }
    snap = curve_yf.build_snapshot(as_of=as_of, quotes=quotes, contracts=contracts)
    assert snap["status"] == "ok"
    assert snap["structure"] == "contango"
    assert snap["front_contract"] == "ZCH27"
    assert snap["deferred_contract"] == "ZCZ27"
    assert snap["front_to_12m_spread_cents"] == pytest.approx(37.75)
    assert snap["old_crop_contract"] == "ZCN27"
    assert snap["new_crop_contract"] == "ZCZ27"
    assert snap["old_new_spread_cents"] == pytest.approx(467.50 - 485.00)
    front = snap["points"][0]
    may = snap["points"][1]
    assert front["spread_vs_front_cents"] == 0
    assert may["spread_vs_front_cents"] == pytest.approx(11.00)
    assert may["spread_vs_front_pct"] == pytest.approx(11.00 / 447.25 * 100)


def test_backwardation_and_flat_thresholds():
    assert curve_yf.classify_structure(5.0) == "contango"
    assert curve_yf.classify_structure(-5.0) == "backwardation"
    assert curve_yf.classify_structure(0.4) == "flat"
    assert curve_yf.classify_structure(None) is None


def test_partial_quotes_do_not_crash():
    as_of = date(2026, 12, 24)
    contracts = curve_yf.upcoming_contracts(as_of)
    quotes = {
        "ZCH27.CBT": 447.25,
        "ZCK27.CBT": None,
        "ZCN27.CBT": 467.50,
        "ZCU27.CBT": None,
        "ZCZ27.CBT": 485.00,
    }
    snap = curve_yf.build_snapshot(as_of=as_of, quotes=quotes, contracts=contracts)
    assert snap["status"] == "partial"
    assert snap["points"][1]["price"] is None
    assert snap["old_new_spread_cents"] == pytest.approx(467.50 - 485.00)


def test_offline_fetcher_returns_unavailable():
    def boom(_tickers):
        raise RuntimeError("offline")

    snap = curve_yf.term_structure_snapshot(date(2026, 12, 24), quote_fetcher=boom)
    assert snap["status"] == "unavailable"
    df = curve_yf.fetch(date(2026, 12, 24), quote_fetcher=boom)
    curve_yf.validate(df)
    assert list(df["price"].isna()) == [True] * len(df)


def test_validate_accepts_empty_frame():
    curve_yf.validate(pd.DataFrame())
    with pytest.raises(ValueError, match="missing columns"):
        curve_yf.validate(pd.DataFrame({"foo": [1]}))
