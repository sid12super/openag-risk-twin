# pipeline/sources/eia_ethanol.py
"""EIA weekly fuel-ethanol production and stocks, keyless .xls downloads.

EIA API v2 requires a key. The public hist_xls workbooks do not. Production
uses `W_EPOOXE_YOP_NUS_MBBLDw.xls` (note the trailing D). Week-ending Friday
figures are released the following Wednesday; `available_date` is that
Wednesday so the panel join cannot see a print before publication.
"""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
from curl_cffi import requests
from python_calamine import CalamineWorkbook

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
PROD_FILE = "W_EPOOXE_YOP_NUS_MBBLDw.xls"
STOCKS_FILE = "W_EPOOXE_SAE_NUS_MBBLw.xls"
PROD_URL = f"https://www.eia.gov/dnav/pet/hist_xls/{PROD_FILE}"
STOCKS_URL = f"https://www.eia.gov/dnav/pet/hist_xls/{STOCKS_FILE}"
PUBLISH_LAG_DAYS = 5  # Friday week-ending -> Wednesday release
EXPECTED = {"week_ending", "available_date", "ethanol_prod_mbpd", "ethanol_stocks_mbbl"}


def _download(url: str) -> bytes:
    response = requests.get(url, impersonate="chrome", timeout=60)
    response.raise_for_status()
    content = response.content
    if not content or content[:15].lstrip().startswith(b"<"):
        raise ValueError(f"EIA download was not an Excel workbook: {url}")
    return content


def _cache_path(filename: str) -> Path:
    return RAW_DIR / filename


def _read_or_download(url: str, filename: str, download: bool) -> bytes:
    path = _cache_path(filename)
    if path.exists() and not download:
        return path.read_bytes()
    if path.exists() and download:
        try:
            content = _download(url)
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            return content
        except Exception:
            return path.read_bytes()
    if not download:
        raise FileNotFoundError(f"EIA cache missing: {path}")
    content = _download(url)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def parse_eia_xls(content: bytes, value_name: str) -> pd.DataFrame:
    """Parse an EIA hist_xls workbook's Data 1 sheet into date/value rows."""
    workbook = CalamineWorkbook.from_filelike(io.BytesIO(content))
    sheet_name = "Data 1" if "Data 1" in workbook.sheet_names else workbook.sheet_names[-1]
    rows = workbook.get_sheet_by_name(sheet_name).to_python()
    records = []
    for row in rows:
        if not row or len(row) < 2:
            continue
        stamp, value = row[0], row[1]
        parsed = pd.to_datetime(stamp, errors="coerce")
        numeric = pd.to_numeric(value, errors="coerce")
        if pd.isna(parsed) or pd.isna(numeric):
            continue
        records.append({"week_ending": parsed, value_name: float(numeric)})
    if not records:
        raise ValueError(f"EIA workbook contained no dated {value_name} rows")
    frame = pd.DataFrame.from_records(records)
    frame["week_ending"] = pd.to_datetime(frame["week_ending"])
    return frame.sort_values("week_ending").drop_duplicates("week_ending", keep="last")


def fetch(download: bool = True) -> pd.DataFrame:
    prod = parse_eia_xls(
        _read_or_download(PROD_URL, PROD_FILE, download=download),
        "ethanol_prod_mbpd",
    )
    stocks = parse_eia_xls(
        _read_or_download(STOCKS_URL, STOCKS_FILE, download=download),
        "ethanol_stocks_mbbl",
    )
    merged = pd.merge(prod, stocks, on="week_ending", how="outer").sort_values(
        "week_ending"
    )
    merged["available_date"] = merged["week_ending"] + pd.Timedelta(days=PUBLISH_LAG_DAYS)
    return merged.reset_index(drop=True)


def validate(df: pd.DataFrame) -> None:
    if df is None or df.empty:
        raise ValueError("EIA ethanol returned no rows")
    missing = EXPECTED - set(df.columns)
    if missing:
        raise ValueError(f"EIA ethanol missing columns: {missing}")
    if df["ethanol_prod_mbpd"].dropna().empty or df["ethanol_stocks_mbbl"].dropna().empty:
        raise ValueError("EIA ethanol series are empty")
