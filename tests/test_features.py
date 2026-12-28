import numpy as np
import pandas as pd

from pipeline.features import (
    FEATURES_VANILLA,
    add_cross_market,
    add_vanilla,
    add_vol_structure,
    engineer_features,
)


def _ohlcv(n: int = 300) -> pd.DataFrame:
    idx = pd.bdate_range("2020-01-01", periods=n)
    close = pd.Series(400 + np.linspace(0, 20, n) + np.sin(np.arange(n) / 7), index=idx)
    high = close + 3
    low = close - 3
    open_ = close.shift(1).fillna(close.iloc[0])
    return pd.DataFrame(
        {
            "Open": open_,
            "High": high,
            "Low": low,
            "Close": close,
            "Volume": 1000,
            "rolling_vol": np.log(close).diff().rolling(21).std() * np.sqrt(252),
        },
        index=idx,
    )


def test_vanilla_feature_count_and_no_lookahead_shape():
    df = add_vanilla(_ohlcv())
    assert FEATURES_VANILLA == [
        "ret_1",
        "ret_5",
        "ret_10",
        "ret_21",
        "ret_63",
        "vol_21",
        "sin_doy",
        "cos_doy",
    ]
    assert df["ret_1"].iloc[0] != df["ret_1"].iloc[0]  # NaN
    assert df["ret_63"].iloc[62] != df["ret_63"].iloc[62]


def test_vol_structure_features_are_finite_after_warmup():
    df = add_vol_structure(_ohlcv())
    tail = df.iloc[260:]
    for col in [
        "vol_ratio_5_63",
        "semivol_down_21",
        "parkinson_21",
        "garman_klass_21",
        "drawdown_63",
        "drawdown_252",
    ]:
        assert tail[col].notna().all(), col
    assert (tail["drawdown_63"] <= 1e-12).all()
    assert (tail["vol_ratio_5_63"] > 0).all()


def test_crude_features_survive_negative_settlement():
    idx = pd.bdate_range("2020-04-01", periods=40)
    df = pd.DataFrame(
        {
            "cl_close": np.linspace(20, 18, 40),
            "dx_close": np.linspace(100, 101, 40),
            "brl_close": np.linspace(5.0, 5.2, 40),
        },
        index=idx,
    )
    # 2020-04-20 analogue: a negative crude print inside the window.
    df.iloc[15, df.columns.get_loc("cl_close")] = -37.63
    out = add_cross_market(df)
    assert np.isfinite(out["cl_ret_21"].iloc[-1])
    assert np.isfinite(out["cl_diff_21"].iloc[-1])
    # Log return would be non-finite around the negative print; we never take it.
    assert not np.isfinite(np.log(df["cl_close"]).diff().iloc[15])


def test_engineer_features_keeps_vanilla_columns():
    df = engineer_features(_ohlcv())
    for col in FEATURES_VANILLA:
        assert col in df.columns
    assert "y" in df.columns
