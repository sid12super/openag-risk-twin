import pandas as pd

from pipeline.sources import cross_market


def test_validate_requires_three_closes():
    df = pd.DataFrame(
        {
            "Date": [pd.Timestamp("2026-12-01")],
            "cl_close": [70.0],
            "dx_close": [100.0],
            "brl_close": [5.4],
        }
    )
    cross_market.validate(df)


def test_validate_rejects_empty():
    try:
        cross_market.validate(pd.DataFrame())
    except ValueError:
        return
    raise AssertionError("expected ValueError")
