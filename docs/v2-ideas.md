# OpenAg Risk Twin — v2 Ideas Parking Lot

Features and architectural changes scoped for v2 and beyond. v1 is locked to the spec in `SCOPE.md`.

## Modeling & Forecasting

- **Stacked ensemble**: XGBoost + LightGBM + CatBoost → logistic regression meta-learner
- **Multi-commodity**: soybeans (ZS=F), wheat (ZWH=F), oats (ZO=F)
- **Longer horizons**: 60-day and 90-day quantile forecasts
- **Regime classification**: discrete regime labels (trend, mean-reverting, high-vol) as a secondary head
- **Agent swarm**: 300 sub-agents for bull/bear scenario decomposition

## Deployment & Monitoring

- **Champion-challenger pattern**: A/B testing against production baseline
- **NannyML monitoring**: DLE (Direct Loss Estimation) for performance without labels
- **Evidently tracking**: Data and prediction drift detection
- **Auto-retraining**: Trigger retraining on performance degradation

## Data

- **NASS QuickStats**: Planting and harvesting progress
- **Satellite imagery**: NDVI, insolation, precipitation proxies
- **Ethanol crack spreads**: Energy market coupling. Weekly EIA production and stocks were tested as interval features in the post-v1 lift test and were not promoted (`docs/interval_lift_results.md`).
- **Basis curves**: Historical cash-to-futures relationships
- **Term-structure as a model feature**: the dashboard now shows the live 1-year
  corn curve and old/new-crop spread as risk context. Feeding curve slope into
  the point forecast or the CQR interval remains deferred until it can be
  walk-forward validated.
- **Catalysts stay out of the model.** The scenario page can show filtered
  weather, policy, and news cards. Those items, and any LLM tilt, must not
  become forecast features or redraw the CQR interval.

## Infrastructure

- **Database migration**: Replace DuckDB with PostgreSQL for append-only audit trail
- **Data lake**: S3 for raw downloads and model artifacts
- **Orchestration**: Prefect or Airflow for pipeline DAGs
- **Feature store**: Tecton or Feast for versioned features
- **Fable 5 plan mode → Haiku execution**: upgrade the agentic split's *planner*
  from Sonnet to Claude Fable 5 (plan mode), keeping Haiku at execution. The
  Sonnet-plan / Haiku-execute pattern is already proven in practice; this swaps
  in a stronger planner for open-ended, unspecced work. Best fit: Week 5 live
  wiring (FastAPI + DuckDB + dashboard), where the plan space is large. Not for
  pre-specced notebooks — constrain any plan to one section at a time to avoid
  scaffolding whole phases past scope.
