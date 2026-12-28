# pipeline/sources/macro_fred.py
"""FRED macro series: USD index, 10Y Treasury, energy proxy."""

import pandas as pd
from dotenv import load_dotenv
from fredapi import Fred

load_dotenv()  # picks up FRED_API_KEY from .env

SERIES = {
    "usd_broad": "DTWEXBGS",  # Nominal Broad U.S. Dollar Index
    "treasury_10y": "DGS10",  # 10-Year Treasury yield
    "wti_crude": "DCOILWTICO",  # WTI crude — energy proxy
}


def _from_api(start: str) -> pd.DataFrame:
    fred = Fred()
    df = pd.DataFrame(
        {
            name: fred.get_series(code, observation_start=start)
            for name, code in SERIES.items()
        }
    )
    return df.rename_axis("date").reset_index()


def _from_public_csv(start: str) -> pd.DataFrame:
    """Keyless FRED graph CSV fallback when FRED_API_KEY is unset."""
    frames = []
    for name, code in SERIES.items():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}"
        piece = pd.read_csv(url)
        date_col = "observation_date" if "observation_date" in piece.columns else piece.columns[0]
        value_col = code if code in piece.columns else piece.columns[1]
        piece = piece.rename(columns={date_col: "date", value_col: name})
        piece["date"] = pd.to_datetime(piece["date"], errors="coerce")
        piece[name] = pd.to_numeric(piece[name], errors="coerce")
        frames.append(piece[["date", name]].dropna(subset=["date"]))
    df = frames[0]
    for piece in frames[1:]:
        df = df.merge(piece, on="date", how="outer")
    df = df.sort_values("date")
    df = df[df["date"] >= pd.Timestamp(start)]
    return df.reset_index(drop=True)


def fetch(start: str = "2016-01-01") -> pd.DataFrame:
    try:
        return _from_api(start)
    except Exception:
        return _from_public_csv(start)


def validate(df: pd.DataFrame) -> None:
    if df.empty:
        raise ValueError("FRED returned no rows")
    missing = set(SERIES) - set(df.columns)
    if missing:
        raise ValueError(f"FRED missing series: {missing}")
