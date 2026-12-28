# pipeline/sources/cftc.py
"""CFTC Disaggregated Commitments of Traders, corn futures-only (002602).

Keyless Socrata public reporting API. Reports are as-of Tuesday and published
Friday; `available_date` is the Friday join key so a Tuesday as-of merge cannot
see a report three days before it was public.

Legacy noncommercial fields (`noncomm_long` / `noncomm_short`) are kept as
aliases of managed-money positions so older panel readers still resolve.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import requests

CONTRACT_CODE = "002602"
SOCRATA_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
PAGE_SIZE = 1000
# Tuesday as-of reports publish Friday. Holiday weeks can shift the as-of
# date to Monday or Wednesday; join on Friday of the report week.
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
CACHE_PATH = RAW_DIR / "cftc_disagg_corn_002602.csv"

SOCRATA_RENAME = {
    "report_date_as_yyyy_mm_dd": "report_date",
    "open_interest_all": "open_interest",
    "m_money_positions_long_all": "mm_long",
    "m_money_positions_short_all": "mm_short",
    "prod_merc_positions_long": "prod_long",
    "prod_merc_positions_short": "prod_short",
}
VALUE_COLS = [
    "open_interest",
    "mm_long",
    "mm_short",
    "prod_long",
    "prod_short",
]


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (compatible; openag-risk-twin/0.1)",
            "Accept": "application/json",
        }
    )
    return session


def _paginate(session: requests.Session, start: str | None = None) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    where = f"cftc_contract_market_code='{CONTRACT_CODE}'"
    if start:
        where += f" AND report_date_as_yyyy_mm_dd>='{start}'"
    while True:
        params = {
            "$where": where,
            "$order": "report_date_as_yyyy_mm_dd ASC",
            "$limit": PAGE_SIZE,
            "$offset": offset,
        }
        response = session.get(SOCRATA_URL, params=params, timeout=60)
        response.raise_for_status()
        page = response.json()
        if not page:
            break
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return rows


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """Coerce Socrata or cached rows onto the warehouse schema."""
    empty_cols = ["report_date", "available_date", *VALUE_COLS]
    if raw is None or raw.empty:
        return pd.DataFrame(columns=empty_cols)
    frame = raw.rename(columns=SOCRATA_RENAME).copy()
    needed = ["report_date", *VALUE_COLS]
    missing = [c for c in needed if c not in frame.columns]
    if missing:
        raise ValueError(f"CFTC disaggregated missing columns: {missing}")
    out = frame[needed].copy()
    out["report_date"] = pd.to_datetime(out["report_date"], errors="coerce")
    for col in VALUE_COLS:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["report_date", "open_interest"])
    out = out[out["open_interest"] > 0]
    weekday = out["report_date"].dt.weekday  # Monday=0 ... Friday=4
    out["available_date"] = out["report_date"] + pd.to_timedelta(
        (4 - weekday) % 7, unit="D"
    )
    out["noncomm_long"] = out["mm_long"]
    out["noncomm_short"] = out["mm_short"]
    out["comm_long"] = out["prod_long"]
    out["comm_short"] = out["prod_short"]
    return (
        out.sort_values("report_date")
        .drop_duplicates("report_date", keep="last")
        .reset_index(drop=True)
    )


def _read_cache() -> pd.DataFrame | None:
    if not CACHE_PATH.exists():
        return None
    cached = pd.read_csv(CACHE_PATH)
    if cached.empty:
        return None
    return normalize(cached)


def _write_cache(df: pd.DataFrame) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(CACHE_PATH, index=False)


def fetch(year: int | None = None) -> pd.DataFrame:
    """Latest corn disaggregated rows. `year` filters the full history."""
    df = fetch_all()
    if year is None:
        year = date.today().year
    return df[df["report_date"].dt.year == year].reset_index(drop=True)


def fetch_all(start_year: int = 2006, download: bool = True) -> pd.DataFrame:
    """Full disaggregated corn history, cache-first when download is False."""
    cached = _read_cache()
    if not download and cached is not None:
        return cached[cached["report_date"].dt.year >= start_year].reset_index(drop=True)

    try:
        session = _session()
        raw = pd.DataFrame(_paginate(session, start=f"{start_year}-01-01"))
        df = normalize(raw)
        if df.empty:
            raise ValueError("CFTC Socrata returned no corn disaggregated rows")
        _write_cache(df)
        return df
    except Exception:
        if cached is not None:
            return cached[cached["report_date"].dt.year >= start_year].reset_index(
                drop=True
            )
        raise


def validate(df: pd.DataFrame) -> None:
    if df is None or df.empty:
        raise ValueError("CFTC COT returned no corn rows")
    cols = set(df.columns)
    disagg = {"report_date", "open_interest", "mm_long", "mm_short"}
    legacy = {"report_date", "open_interest", "noncomm_long", "noncomm_short"}
    if disagg - cols and legacy - cols:
        raise ValueError(f"CFTC missing columns: {disagg - cols}")
