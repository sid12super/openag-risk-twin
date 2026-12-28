# pipeline/sources/cross_market.py
"""Cross-market closes: crude oil, US dollar index, Brazilian real.

`CL=F` settled at -37.63 on 2020-04-20, so downstream features must not take
log returns of crude. This module stores raw closes; feature engineering uses
clipped percent changes and first differences.
"""

from __future__ import annotations

import pandas as pd
import yfinance as yf

TICKERS = {
    "CL=F": "cl_close",
    "DX-Y.NYB": "dx_close",
    "BRL=X": "brl_close",
}
EXPECTED = {"Date", *TICKERS.values()}


def fetch(period: str = "max") -> pd.DataFrame:
    frames = []
    for ticker, col in TICKERS.items():
        raw = yf.download(
            ticker, period=period, interval="1d", auto_adjust=False, progress=False
        )
        if raw is None or raw.empty:
            series = pd.Series(dtype="float", name=col)
        else:
            raw = raw.copy()
            if "Date" not in raw.columns:
                raw = raw.reset_index()
            raw.columns = [
                c[0] if isinstance(c, tuple) else c for c in raw.columns
            ]
            series = pd.to_numeric(raw["Close"], errors="coerce")
            series.index = pd.to_datetime(raw["Date"])
            series.name = col
        frames.append(series)
    out = pd.concat(frames, axis=1).sort_index()
    out = out.rename_axis("Date").reset_index()
    return out


def validate(df: pd.DataFrame) -> None:
    if df is None or df.empty:
        raise ValueError("cross-market download returned no rows")
    missing = EXPECTED - set(df.columns)
    if missing:
        raise ValueError(f"cross-market missing columns: {missing}")
    if df["cl_close"].dropna().empty:
        raise ValueError("CL=F close series is empty")
