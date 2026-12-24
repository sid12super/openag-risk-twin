# pipeline/sources/wasde.py
"""USDA WASDE source: monthly CSV, filtered to corn (long/tidy format).

Cache-first: reads data/raw/ if present (local dev — usda.gov blocks direct hits here),
else downloads and caches (CI path). Normal months: oce-wasde-report-data-YYYY-MM.csv;
reposted months carry a version suffix, e.g. ...-2026-05-V2.csv.

Also extracts the US corn annual balance sheet used as dashboard context:
production, exports, total use, ending stocks, stocks-to-use, export share,
and month-over-month revisions. These figures are not model features.
"""

import io
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from curl_cffi import requests

BASE = (
    "https://www.usda.gov/sites/default/files/documents/"
    "oce-wasde-report-data-{year}-{month:02d}.csv"
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; openag-risk-twin/0.1)",
    "Referer": "https://www.usda.gov/historical-wasde-report-data-3",
}
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
EXPECTED = {"Commodity", "Attribute", "Value", "MarketYear", "ReportDate"}


def url_for(year: int, month: int) -> str:
    return BASE.format(year=year, month=month)


def fetch(year: int | None = None, month: int | None = None) -> pd.DataFrame:
    """Single month, cache-first with version fallback (used by healthcheck).

    Defaults to the current month and walks backward up to 6 months so a
    healthcheck is not pinned to a stale hardcoded report.
    """
    today = date.today()
    year = today.year if year is None else year
    month = today.month if month is None else month

    for _ in range(6):
        df = _read_or_download(year, month, download=True)
        if df is not None:
            return df
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    raise ValueError(
        f"WASDE unavailable for the latest 6 months ending {today:%Y-%m} "
        "(tried base + -V2/-V3)"
    )


def validate(df: pd.DataFrame) -> None:
    if df.empty:
        raise ValueError("WASDE returned no rows")
    missing = EXPECTED - set(df.columns)
    if missing:
        raise ValueError(f"WASDE missing columns: {missing}")
    if not df["Commodity"].astype(str).str.contains("corn", case=False).any():
        raise ValueError("no corn rows in WASDE data")


def cached_paths(year: int, month: int) -> list[Path]:
    return sorted(RAW_DIR.glob(f"oce-wasde-report-data-{year}-{month:02d}*.csv"))


def month_is_cached(year: int, month: int) -> bool:
    return bool(cached_paths(year, month))


def _looks_like_wasde_csv(text: str) -> bool:
    head = text[:200] if text else ""
    return "WasdeNumber" in head and "ReportDate" in head


def _read_or_download(year, month, download=True):
    cached = cached_paths(year, month)
    if cached:
        return pd.read_csv(cached[-1])
    if not download:
        return None  # cache-only: skip, no network
    base = url_for(year, month).removesuffix(".csv")
    for suffix in ("", "-V2", "-V3"):
        try:
            r = requests.get(base + suffix + ".csv", impersonate="chrome", timeout=30)
            r.raise_for_status()
        except Exception:  # was: except requests.RequestException
            continue
        if not _looks_like_wasde_csv(r.text):
            continue
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        (RAW_DIR / f"oce-wasde-report-data-{year}-{month:02d}{suffix}.csv").write_text(
            r.text
        )
        return pd.read_csv(io.StringIO(r.text))
    return None


def download_month(year: int, month: int) -> Path | None:
    """Download one WASDE month if it is not already cached.

    Returns the cached or newly written path, or None if every URL variant failed.
    """
    existing = cached_paths(year, month)
    if existing:
        return existing[-1]
    df = _read_or_download(year, month, download=True)
    if df is None:
        return None
    written = cached_paths(year, month)
    return written[-1] if written else None


def latest_cached_report(raw_dir: Path | None = None) -> tuple[date, Path] | None:
    """Newest cached WASDE month, using ReleaseDate when the CSV has one."""
    root = raw_dir or RAW_DIR
    files = sorted(root.glob("oce-wasde-report-data-*.csv"))
    if not files:
        return None
    newest = files[-1]
    stamp = None
    try:
        frame = pd.read_csv(newest, usecols=lambda c: c in {"ReleaseDate", "ReportDate"})
        if "ReleaseDate" in frame.columns and frame["ReleaseDate"].notna().any():
            stamp = pd.to_datetime(frame["ReleaseDate"].iloc[0], errors="coerce")
        elif "ReportDate" in frame.columns and frame["ReportDate"].notna().any():
            stamp = pd.to_datetime(frame["ReportDate"].iloc[0], format="%B %Y", errors="coerce")
    except Exception:
        stamp = None
    if stamp is None or pd.isna(stamp):
        # Filename: oce-wasde-report-data-YYYY-MM[-V2].csv
        parts = newest.stem.replace("oce-wasde-report-data-", "").split("-")
        try:
            stamp = datetime(int(parts[0]), int(parts[1]), 12)
        except (IndexError, ValueError):
            return None
    return stamp.date(), newest


STALE_AFTER_DAYS = 40


def cache_age_days(today: date | None = None, raw_dir: Path | None = None) -> int | None:
    latest = latest_cached_report(raw_dir)
    if latest is None:
        return None
    today = today or date.today()
    return (today - latest[0]).days


def cache_is_stale(
    today: date | None = None,
    raw_dir: Path | None = None,
    max_age_days: int = STALE_AFTER_DAYS,
) -> bool:
    age = cache_age_days(today=today, raw_dir=raw_dir)
    return age is None or age > max_age_days


def fetch_all(start_year=2021, download=True):
    today, frames = date.today(), []
    for year in range(start_year, today.year + 1):
        for month in range(1, 13):
            if year == today.year and month > today.month:
                break
            df = _read_or_download(year, month, download=download)
            if df is None:
                print(f"  wasde {year}-{month:02d}: missing from cache", flush=True)
                continue
            print(
                f"  wasde {year}-{month:02d}: {len(df):,} rows", flush=True
            )  # visibility
            frames.append(
                df[
                    df["Commodity"]
                    .astype(str)
                    .str.contains("corn", case=False, na=False)
                ]
            )
    if not frames:
        raise ValueError("no WASDE in data/raw/ — populate it first")
    return pd.concat(frames, ignore_index=True)


# --- US corn balance sheet (dashboard context; not a model feature) ----------

US_CORN_TITLE = "U.S. Feed Grain and Corn Supply and Use"
BALANCE_ATTRS = {
    "Production": "production",
    "Exports": "exports",
    "Use, Total": "total_use",
    "Domestic, Total": "domestic_use",
    "Ending Stocks": "ending_stocks",
}
REVISION_FIELDS = ("production", "exports", "total_use", "ending_stocks")
BUSHEL_UNIT = "Million Bushels"


def _parse_report_date(value):
    if pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    for fmt in ("%B %Y", "%b %Y", "%Y-%m-%d"):
        try:
            return pd.Timestamp(datetime.strptime(text, fmt))
        except ValueError:
            continue
    parsed = pd.to_datetime(text, errors="coerce")
    return parsed if not pd.isna(parsed) else pd.NaT


def _market_year_start(market_year: str) -> int | None:
    text = str(market_year).strip()
    if "/" not in text:
        return None
    head = text.split("/", 1)[0]
    try:
        return int(head)
    except ValueError:
        return None


def classify_crop(market_year: str, report_dt: pd.Timestamp) -> str:
    """Tag a WASDE MarketYear as prior, old_crop, or new_crop.

    Corn's marketing year starts 1 Sep. Before September the current
    (old-crop) year is the one that started last September; from May USDA
    also publishes the next (new-crop) year. From September the just-started
    year is current.
    """
    start = _market_year_start(market_year)
    if start is None or pd.isna(report_dt):
        return "prior"
    year, month = int(report_dt.year), int(report_dt.month)
    current_start = year if month >= 9 else year - 1
    if start == current_start:
        return "old_crop"
    if start == current_start + 1:
        return "new_crop"
    return "prior"


def _us_corn_annual(wasde_raw: pd.DataFrame) -> pd.DataFrame:
    """US corn annual rows from the domestic feed-grain balance sheet."""
    if wasde_raw is None or wasde_raw.empty:
        return pd.DataFrame()
    w = wasde_raw.copy()
    needed = {"Commodity", "Attribute", "Value", "MarketYear", "ReportDate", "Region"}
    if needed - set(w.columns):
        return pd.DataFrame()

    mask = (
        w["Commodity"].astype(str).str.contains("corn", case=False, na=False)
        & w["Region"].astype(str).str.contains("United States", case=False, na=False)
        & w["MarketYear"].astype(str).str.contains("/", na=False)
        & w["Attribute"].astype(str).str.strip().isin(BALANCE_ATTRS)
    )
    if "ReportTitle" in w.columns:
        title_mask = w["ReportTitle"].astype(str).str.contains(
            US_CORN_TITLE, case=False, na=False
        )
        if title_mask.any():
            mask = mask & title_mask
    if "AnnualQuarterFlag" in w.columns:
        mask = mask & w["AnnualQuarterFlag"].astype(str).str.contains(
            "Annual", case=False, na=False
        )
    if "Unit" in w.columns:
        # Prefer million-bushel US rows; "Bushels" alone is the yield unit.
        unit_mask = w["Unit"].astype(str).str.contains(
            "Million Bushel", case=False, na=False
        )
        if unit_mask.any():
            mask = mask & unit_mask

    rows = w.loc[mask].copy()
    if rows.empty:
        return rows
    rows["ReportDate"] = rows["ReportDate"].map(_parse_report_date)
    rows["Value"] = pd.to_numeric(rows["Value"], errors="coerce")
    rows["attr"] = rows["Attribute"].astype(str).str.strip().map(BALANCE_ATTRS)
    rows = rows.dropna(subset=["ReportDate", "attr"])
    return rows


def extract_balance_sheet(wasde_raw: pd.DataFrame) -> pd.DataFrame:
    """Tidy US corn annual balance sheet, one row per report × MarketYear."""
    rows = _us_corn_annual(wasde_raw)
    empty_cols = [
        "report_date",
        "report_label",
        "market_year",
        "crop",
        "proj_est_flag",
        "production",
        "domestic_use",
        "exports",
        "total_use",
        "ending_stocks",
        "stocks_to_use_pct",
        "export_share_pct",
        "unit",
    ]
    if rows.empty:
        return pd.DataFrame(columns=empty_cols)

    pivot = (
        rows.pivot_table(
            index=["ReportDate", "MarketYear"],
            columns="attr",
            values="Value",
            aggfunc="last",
        )
        .reset_index()
        .rename(columns={"ReportDate": "report_date", "MarketYear": "market_year"})
    )
    for col in ("production", "domestic_use", "exports", "total_use", "ending_stocks"):
        if col not in pivot.columns:
            pivot[col] = pd.NA
        pivot[col] = pd.to_numeric(pivot[col], errors="coerce")

    if "ProjEstFlag" in rows.columns:
        flags = (
            rows.groupby(["ReportDate", "MarketYear"], as_index=False)["ProjEstFlag"]
            .last()
            .rename(columns={"ReportDate": "report_date", "MarketYear": "market_year"})
        )
        pivot = pivot.merge(flags, on=["report_date", "market_year"], how="left")
        pivot["proj_est_flag"] = (
            pivot["ProjEstFlag"].astype(str).str.strip().replace({"": pd.NA, "nan": pd.NA})
        )
        pivot = pivot.drop(columns=["ProjEstFlag"])
    else:
        pivot["proj_est_flag"] = pd.NA

    fallback_use = pivot["domestic_use"] + pivot["exports"]
    pivot["total_use"] = pivot["total_use"].fillna(fallback_use)

    use = pd.to_numeric(pivot["total_use"], errors="coerce")
    stocks = pd.to_numeric(pivot["ending_stocks"], errors="coerce")
    exports = pd.to_numeric(pivot["exports"], errors="coerce")
    pivot["stocks_to_use_pct"] = (stocks / use * 100).where(use > 0)
    pivot["export_share_pct"] = (exports / use * 100).where(use > 0)
    pivot["crop"] = [
        classify_crop(my, rd) for my, rd in zip(pivot["market_year"], pivot["report_date"])
    ]
    pivot["report_label"] = pivot["report_date"].dt.strftime("%B %Y")
    pivot["unit"] = BUSHEL_UNIT
    pivot = pivot.sort_values(["report_date", "market_year"]).reset_index(drop=True)
    return pivot[empty_cols]


def _revision_deltas(current: pd.Series, prior_sheet: pd.DataFrame) -> dict:
    deltas = {f"{field}_mom": None for field in REVISION_FIELDS}
    if prior_sheet is None or prior_sheet.empty:
        return deltas
    match = prior_sheet[prior_sheet["market_year"] == current["market_year"]]
    if match.empty:
        return deltas
    prev = match.iloc[-1]
    for field in REVISION_FIELDS:
        now, before = current.get(field), prev.get(field)
        if pd.notna(now) and pd.notna(before):
            deltas[f"{field}_mom"] = float(now) - float(before)
    return deltas


def _year_payload(row: pd.Series, prior_sheet: pd.DataFrame) -> dict:
    def _num(value):
        return None if pd.isna(value) else float(value)

    flag = row.get("proj_est_flag")
    payload = {
        "market_year": str(row["market_year"]),
        "crop": str(row["crop"]),
        "proj_est_flag": None if pd.isna(flag) else str(flag),
        "production": _num(row.get("production")),
        "domestic_use": _num(row.get("domestic_use")),
        "exports": _num(row.get("exports")),
        "total_use": _num(row.get("total_use")),
        "ending_stocks": _num(row.get("ending_stocks")),
        "stocks_to_use_pct": _num(row.get("stocks_to_use_pct")),
        "export_share_pct": _num(row.get("export_share_pct")),
        "unit": BUSHEL_UNIT,
    }
    payload.update(_revision_deltas(row, prior_sheet))
    return payload


def unavailable_fundamentals() -> dict:
    return {
        "status": "unavailable",
        "report_date": None,
        "report_label": None,
        "unit": BUSHEL_UNIT,
        "years": [],
        "old_crop": None,
        "new_crop": None,
        "prior": None,
    }


def fundamentals_snapshot(wasde_raw: pd.DataFrame) -> dict:
    """Latest WASDE US corn balance sheet, with MoM revisions and crop tags.

    Missing months or incomplete attributes yield a partial/unavailable
    snapshot rather than raising — the refresh job must keep running.
    """
    try:
        sheet = extract_balance_sheet(wasde_raw)
    except Exception:
        return unavailable_fundamentals()
    if sheet.empty:
        return unavailable_fundamentals()

    latest_dt = sheet["report_date"].max()
    latest = sheet[sheet["report_date"] == latest_dt].copy()
    earlier_dates = sheet.loc[sheet["report_date"] < latest_dt, "report_date"]
    prior_sheet = (
        sheet[sheet["report_date"] == earlier_dates.max()]
        if not earlier_dates.empty
        else pd.DataFrame()
    )

    years = [_year_payload(row, prior_sheet) for _, row in latest.iterrows()]
    by_crop = {item["crop"]: item for item in years}
    status = "ok"
    primary = by_crop.get("old_crop") or (years[-1] if years else None)
    if primary is None or any(
        primary.get(field) is None for field in ("production", "exports", "ending_stocks")
    ):
        status = "partial"

    report_label = latest["report_label"].iloc[0]
    return {
        "status": status,
        "report_date": latest_dt.date().isoformat(),
        "report_label": report_label,
        "unit": BUSHEL_UNIT,
        "years": years,
        "old_crop": by_crop.get("old_crop"),
        "new_crop": by_crop.get("new_crop"),
        "prior": by_crop.get("prior"),
    }
