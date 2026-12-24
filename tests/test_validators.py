# tests/test_validators.py
import pandas as pd
import pytest
from pipeline.sources import cftc, curve_yf, drought, macro_fred, prices_yf, wasde


def test_prices_rejects_empty():
    with pytest.raises(Exception):
        prices_yf.validate(pd.DataFrame())


def test_prices_accepts_good():
    prices_yf.validate(
        pd.DataFrame(
            {"Open": [1], "High": [1], "Low": [1], "Close": [1], "Volume": [1]}
        )
    )


def test_wasde_requires_corn():
    df = pd.DataFrame(
        {
            "Commodity": ["Wheat"],
            "Attribute": ["x"],
            "Value": [1],
            "MarketYear": ["2026"],
            "ReportDate": ["May 2026"],
        }
    )
    with pytest.raises(Exception):
        wasde.validate(df)


def test_drought_requires_cols():
    with pytest.raises(Exception):
        drought.validate(pd.DataFrame({"foo": [1]}))


def test_cftc_rejects_empty():
    with pytest.raises(Exception):
        cftc.validate(pd.DataFrame())


def test_fred_requires_series():
    with pytest.raises(Exception):
        macro_fred.validate(pd.DataFrame({"usd_broad": [1.0]}))


def test_drought_accepts_good():
    drought.validate(pd.DataFrame({"mapDate": ["20260101"], "d0": [1], "d4": [0]}))


def test_curve_validate_accepts_empty():
    curve_yf.validate(pd.DataFrame())

