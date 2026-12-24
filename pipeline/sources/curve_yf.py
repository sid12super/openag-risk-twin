# pipeline/sources/curve_yf.py
"""Live CBOT corn futures curve: upcoming delivery months via yfinance.

Dashboard / scenario context only — not a point-forecast feature. Individual
contract failures and offline environments return a partial or unavailable
snapshot instead of raising, so the refresh job never dies on a missing quote.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Callable

import pandas as pd
import yfinance as yf

# CBOT corn delivery cycle.
CORN_MONTHS = (
    (3, "H", "Mar"),
    (5, "K", "May"),
    (7, "N", "Jul"),
    (9, "U", "Sep"),
    (12, "Z", "Dec"),
)
N_CONTRACTS = 5  # ~12 months of listed corn deliveries
FLAT_CENTS = 1.0  # |front-to-deferred| below this is treated as flat
QuoteMap = dict[str, float | None]
QuoteFetcher = Callable[[list[str]], QuoteMap]


def last_trade_date(year: int, month: int) -> date:
    """CBOT corn last trading day: business day prior to the 15th."""
    day = date(year, month, 15) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def upcoming_contracts(as_of: date | None = None, n: int = N_CONTRACTS) -> list[dict]:
    """Resolve the next `n` unexpired corn delivery months from `as_of`."""
    as_of = as_of or date.today()
    contracts: list[dict] = []
    year = as_of.year
    # Two extra years is enough to fill five listed months from any as-of date.
    while len(contracts) < n and year <= as_of.year + 3:
        for month, code, mon_label in CORN_MONTHS:
            if last_trade_date(year, month) < as_of:
                continue
            yy = year % 100
            contract = f"ZC{code}{yy:02d}"
            contracts.append(
                {
                    "contract": contract,
                    "yahoo": f"{contract}.CBT",
                    "label": f"{mon_label} {year}",
                    "delivery_month": f"{year:04d}-{month:02d}",
                    "month_code": code,
                    "month": month,
                    "year": year,
                    # Dec is the first new-crop corn delivery; H/K/N/U are old crop.
                    "crop": "new_crop" if code == "Z" else "old_crop",
                }
            )
            if len(contracts) >= n:
                break
        year += 1
    return contracts


def _close_from_download(df: pd.DataFrame) -> float | None:
    if df is None or df.empty:
        return None
    cols = df.columns
    close = None
    if isinstance(cols, pd.MultiIndex):
        for candidate in cols:
            name = candidate[0] if isinstance(candidate, tuple) else candidate
            if str(name) == "Close":
                close = df[candidate]
                break
    elif "Close" in df.columns:
        close = df["Close"]
    if close is None:
        return None
    series = pd.to_numeric(close, errors="coerce").dropna()
    if series.empty:
        return None
    value = float(series.iloc[-1])
    return value if value > 0 else None


def download_quotes(tickers: list[str]) -> QuoteMap:
    """Fetch last settlement per Yahoo ticker. Failures become None."""
    quotes: QuoteMap = {ticker: None for ticker in tickers}
    for ticker in tickers:
        try:
            df = yf.download(
                ticker,
                period="10d",
                interval="1d",
                auto_adjust=False,
                progress=False,
            )
            quotes[ticker] = _close_from_download(df)
        except Exception:
            quotes[ticker] = None
    return quotes


def _pct(spread: float | None, front: float | None) -> float | None:
    if spread is None or front is None or front == 0:
        return None
    return spread / front * 100.0


def classify_structure(spread_cents: float | None) -> str | None:
    if spread_cents is None:
        return None
    if spread_cents > FLAT_CENTS:
        return "contango"
    if spread_cents < -FLAT_CENTS:
        return "backwardation"
    return "flat"


def _pick_old_crop(points: list[dict]) -> dict | None:
    priced = [p for p in points if p.get("price") is not None]
    july = next((p for p in priced if p.get("month_code") == "N"), None)
    if july is not None:
        return july
    return next((p for p in priced if p.get("crop") == "old_crop"), None)


def _pick_new_crop(points: list[dict]) -> dict | None:
    priced = [p for p in points if p.get("price") is not None]
    december = next((p for p in priced if p.get("month_code") == "Z"), None)
    if december is not None:
        return december
    return next((p for p in priced if p.get("crop") == "new_crop"), None)


def unavailable_snapshot(as_of: date | None = None) -> dict:
    as_of = as_of or date.today()
    return {
        "status": "unavailable",
        "as_of": as_of.isoformat(),
        "points": [],
        "front_contract": None,
        "deferred_contract": None,
        "front_to_12m_spread_cents": None,
        "front_to_12m_spread_pct": None,
        "structure": None,
        "old_crop_contract": None,
        "new_crop_contract": None,
        "old_new_spread_cents": None,
        "old_new_spread_pct": None,
    }


def build_snapshot(
    as_of: date | None = None,
    quotes: QuoteMap | None = None,
    contracts: list[dict] | None = None,
) -> dict:
    """Assemble ordered curve points and spreads from contract quotes."""
    as_of = as_of or date.today()
    contracts = contracts if contracts is not None else upcoming_contracts(as_of)
    quotes = quotes or {}

    points = []
    for spec in contracts:
        price = quotes.get(spec["yahoo"])
        if price is None:
            price = quotes.get(spec["contract"])
        points.append(
            {
                "contract": spec["contract"],
                "label": spec["label"],
                "delivery_month": spec["delivery_month"],
                "month_code": spec["month_code"],
                "price": None if price is None else float(price),
                "spread_vs_front_cents": None,
                "spread_vs_front_pct": None,
                "crop": spec["crop"],
            }
        )

    priced = [p for p in points if p["price"] is not None]
    if not priced:
        snap = unavailable_snapshot(as_of)
        snap["points"] = points
        return snap

    front = priced[0]
    for point in points:
        if point["price"] is None:
            continue
        spread = point["price"] - front["price"]
        point["spread_vs_front_cents"] = spread
        point["spread_vs_front_pct"] = _pct(spread, front["price"])

    deferred = priced[-1]
    front_to_12m = (
        deferred["price"] - front["price"] if deferred is not front else None
    )
    old = _pick_old_crop(points)
    new = _pick_new_crop(points)
    old_new = None
    if old is not None and new is not None and old["contract"] != new["contract"]:
        old_new = old["price"] - new["price"]

    status = "ok" if len(priced) == len(points) and len(points) >= 2 else "partial"
    return {
        "status": status,
        "as_of": as_of.isoformat(),
        "points": points,
        "front_contract": front["contract"],
        "deferred_contract": deferred["contract"] if deferred is not front else None,
        "front_to_12m_spread_cents": front_to_12m,
        "front_to_12m_spread_pct": _pct(front_to_12m, front["price"]),
        "structure": classify_structure(front_to_12m),
        "old_crop_contract": None if old is None else old["contract"],
        "new_crop_contract": None if new is None else new["contract"],
        "old_new_spread_cents": old_new,
        "old_new_spread_pct": _pct(old_new, None if old is None else old["price"]),
    }


def fetch(
    as_of: date | None = None,
    quote_fetcher: QuoteFetcher | None = None,
) -> pd.DataFrame:
    """Upcoming curve as a DataFrame. Never raises on quote failure."""
    as_of = as_of or date.today()
    contracts = upcoming_contracts(as_of)
    fetcher = quote_fetcher or download_quotes
    try:
        quotes = fetcher([c["yahoo"] for c in contracts])
    except Exception:
        quotes = {c["yahoo"]: None for c in contracts}
    snapshot = build_snapshot(as_of=as_of, quotes=quotes, contracts=contracts)
    return pd.DataFrame(snapshot["points"])


def validate(df: pd.DataFrame) -> None:
    """Schema check. An empty/partial frame is allowed (offline / holiday)."""
    if df is None:
        raise ValueError("curve frame is None")
    if df.empty:
        return
    expected = {"contract", "label", "delivery_month", "price", "crop"}
    missing = expected - set(df.columns)
    if missing:
        raise ValueError(f"curve missing columns: {missing}")


def term_structure_snapshot(
    as_of: date | None = None,
    quote_fetcher: QuoteFetcher | None = None,
) -> dict:
    """Contract-shaped curve snapshot for forecast.json. Never raises."""
    as_of = as_of or date.today()
    try:
        contracts = upcoming_contracts(as_of)
        fetcher = quote_fetcher or download_quotes
        quotes = fetcher([c["yahoo"] for c in contracts])
        return build_snapshot(as_of=as_of, quotes=quotes, contracts=contracts)
    except Exception:
        return unavailable_snapshot(as_of)
