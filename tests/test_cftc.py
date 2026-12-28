import pandas as pd

from pipeline.sources import cftc


def test_normalize_sets_friday_available_date():
    raw = pd.DataFrame(
        {
            "report_date_as_yyyy_mm_dd": ["2026-12-15", "2026-12-14"],
            "open_interest_all": ["1000", "1100"],
            "m_money_positions_long_all": ["200", "250"],
            "m_money_positions_short_all": ["100", "90"],
            "prod_merc_positions_long": ["400", "410"],
            "prod_merc_positions_short": ["500", "520"],
        }
    )
    out = cftc.normalize(raw)
    assert list(out["report_date"].dt.strftime("%Y-%m-%d")) == [
        "2026-12-14",
        "2026-12-15",
    ]
    # Monday holiday as-of and Tuesday as-of both publish Friday of that week.
    assert list(out["available_date"].dt.strftime("%Y-%m-%d")) == [
        "2026-12-18",
        "2026-12-18",
    ]
    tuesday = out[out["report_date"] == pd.Timestamp("2026-12-15")].iloc[0]
    assert tuesday["mm_long"] == 200
    assert tuesday["noncomm_long"] == 200


def test_validate_accepts_disaggregated_schema():
    df = pd.DataFrame(
        {
            "report_date": [pd.Timestamp("2026-12-15")],
            "open_interest": [1000],
            "mm_long": [200],
            "mm_short": [100],
        }
    )
    cftc.validate(df)
