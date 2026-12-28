#!/usr/bin/env python3
"""Build the modeling `panel` table in openag.duckdb.

Reads the warehouse source tables, does the as-of joins onto the trading
calendar, engineers the price/vol features, assigns the fixed validated
regime labels, and writes the `panel` table that generate_forecast.py
and the notebooks read.

Run from the repo root:  uv run python -m pipeline.build_panel

This is the single source of truth for panel construction. Regime breaks
are the pinned, validated changepoint dates, not re-detected each run, so
historical regime labels stay stable and new dates fall into low_23_26.

Publication lags:
- CFTC disaggregated COT is as-of Tuesday and joined on Friday.
- EIA ethanol is week-ending Friday and joined on Wednesday.
- Cross-market closes (CL=F, DX-Y.NYB, BRL=X) are backward as-of aligned.
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

# --- validated regime boundaries (from 01_regime_analysis, Cell 7) ---
REGIME_BREAKS = pd.to_datetime(
    [
        "2021-01-05",  # trend wall up
        "2021-04-16",  # vol up
        "2021-07-20",  # vol down
        "2022-09-20",  # vol down
        "2023-05-10",  # vol up
        "2023-07-31",  # trend wall down + vol down
    ]
)
REGIME_LABELS = [
    "calm_16_21",
    "breakout_21",
    "burst_spr21",
    "high_21_22",
    "cooling_22_23",
    "burst_spr23",
    "low_23_26",
]


def locate_root() -> Path:
    return next(
        p for p in [Path.cwd(), *Path.cwd().parents] if (p / "pyproject.toml").exists()
    )


def to_ns(s):
    return pd.to_datetime(s).astype("datetime64[ns]")


def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [c[0] if isinstance(c, tuple) else c for c in out.columns]
    return out


def load_prices(con) -> pd.DataFrame:
    prices = _flatten_columns(con.sql('SELECT * FROM prices ORDER BY "Date"').df())
    prices["Date"] = pd.to_datetime(prices["Date"])
    prices = prices.set_index("Date")
    for col in ["Open", "High", "Low", "Close", "Volume"]:
        if col in prices.columns:
            prices[col] = pd.to_numeric(prices[col], errors="coerce")
    prices = prices.dropna(subset=["Close"])
    prices["log_ret"] = np.log(prices["Close"]).diff()
    prices["rolling_vol"] = prices["log_ret"].rolling(21).std() * np.sqrt(252)
    return prices


def _empty_wasde_panel() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ReportDate": pd.Series(dtype="datetime64[ns]"),
            "corn_ending_stocks_mmt": pd.Series(dtype="float"),
        }
    )


def prep_wasde(wasde_raw: pd.DataFrame) -> pd.DataFrame:
    """Ending-stocks series for the modeling panel.

    Missing historical WASDE months (or an empty warehouse table) yield an
    empty frame so the as-of join still runs. Extra balance-sheet fields used
    by the dashboard live in `pipeline.sources.wasde` and are not joined here.
    """
    if wasde_raw is None or wasde_raw.empty:
        return _empty_wasde_panel()
    w = wasde_raw.copy()
    needed = {"Commodity", "Attribute", "Region", "MarketYear", "ReportDate", "Value"}
    if needed - set(w.columns):
        return _empty_wasde_panel()
    # text "Month Year" -> real date
    w["ReportDate"] = pd.to_datetime(w["ReportDate"], format="%B %Y", errors="coerce")
    es = w[
        w["Commodity"].astype(str).str.contains("corn", case=False, na=False)
        & w["Attribute"].astype(str).str.strip().eq("Ending Stocks")
        & w["Region"].astype(str).str.contains("United States", case=False, na=False)
    ].copy()
    if "AnnualQuarterFlag" in es.columns:
        es = es[es["AnnualQuarterFlag"].astype(str).str.contains("Annual", case=False, na=False)]
    es = es[es["MarketYear"].astype(str).str.contains("/", na=False)]  # drop NaN-marketing-year aggregate
    es["Value"] = pd.to_numeric(es["Value"], errors="coerce")
    es = es.dropna(subset=["ReportDate", "Value"])
    if es.empty:
        return _empty_wasde_panel()
    es = (
        es.sort_values(["ReportDate", "MarketYear"])
        .groupby("ReportDate", as_index=False)
        .last()[["ReportDate", "Value"]]
        .rename(columns={"Value": "corn_ending_stocks_mmt"})
        .sort_values("ReportDate")
    )
    es["ReportDate"] = to_ns(es["ReportDate"])
    return es


def _empty_cftc_panel() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "available_date": pd.Series(dtype="datetime64[ns]"),
            "spec_net": pd.Series(dtype="float"),
            "spec_net_pct_oi": pd.Series(dtype="float"),
            "mm_net_pct_oi": pd.Series(dtype="float"),
            "prod_net_pct_oi": pd.Series(dtype="float"),
            "mm_net_pct_oi_chg_4w": pd.Series(dtype="float"),
            "prod_net_pct_oi_chg_4w": pd.Series(dtype="float"),
        }
    )


def prep_cftc(cftc_raw: pd.DataFrame) -> pd.DataFrame:
    """Disaggregated COT features, joined on the Friday publication date.

    Accepts the upgraded managed-money schema and, as a fallback, the v1
    legacy noncommercial columns. Four-week changes are computed on the
    weekly report series before the as-of join.
    """
    empty = _empty_cftc_panel()
    if cftc_raw is None or cftc_raw.empty:
        return empty
    cftc = cftc_raw.copy()
    if "report_date" not in cftc.columns:
        return empty

    has_disagg = {"mm_long", "mm_short", "prod_long", "prod_short", "open_interest"} <= set(
        cftc.columns
    )
    has_legacy = {"noncomm_long", "noncomm_short", "open_interest"} <= set(cftc.columns)
    if not has_disagg and not has_legacy:
        return empty

    cftc["report_date"] = to_ns(cftc["report_date"])
    if "available_date" in cftc.columns:
        cftc["available_date"] = to_ns(cftc["available_date"])
    else:
        weekday = cftc["report_date"].dt.weekday
        cftc["available_date"] = cftc["report_date"] + pd.to_timedelta(
            (4 - weekday) % 7, unit="D"
        )

    oi = pd.to_numeric(cftc["open_interest"], errors="coerce")
    if has_disagg:
        mm_net = pd.to_numeric(cftc["mm_long"], errors="coerce") - pd.to_numeric(
            cftc["mm_short"], errors="coerce"
        )
        prod_net = pd.to_numeric(cftc["prod_long"], errors="coerce") - pd.to_numeric(
            cftc["prod_short"], errors="coerce"
        )
    else:
        mm_net = pd.to_numeric(cftc["noncomm_long"], errors="coerce") - pd.to_numeric(
            cftc["noncomm_short"], errors="coerce"
        )
        if {"comm_long", "comm_short"} <= set(cftc.columns):
            prod_net = pd.to_numeric(cftc["comm_long"], errors="coerce") - pd.to_numeric(
                cftc["comm_short"], errors="coerce"
            )
        else:
            prod_net = pd.Series(np.nan, index=cftc.index)

    cftc["mm_net_pct_oi"] = mm_net / oi
    cftc["prod_net_pct_oi"] = prod_net / oi
    cftc["spec_net"] = mm_net
    cftc["spec_net_pct_oi"] = cftc["mm_net_pct_oi"]
    cftc = cftc.sort_values("report_date")
    cftc["mm_net_pct_oi_chg_4w"] = cftc["mm_net_pct_oi"].diff(4)
    cftc["prod_net_pct_oi_chg_4w"] = cftc["prod_net_pct_oi"].diff(4)
    keep = [
        "available_date",
        "spec_net",
        "spec_net_pct_oi",
        "mm_net_pct_oi",
        "prod_net_pct_oi",
        "mm_net_pct_oi_chg_4w",
        "prod_net_pct_oi_chg_4w",
    ]
    return (
        cftc[keep]
        .dropna(subset=["available_date"])
        .sort_values("available_date")
        .drop_duplicates("available_date", keep="last")
    )


def prep_drought(drought_raw: pd.DataFrame) -> pd.DataFrame:
    empty = pd.DataFrame(
        {
            "mapDate": pd.Series(dtype="datetime64[ns]"),
            "drought_stress": pd.Series(dtype="float"),
        }
    )
    if drought_raw is None or drought_raw.empty or "mapDate" not in drought_raw.columns:
        return empty
    dr = drought_raw.copy()
    dr["mapDate"] = to_ns(dr["mapDate"])
    dr["drought_stress"] = pd.to_numeric(dr.get("d2"), errors="coerce")
    return dr.sort_values("mapDate")[["mapDate", "drought_stress"]]


def prep_macro(macro_raw: pd.DataFrame) -> pd.DataFrame:
    empty = pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]")})
    if macro_raw is None or macro_raw.empty or "date" not in macro_raw.columns:
        return empty
    mac = macro_raw.copy()
    mac["date"] = to_ns(mac["date"])
    return mac.sort_values("date")


def prep_eia(eia_raw: pd.DataFrame) -> pd.DataFrame:
    empty = pd.DataFrame(
        {
            "available_date": pd.Series(dtype="datetime64[ns]"),
            "ethanol_prod_mbpd": pd.Series(dtype="float"),
            "ethanol_stocks_mbbl": pd.Series(dtype="float"),
            "ethanol_prod_chg_4w": pd.Series(dtype="float"),
            "ethanol_stocks_chg_4w": pd.Series(dtype="float"),
        }
    )
    if eia_raw is None or eia_raw.empty:
        return empty
    eia = eia_raw.copy()
    if "week_ending" not in eia.columns:
        return empty
    eia["week_ending"] = to_ns(eia["week_ending"])
    if "available_date" in eia.columns:
        eia["available_date"] = to_ns(eia["available_date"])
    else:
        eia["available_date"] = eia["week_ending"] + pd.Timedelta(days=5)
    eia["ethanol_prod_mbpd"] = pd.to_numeric(eia.get("ethanol_prod_mbpd"), errors="coerce")
    eia["ethanol_stocks_mbbl"] = pd.to_numeric(
        eia.get("ethanol_stocks_mbbl"), errors="coerce"
    )
    eia = eia.sort_values("week_ending")
    eia["ethanol_prod_chg_4w"] = eia["ethanol_prod_mbpd"].diff(4)
    eia["ethanol_stocks_chg_4w"] = eia["ethanol_stocks_mbbl"].diff(4)
    return eia[
        [
            "available_date",
            "ethanol_prod_mbpd",
            "ethanol_stocks_mbbl",
            "ethanol_prod_chg_4w",
            "ethanol_stocks_chg_4w",
        ]
    ].dropna(subset=["available_date"])


def prep_cross_market(cross_raw: pd.DataFrame) -> pd.DataFrame:
    empty = pd.DataFrame({"Date": pd.Series(dtype="datetime64[ns]")})
    if cross_raw is None or cross_raw.empty or "Date" not in cross_raw.columns:
        return empty
    cross = _flatten_columns(cross_raw)
    cross["Date"] = to_ns(cross["Date"])
    for col in ["cl_close", "dx_close", "brl_close"]:
        if col in cross.columns:
            cross[col] = pd.to_numeric(cross[col], errors="coerce")
    return cross.sort_values("Date")


def _asof_column(
    panel: pd.DataFrame, source: pd.DataFrame, date_col: str, value_col: str
) -> pd.DataFrame:
    if source is None or source.empty or value_col not in source.columns:
        panel[value_col] = np.nan
        return panel
    right = source[[date_col, value_col]].dropna().sort_values(date_col).copy()
    join_key = f"{value_col}_asof_date"
    right[join_key] = to_ns(right[date_col])
    right = right[[join_key, value_col]]
    if right.empty:
        panel[value_col] = np.nan
        return panel
    merged = pd.merge_asof(
        panel, right, left_on="Date", right_on=join_key, direction="backward"
    )
    return merged.drop(columns=[join_key], errors="ignore")


def build_panel(prices, cftc, dr, mac, es, cross=None, eia=None) -> pd.DataFrame:
    price_cols = [
        c
        for c in ["Date", "Open", "High", "Low", "Close", "Volume", "log_ret", "rolling_vol"]
        if c == "Date" or c in prices.reset_index().columns
    ]
    panel = prices.reset_index()[price_cols].copy()
    panel["Date"] = to_ns(panel["Date"])
    panel = panel.sort_values("Date")
    cftc_key = (
        "available_date"
        if cftc is not None and "available_date" in cftc.columns
        else "report_date"
    )
    if cftc is not None and not cftc.empty and cftc_key in cftc.columns:
        panel = pd.merge_asof(
            panel, cftc, left_on="Date", right_on=cftc_key, direction="backward"
        )
    elif cftc is not None and cftc_key in getattr(cftc, "columns", []):
        panel = pd.merge_asof(
            panel, cftc, left_on="Date", right_on=cftc_key, direction="backward"
        )
    panel = pd.merge_asof(panel, dr, left_on="Date", right_on="mapDate", direction="backward")
    panel = pd.merge_asof(panel, mac, left_on="Date", right_on="date", direction="backward")
    panel = pd.merge_asof(panel, es, left_on="Date", right_on="ReportDate", direction="backward")

    eia = prep_eia(eia) if eia is None or "available_date" not in getattr(eia, "columns", []) else eia
    if eia is not None and not eia.empty:
        panel = pd.merge_asof(
            panel, eia, left_on="Date", right_on="available_date", direction="backward",
            suffixes=("", "_eia"),
        )

    cross = prep_cross_market(cross) if cross is None or "Date" not in getattr(cross, "columns", []) else cross
    if cross is not None and not cross.empty:
        for col in ["cl_close", "dx_close", "brl_close"]:
            panel = _asof_column(panel, cross, "Date", col)

    drop_cols = [
        "available_date",
        "available_date_eia",
        "report_date",
        "mapDate",
        "date",
        "ReportDate",
    ]
    panel = panel.set_index("Date").drop(columns=drop_cols, errors="ignore")
    # fixed validated breaks -> regime label per row (no PELT re-run)
    codes = np.searchsorted(REGIME_BREAKS.values, panel.index.values, side="right")
    panel["regime"] = pd.Categorical.from_codes(codes, categories=REGIME_LABELS, ordered=True)
    return panel


def main():
    root = locate_root()
    db_path = root / "data" / "openag.duckdb"
    print(f"building panel from {db_path}")

    con = duckdb.connect(str(db_path))  # read-write
    prices = load_prices(con)

    def _table(name: str) -> pd.DataFrame:
        try:
            return con.sql(f"SELECT * FROM {name}").df()
        except Exception:
            print(f"  {name}: missing from warehouse — joining empty", flush=True)
            return pd.DataFrame()

    wasde_raw = _table("wasde")
    cftc_raw = _table("cftc")
    drought_raw = _table("drought")
    macro_raw = _table("macro")
    cross_raw = _table("cross_market")
    eia_raw = _table("eia_ethanol")

    es = prep_wasde(wasde_raw)
    cftc = prep_cftc(cftc_raw)
    dr = prep_drought(drought_raw)
    mac = prep_macro(macro_raw)
    eia = prep_eia(eia_raw)
    cross = prep_cross_market(cross_raw)

    panel = build_panel(prices, cftc, dr, mac, es, cross=cross, eia=eia)

    out = panel.reset_index()
    out["regime"] = out["regime"].astype(str)  # categorical -> varchar for DuckDB
    con.register("panel_df", out)
    con.execute("CREATE OR REPLACE TABLE panel AS SELECT * FROM panel_df")
    con.unregister("panel_df")
    con.close()

    print(f"wrote table 'panel' · {panel.shape[0]} rows × {panel.shape[1]} cols")
    print(f"  range: {panel.index.min().date()} → {panel.index.max().date()}")
    print(f"  latest regime: {panel['regime'].iloc[-1]}")


if __name__ == "__main__":
    main()
