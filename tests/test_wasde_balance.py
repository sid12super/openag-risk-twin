from pathlib import Path

import pandas as pd

from pipeline.sources import wasde


def _row(**overrides):
    base = {
        "Commodity": "Corn",
        "Region": "United States",
        "ReportTitle": "U.S. Feed Grain and Corn Supply and Use",
        "MarketYear": "2025/26",
        "ReportDate": "April 2026",
        "AnnualQuarterFlag": "Annual",
        "ProjEstFlag": "Proj.",
        "Unit": "Million Bushels",
        "Attribute": "Ending Stocks",
        "Value": 1000,
    }
    base.update(overrides)
    return base


def _sheet(report, market_year, production, exports, total_use, ending, domestic=None, flag="Proj."):
    domestic = total_use - exports if domestic is None else domestic
    rows = []
    for attr, value in (
        ("Production", production),
        ("Exports", exports),
        ("Use, Total", total_use),
        ("Domestic, Total", domestic),
        ("Ending Stocks", ending),
    ):
        rows.append(
            _row(
                ReportDate=report,
                MarketYear=market_year,
                Attribute=attr,
                Value=value,
                ProjEstFlag=flag,
            )
        )
    return rows


def test_extract_balance_sheet_derives_ratios_and_crop_tags():
    rows = []
    rows += _sheet("April 2026", "2025/26", 17021, 3300, 16470, 2127)
    rows += _sheet("May 2026", "2025/26", 17021, 3300, 16455, 2142, flag="Est.")
    rows += _sheet("May 2026", "2026/27", 15995, 3150, 16205, 1957)
    df = pd.DataFrame(rows)

    sheet = wasde.extract_balance_sheet(df)
    may_old = sheet[(sheet["report_label"] == "May 2026") & (sheet["market_year"] == "2025/26")].iloc[0]
    may_new = sheet[(sheet["report_label"] == "May 2026") & (sheet["market_year"] == "2026/27")].iloc[0]

    assert may_old["crop"] == "old_crop"
    assert may_new["crop"] == "new_crop"
    assert abs(may_old["stocks_to_use_pct"] - (2142 / 16455 * 100)) < 1e-9
    assert abs(may_new["export_share_pct"] - (3150 / 16205 * 100)) < 1e-9


def test_fundamentals_snapshot_mom_revisions_and_new_crop():
    rows = []
    rows += _sheet("April 2026", "2025/26", 17021, 3300, 16470, 2127)
    rows += _sheet("May 2026", "2025/26", 17021, 3300, 16455, 2142, flag="Est.")
    rows += _sheet("May 2026", "2026/27", 15995, 3150, 16205, 1957)
    snap = wasde.fundamentals_snapshot(pd.DataFrame(rows))

    assert snap["status"] == "ok"
    assert snap["report_label"] == "May 2026"
    assert snap["old_crop"]["market_year"] == "2025/26"
    assert snap["new_crop"]["market_year"] == "2026/27"
    assert snap["old_crop"]["ending_stocks_mom"] == 15
    assert snap["old_crop"]["total_use_mom"] == -15
    assert snap["new_crop"]["ending_stocks_mom"] is None  # first print of new crop


def test_total_use_falls_back_to_domestic_plus_exports():
    rows = [
        _row(Attribute="Production", Value=100),
        _row(Attribute="Exports", Value=20),
        _row(Attribute="Domestic, Total", Value=70),
        _row(Attribute="Ending Stocks", Value=10),
    ]
    sheet = wasde.extract_balance_sheet(pd.DataFrame(rows))
    assert float(sheet.iloc[0]["total_use"]) == 90
    assert abs(float(sheet.iloc[0]["stocks_to_use_pct"]) - (10 / 90 * 100)) < 1e-9


def test_missing_months_and_empty_cache_are_safe():
    assert wasde.extract_balance_sheet(pd.DataFrame()).empty
    snap = wasde.fundamentals_snapshot(pd.DataFrame())
    assert snap["status"] == "unavailable"
    assert snap["years"] == []


def test_world_mmt_rows_do_not_replace_us_bushel_balance_sheet():
    rows = _sheet("May 2026", "2025/26", 17021, 3300, 16455, 2142, flag="Est.")
    # Warehouse-style collision: World US rows share Attribute + MarketYear.
    rows.append(
        _row(
            ReportTitle="World Corn Supply and Use",
            Attribute="Ending Stocks",
            Value=54.2,
            Unit="Million Metric Tons",
            MarketYear="2025/26",
            ReportDate="May 2026",
        )
    )
    rows.append(
        _row(
            ReportTitle="World Corn Supply and Use",
            Attribute="Production",
            Value=430.0,
            Unit="Million Metric Tons",
            MarketYear="2025/26",
            ReportDate="May 2026",
        )
    )
    sheet = wasde.extract_balance_sheet(pd.DataFrame(rows))
    assert len(sheet) == 1
    assert float(sheet.iloc[0]["ending_stocks"]) == 2142
    assert float(sheet.iloc[0]["production"]) == 17021


def test_world_mmt_rows_are_ignored_when_us_bushel_table_present():
    rows = _sheet("May 2026", "2025/26", 17021, 3300, 16455, 2142, flag="Est.")
    rows.append(
        _row(
            ReportTitle="World Corn Supply and Use",
            Attribute="Ending Stocks",
            Value=54.2,
            Unit="Million Metric Tons",
            MarketYear="2025/26",
            ReportDate="May 2026",
        )
    )
    sheet = wasde.extract_balance_sheet(pd.DataFrame(rows))
    assert len(sheet) == 1
    assert float(sheet.iloc[0]["ending_stocks"]) == 2142


def test_float_dtypes_from_warehouse_do_not_break_extraction():
    rows = _sheet("December 2026", "2026/27", 15893, 3175, 16155, 1858)
    df = pd.DataFrame(rows)
    df["Value"] = df["Value"].astype(float)
    snap = wasde.fundamentals_snapshot(df)
    assert snap["status"] == "ok"
    assert snap["old_crop"]["ending_stocks"] == 1858


def test_cached_december_2026_snapshot_if_present():
    path = Path(__file__).resolve().parents[1] / "data" / "raw" / "oce-wasde-report-data-2026-12.csv"
    if not path.exists():
        return
    raw = pd.read_csv(path)
    snap = wasde.fundamentals_snapshot(raw)
    assert snap["status"] in {"ok", "partial"}
    assert snap["report_label"] == "December 2026"
    assert snap["old_crop"] is not None
    assert snap["old_crop"]["ending_stocks"] is not None
    assert snap["old_crop"]["stocks_to_use_pct"] > 0
