from pathlib import Path

import pandas as pd

from pipeline.sources import eia_ethanol

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_production_workbook():
    content = (FIXTURES / "W_EPOOXE_YOP_NUS_MBBLDw.xls").read_bytes()
    df = eia_ethanol.parse_eia_xls(content, "ethanol_prod_mbpd")
    assert df["week_ending"].min() == pd.Timestamp("2010-06-04")
    assert df["ethanol_prod_mbpd"].iloc[0] == 839.0
    assert df["week_ending"].is_monotonic_increasing
    assert len(df) > 800


def test_parse_stocks_workbook():
    content = (FIXTURES / "W_EPOOXE_SAE_NUS_MBBLw.xls").read_bytes()
    df = eia_ethanol.parse_eia_xls(content, "ethanol_stocks_mbbl")
    assert df["ethanol_stocks_mbbl"].iloc[0] == 18309.0
    assert df["week_ending"].min() == pd.Timestamp("2010-06-04")


def test_wednesday_publication_lag():
    week_ending = pd.Timestamp("2026-12-18")  # Friday
    available = week_ending + pd.Timedelta(days=eia_ethanol.PUBLISH_LAG_DAYS)
    assert available == pd.Timestamp("2026-12-23")  # Wednesday
    assert available.day_name() == "Wednesday"
