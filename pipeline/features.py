"""Causal feature blocks for the 30-day corn interval model.

Vanilla (8) is the live v1 set. Candidate blocks are engineered here so the
walk-forward lift test and, if a challenger is promoted, generate_forecast
share one definition. No feature uses information after the row date.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

H = 30

FEATURES_VANILLA = [
    "ret_1",
    "ret_5",
    "ret_10",
    "ret_21",
    "ret_63",
    "vol_21",
    "sin_doy",
    "cos_doy",
]

FEATURES_VOL = [
    "vol_ratio_5_63",
    "semivol_down_21",
    "parkinson_21",
    "garman_klass_21",
    "drawdown_63",
    "drawdown_252",
]

FEATURES_CROSS = [
    "cl_ret_21",
    "cl_diff_21",
    "dx_ret_21",
    "brl_ret_21",
]

FEATURES_COT = [
    "mm_net_pct_oi",
    "prod_net_pct_oi",
    "mm_net_pct_oi_chg_4w",
    "prod_net_pct_oi_chg_4w",
]

FEATURES_EIA = [
    "ethanol_prod_mbpd",
    "ethanol_stocks_mbbl",
    "ethanol_prod_chg_4w",
    "ethanol_stocks_chg_4w",
]

# Pre-specified orthogonal add-ons for the tuning pass. Not a searched set.
# mm_z_252 is a causal 252-day rolling z-score of the already-lagged COT print.
FEATURE_MM_Z = "mm_z_252"
FEATURE_VOL_RATIO = "vol_ratio_5_63"
FEATURES_COMBO = FEATURES_VANILLA + FEATURES_CROSS + FEATURES_EIA

FEATURE_BLOCKS = {
    "baseline": FEATURES_VANILLA,
    "vol": FEATURES_VANILLA + FEATURES_VOL,
    "cross": FEATURES_VANILLA + FEATURES_CROSS,
    "cot": FEATURES_VANILLA + FEATURES_COT,
    "eia": FEATURES_VANILLA + FEATURES_EIA,
}

# Floor used only for crude percent-change features. CL=F printed -37.63 on
# 2020-04-20; clipping at $1 keeps the return finite without inventing a log.
CRUDE_PRICE_FLOOR = 1.0


def _numeric(series: pd.Series | None, index: pd.Index) -> pd.Series:
    if series is None:
        return pd.Series(np.nan, index=index, dtype="float")
    return pd.to_numeric(series, errors="coerce")


def add_target(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["y"] = np.log(out["Close"].shift(-H)) - np.log(out["Close"])
    return out


def add_vanilla(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    close = _numeric(out["Close"], out.index)
    for lag in [1, 5, 10, 21, 63]:
        out[f"ret_{lag}"] = np.log(close) - np.log(close.shift(lag))
    if "rolling_vol" in out.columns:
        out["vol_21"] = out["rolling_vol"]
    else:
        log_ret = np.log(close).diff()
        out["vol_21"] = log_ret.rolling(21).std() * np.sqrt(252)
    doy = out.index.dayofyear
    out["sin_doy"] = np.sin(2 * np.pi * doy / 365.25)
    out["cos_doy"] = np.cos(2 * np.pi * doy / 365.25)
    return out


def add_vol_structure(df: pd.DataFrame) -> pd.DataFrame:
    """OHLCV volatility structure and skew. Requires High/Low when available."""
    out = df.copy()
    close = _numeric(out["Close"], out.index)
    high = _numeric(out["High"], out.index) if "High" in out.columns else close
    low = _numeric(out["Low"], out.index) if "Low" in out.columns else close
    open_ = _numeric(out["Open"], out.index) if "Open" in out.columns else close
    log_ret = np.log(close).diff()

    vol_5 = log_ret.rolling(5).std() * np.sqrt(252)
    vol_63 = log_ret.rolling(63).std() * np.sqrt(252)
    out["vol_5"] = vol_5
    out["vol_63"] = vol_63
    out["vol_ratio_5_63"] = vol_5 / vol_63.replace(0, np.nan)

    downside = log_ret.clip(upper=0.0)
    out["semivol_down_21"] = downside.rolling(21).std() * np.sqrt(252)

    log_hl = np.log(high / low.replace(0, np.nan))
    parkinson = np.sqrt((log_hl**2) / (4.0 * np.log(2.0)))
    out["parkinson_21"] = parkinson.rolling(21).mean() * np.sqrt(252)

    log_co = np.log(close / open_.replace(0, np.nan))
    gk = 0.5 * (log_hl**2) - (2.0 * np.log(2.0) - 1.0) * (log_co**2)
    out["garman_klass_21"] = np.sqrt(gk.clip(lower=0.0).rolling(21).mean()) * np.sqrt(252)

    high_63 = close.rolling(63, min_periods=21).max()
    high_252 = close.rolling(252, min_periods=63).max()
    out["drawdown_63"] = close / high_63 - 1.0
    out["drawdown_252"] = close / high_252 - 1.0
    return out


def add_cross_market(df: pd.DataFrame) -> pd.DataFrame:
    """Cross-market returns. Crude uses clipped pct-change and first difference."""
    out = df.copy()
    cl = _numeric(out["cl_close"], out.index) if "cl_close" in out.columns else pd.Series(np.nan, index=out.index)
    dx = _numeric(out["dx_close"], out.index) if "dx_close" in out.columns else pd.Series(np.nan, index=out.index)
    brl = _numeric(out["brl_close"], out.index) if "brl_close" in out.columns else pd.Series(np.nan, index=out.index)

    cl_safe = cl.clip(lower=CRUDE_PRICE_FLOOR)
    out["cl_ret_21"] = cl_safe.pct_change(21)
    out["cl_diff_21"] = cl.diff(21)
    out["dx_ret_21"] = dx.pct_change(21)
    # BRL=X is USD per BRL on Yahoo in some vintages and BRL per USD in others;
    # percent change is sign-consistent enough for a tree split either way, and
    # the series is as-of aligned onto the CBOT calendar before this transform.
    out["brl_ret_21"] = brl.pct_change(21)
    return out


def add_cot_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in FEATURES_COT:
        if col not in out.columns:
            out[col] = np.nan
    mm = _numeric(out["mm_net_pct_oi"], out.index)
    roll_mean = mm.rolling(252, min_periods=63).mean()
    roll_std = mm.rolling(252, min_periods=63).std()
    out[FEATURE_MM_Z] = (mm - roll_mean) / roll_std.replace(0, np.nan)
    return out


def add_eia_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    prod = (
        _numeric(out["ethanol_prod_mbpd"], out.index)
        if "ethanol_prod_mbpd" in out.columns
        else pd.Series(np.nan, index=out.index)
    )
    stocks = (
        _numeric(out["ethanol_stocks_mbbl"], out.index)
        if "ethanol_stocks_mbbl" in out.columns
        else pd.Series(np.nan, index=out.index)
    )
    out["ethanol_prod_mbpd"] = prod
    out["ethanol_stocks_mbbl"] = stocks
    if "ethanol_prod_chg_4w" not in out.columns:
        out["ethanol_prod_chg_4w"] = prod.diff(20)
    if "ethanol_stocks_chg_4w" not in out.columns:
        out["ethanol_stocks_chg_4w"] = stocks.diff(20)
    return out


def engineer_features(panel: pd.DataFrame) -> pd.DataFrame:
    """Add target + every candidate feature block to a dated panel."""
    df = panel.copy()
    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.set_index("Date")
    df = df.sort_index()
    df = add_target(df)
    df = add_vanilla(df)
    df = add_vol_structure(df)
    df = add_cross_market(df)
    df = add_cot_features(df)
    df = add_eia_features(df)
    return df


def block_features(name: str, extra_blocks: list[str] | None = None) -> list[str]:
    if name == "combo":
        features = list(FEATURES_VANILLA)
        mapping = {
            "vol": FEATURES_VOL,
            "cross": FEATURES_CROSS,
            "cot": FEATURES_COT,
            "eia": FEATURES_EIA,
        }
        for block in extra_blocks or []:
            features.extend(mapping[block])
        return features
    return list(FEATURE_BLOCKS[name])
