# CLAUDE.md — OpenAg Risk Twin

Project context for agentic coding sessions. **Read this first.** Full detail lives in `docs/`.

## What this is

A public, NDA-safe commodity risk modeling system — a spiritual successor to proprietary ag-fintech work, built entirely on free public data. It pitches itself as **risk-management infrastructure under regime uncertainty**, NOT a price predictor. The honest position: forecasting commodity prices is hard; the system's value is in *quantifying what it doesn't know*.

Detail: `docs/SCOPE.md` (the contract), `docs/PLAN.md` (schedule + locked decisions), `docs/RESEARCH_NOTES.md` (domain background), `docs/v2-ideas.md` (parking lot).

## Locked technical decisions — do not relitigate

- **Env**: Python 3.13, managed with **uv** (`pyproject.toml` + `uv.lock`). Never pip/conda.
- **Commodity**: corn front-month (`ZC=F`) only for v1. Single 30-day horizon.
- **Model**: single XGBoost with regime-aware features for MSV. Stacked ensemble is v2.
- **Evaluation**: walk-forward (rolling-origin) ONLY. Never k-fold on time series.
- **Output**: probabilistic — quantile + conformal intervals. Never bare point forecasts.
- **Regime features**: continuous indicators, never discrete classification labels.
- **Storage**: DuckDB, file-based. Raw downloads cached in `data/raw/` (precious); the DuckDB file is regenerable from raw via build script.
- **Data**: free public sources only — yfinance (CME proxy), USDA WASDE, CFTC disaggregated COT, NOAA Drought Monitor, FRED, EIA weekly ethanol, and cross-market closes (`CL=F`, `DX-Y.NYB`, `BRL=X`). Soybeans and historical curve slope are not model features.
- **Deploy**: FastAPI on Render, Next.js on Vercel. Precompute-at-refresh: the Action writes `backend/data/*.json`; the API validates and serves.
- **AI layer**: single Kimi K2.6 prompt for scenario narration. NOT for accuracy lift. Missing key or API error falls back to a deterministic stub. Post-v1 catalyst cards are context beside the cone. They are not forecast features, and the local embedding model stays in the `catalysts` dependency group (GitHub Actions only).

## Scope rules — enforce these

- Anything not in `docs/SCOPE.md` goes to `docs/v2-ideas.md`. Never build v2 features into v1.
- No new dependencies after Week 3 unless they solve a problem already encountered.
- README and code/comment framing stays "risk infrastructure," never "prediction accuracy."
- Deliberate learning-surface tools (allowed new deps): NannyML, Evidently, ruptures, mapie, Kimi K2.6. Everything else uses already-known tools. v1 shipped hand-rolled CQR (no `mapie` at serve time); live NannyML/Evidently monitoring stayed v2.

## Code conventions

- One module per data source under `pipeline/sources/`, each exposing `fetch() -> DataFrame` and `validate()`.
- Secrets via `.env` (gitignored); `.env.example` committed, names the keys with no values.
- Raw downloads cached in `data/raw/`; WASDE CSVs are committed so the refresh job can read them cache-first. The DuckDB file stays gitignored and regenerable.
- Tests with `pytest`, lint with `ruff`. CI runs both on push/PR.

## Repo structure

```
openag-risk-twin/
├── README.md  CLAUDE.md  AGENTS.md      # root
├── pyproject.toml  uv.lock  .gitignore
├── .env.example                          # committed; .env is gitignored
├── docs/         # SCOPE, PLAN, RESEARCH_NOTES, v2-ideas
├── pipeline/
│   ├── sources/  # prices_yf, curve_yf, wasde, cftc, drought, macro_fred,
│   │             # cross_market, eia_ethanol
│   ├── features.py  # vanilla + candidate interval feature blocks
│   ├── walk_forward.py  interval_lift.py
│   ├── catalysts/  # keyless feeds + local ONNX filter → catalysts.json
│   ├── healthcheck.py
│   ├── build_duckdb.py
│   ├── build_panel.py
│   └── generate_forecast.py
├── data/         # raw/ WASDE cache (committed) + openag.duckdb (gitignored, regenerable)
├── notebooks/    # 01 regime, 02 baselines, 03 lift, 04 conformal
├── backend/      # FastAPI: schemas, thin JSON server, committed artifacts + models
├── frontend/     # Next.js dashboard (forecast, scenario, model card)
└── .github/workflows/   # ci.yml + refresh.yml
```

## Current phase

**v1.0.0 shipped.** Live dashboard and API are up; remaining SCOPE item is the Sid-authored blog draft. See `docs/PLAN.md` for the shipped record.

Post-v1 interval work is in `docs/interval_lift_results.md`. The served gate uses tail pinball, Winkler, coverage, and worst-regime coverage. The promoted interval is the cross-market + EIA set plus `vol_ratio_5_63` (17 features). The point forecast is still the random walk.

A post-v1 catalyst pipeline (weather, policy, news) feeds the scenario page only. Do not wire it into `build_panel.py`, the serialized models, or `forecast.json`.
