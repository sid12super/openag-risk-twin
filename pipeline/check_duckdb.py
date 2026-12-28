# pipeline/check_duckdb.py
"""Quick sanity check on the built DuckDB: row counts, date coverage, a peek."""

from pathlib import Path

import duckdb
import pandas as pd

DATE_COL = {
    "prices": "Date",
    "wasde": "ReportDate",
    "cftc": "report_date",
    "drought": "mapDate",
    "macro": "date",
    "cross_market": "Date",
    "eia_ethanol": "week_ending",
}


def _coverage(con, table: str, date_col: str):
    n = con.sql(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    series = con.sql(f'SELECT "{date_col}" FROM {table}').df()[date_col]
    if table == "wasde":
        parsed = pd.to_datetime(series, format="%B %Y", errors="coerce")
    elif table == "drought":
        parsed = pd.to_datetime(series.astype(str), format="%Y%m%d", errors="coerce")
        if parsed.isna().all():
            parsed = pd.to_datetime(series, errors="coerce")
    else:
        parsed = pd.to_datetime(series, errors="coerce")
    return n, parsed.min(), parsed.max()


def main():
    db_path = Path("data/openag.duckdb")
    if not db_path.exists():
        raise SystemExit(f"{db_path} not found — run `uv run python -m pipeline.build_duckdb`")

    con = duckdb.connect(str(db_path), read_only=True)
    for table, date_col in DATE_COL.items():
        n, lo, hi = _coverage(con, table, date_col)
        print(f"{table:<8} {n:>7,} rows   {lo}  →  {hi}")
    print("\nlatest prices:")
    print(con.sql('SELECT * FROM prices ORDER BY "Date" DESC LIMIT 3').df())
    print("\nwasde commodities present (should be corn only):")
    print(con.sql("SELECT DISTINCT Commodity FROM wasde").df())
    con.close()


if __name__ == "__main__":
    main()
