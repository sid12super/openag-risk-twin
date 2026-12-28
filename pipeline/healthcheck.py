"""Reachability + schema checks for each data source. Run before building the pipeline."""

from pipeline.sources import (
    cftc,
    cross_market,
    drought,
    eia_ethanol,
    macro_fred,
    prices_yf,
    wasde,
)

SOURCES = {
    "yfinance ZC=F": prices_yf,
    "USDA WASDE": wasde,
    "FRED macro": macro_fred,
    "cftc COT": cftc,
    "US Drought Monitor": drought,
    "cross-market yfinance": cross_market,
    "EIA ethanol": eia_ethanol,
}


def main():
    results = {}
    for name, mod in SOURCES.items():
        try:
            df = mod.fetch()
            mod.validate(df)
            results[name] = f"OK   ({len(df):,} rows)"
        except Exception as e:
            results[name] = f"FAIL  {type(e).__name__}: {e}"
    w = max(len(n) for n in results)
    for name, status in results.items():
        print(f"{name:<{w}}  {status}")
    if any(s.startswith("FAIL") for s in results.values()):
        raise SystemExit(1)  # non-zero exit → CI fails when a source breaks


if __name__ == "__main__":
    main()
