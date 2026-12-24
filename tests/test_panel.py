import pandas as pd

from pipeline.build_panel import REGIME_LABELS, build_panel, prep_wasde


def _empty_sources():
    cftc = pd.DataFrame(
        {
            "report_date": pd.Series(dtype="datetime64[ns]"),
            "spec_net": pd.Series(dtype="float"),
            "spec_net_pct_oi": pd.Series(dtype="float"),
        }
    )
    drought = pd.DataFrame(
        {
            "mapDate": pd.Series(dtype="datetime64[ns]"),
            "drought_stress": pd.Series(dtype="float"),
        }
    )
    macro = pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]")})
    wasde = pd.DataFrame(
        {
            "ReportDate": pd.Series(dtype="datetime64[ns]"),
            "corn_ending_stocks_mmt": pd.Series(dtype="float"),
        }
    )
    return cftc, drought, macro, wasde


def test_pinned_breaks_assign_canonical_regimes():
    dates = pd.to_datetime(
        [
            "2020-06-01",
            "2021-01-05",
            "2021-04-16",
            "2021-07-20",
            "2022-09-20",
            "2023-05-10",
            "2023-07-31",
            "2024-01-02",
        ]
    )
    prices = pd.DataFrame(
        {
            "Close": range(len(dates)),
            "log_ret": [0.0] * len(dates),
            "rolling_vol": [0.2] * len(dates),
        },
        index=dates.rename("Date"),
    )
    panel = build_panel(prices, *_empty_sources())
    labels = panel["regime"].astype(str).tolist()
    # Break dates belong to the regime that starts on that day (searchsorted right).
    assert labels == [
        "calm_16_21",
        "breakout_21",
        "burst_spr21",
        "high_21_22",
        "cooling_22_23",
        "burst_spr23",
        "low_23_26",
        "low_23_26",
    ]
    assert set(labels) <= set(REGIME_LABELS)


def test_prep_wasde_tolerates_missing_months_and_empty_table():
    empty = prep_wasde(pd.DataFrame())
    assert list(empty.columns) == ["ReportDate", "corn_ending_stocks_mmt"]
    assert empty.empty

    partial = pd.DataFrame(
        {
            "Commodity": ["Corn"],
            "Attribute": ["Production"],
            "Region": ["United States"],
            "MarketYear": ["2025/26"],
            "ReportDate": ["May 2026"],
            "AnnualQuarterFlag": ["Annual"],
            "Value": [17021],
        }
    )
    # Production-only month has no ending-stocks rows; join key stays empty.
    assert prep_wasde(partial).empty
