#!/usr/bin/env python3
"""Generate live forecast.json and model_card.json for the API.

Runs in refresh.yml (cron + manual trigger). Loads the DuckDB panel, applies
the serialized quantile models + CQR calibration, and writes contract-shaped JSON.

The JSON is validated against Pydantic models before writing.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import duckdb
import joblib

from backend.schemas import ForecastResponse, HistoryPoint, ModelCardResponse
from pipeline.features import (
    FEATURE_VOL_RATIO,
    FEATURES_CROSS,
    FEATURES_EIA,
    FEATURES_VANILLA,
    engineer_features,
)
from pipeline.sources import curve_yf, wasde


def locate_root() -> Path:
    """Find project root (where pyproject.toml exists)."""
    return next(
        p for p in [Path.cwd(), *Path.cwd().parents] if (p / "pyproject.toml").exists()
    )


def load_panel(root: Path) -> pd.DataFrame:
    """Load the DuckDB panel with all features and regime labels."""
    con = duckdb.connect(str(root / "data" / "openag.duckdb"), read_only=True)
    panel = con.sql('SELECT * FROM panel ORDER BY "Date"').df()
    con.close()

    panel["Date"] = pd.to_datetime(panel["Date"]).astype("datetime64[ns]")
    panel = panel.set_index("Date")
    return panel


def load_wasde_raw(root: Path) -> pd.DataFrame:
    """WASDE corn rows from the committed CSV cache, then the warehouse.

    The warehouse dedupe key can collapse US bushel rows with World MMT rows
    that share ReportDate/Attribute/MarketYear, so the CSV cache is the
    source of truth for the balance-sheet layer. Missing months are skipped.
    """
    try:
        cached = wasde.fetch_all(start_year=2021, download=False)
        if cached is not None and not cached.empty:
            return cached
    except Exception:
        pass
    db_path = root / "data" / "openag.duckdb"
    if db_path.exists():
        try:
            con = duckdb.connect(str(db_path), read_only=True)
            try:
                frame = con.sql("SELECT * FROM wasde").df()
            finally:
                con.close()
            if frame is not None and not frame.empty:
                return frame
        except Exception:
            pass
    return pd.DataFrame()


def attach_context_layers(forecast_dict: dict, root: Path, as_of) -> dict:
    """Attach curve + WASDE context. Failures become unavailable snapshots."""
    try:
        forecast_dict["term_structure"] = curve_yf.term_structure_snapshot(as_of)
    except Exception:
        forecast_dict["term_structure"] = curve_yf.unavailable_snapshot(as_of)
    try:
        forecast_dict["fundamentals"] = wasde.fundamentals_snapshot(load_wasde_raw(root))
    except Exception:
        forecast_dict["fundamentals"] = wasde.unavailable_fundamentals()
    return forecast_dict


def load_interval_spec(root: Path) -> dict | None:
    """Served feature list and CQR mode, written only when a challenger is promoted."""
    path = root / "backend" / "models" / "interval_spec.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def live_features(root: Path) -> list[str]:
    spec = load_interval_spec(root)
    if spec and spec.get("features"):
        return list(spec["features"])
    return list(FEATURES_VANILLA)


def apply_served_interval(q10_ret, q50_ret, q90_ret, vol_21, calibration) -> tuple[float, float]:
    """RW-centered CQR band. Vol modes scale the correction by current vol."""
    mode = calibration.get("mode", "marginal")
    if mode in {"vol", "vol_recency"}:
        floor = float(calibration.get("vol_floor", 0.05))
        scale = max(float(vol_21), floor)
        correction = float(calibration["correction"])
        return (q10_ret - q50_ret) - correction * scale, (q90_ret - q50_ret) + correction * scale
    correction_q10 = float(calibration.get("correction_q10", 0.0))
    correction_q90 = float(calibration.get("correction_q90", 0.0))
    return (q10_ret - q50_ret) + correction_q10, (q90_ret - q50_ret) + correction_q90


def _design_matrix(feature_row: pd.Series, calibration: dict):
    if calibration.get("kind") == "linear":
        medians = pd.Series(calibration.get("medians", {}))
        raw = feature_row.astype(float)
        raw = raw.fillna(medians).fillna(0.0)
        matrix = raw.to_numpy(dtype=float).reshape(1, -1)
        return calibration["scaler"].transform(matrix)
    return feature_row.to_numpy(dtype=float).reshape(1, -1)


def load_models(root: Path):
    """Load serialized quantile models and CQR calibration.

    The live refresh must not publish an uncalibrated fallback interval, so
    missing artifacts fail the job instead of silently widening a stub cone.
    """
    models_dir = root / "backend" / "models"
    quantile_path = models_dir / "quantile_models.joblib"
    calibration_path = models_dir / "conformal_calibration.joblib"
    missing = [p.name for p in (quantile_path, calibration_path) if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Serialized models missing from backend/models/: "
            + ", ".join(missing)
            + ". Refusing to write an uncalibrated fallback forecast."
        )
    return joblib.load(quantile_path), joblib.load(calibration_path)


def enforce_quantile_monotonicity(q_low, q_mid, q_high):
    """Ensure q_low <= q_mid <= q_high via sorting per row."""
    quantiles = np.column_stack([q_low, q_mid, q_high])
    sorted_q = np.sort(quantiles, axis=1)
    return sorted_q[:, 0], sorted_q[:, 1], sorted_q[:, 2]


def generate_forecast_json(root: Path, quantile_models, cqr_calibration) -> dict:
    """Generate the forecast JSON payload."""
    panel = load_panel(root)
    df = engineer_features(panel)

    # Get the latest row with valid vanilla features
    latest_idx = len(df) - 1
    latest_row = df.iloc[latest_idx]

    as_of = latest_row.name.date()
    last_price = latest_row["Close"]

    # Build history (last ~60 rows, ascending by date)
    history_window = min(60, len(df))
    history_rows = df.iloc[-history_window:]
    history = [
        HistoryPoint(date=idx.date(), close=float(row["Close"]))
        for idx, row in history_rows.iterrows()
    ]

    # Get regime label from the latest row
    regime_label = str(latest_row["regime"])

    # Compute vol_pct as percentile rank of vol_21
    # Causal: rank against historical data up to (not including) as_of
    vol_history = df.iloc[:-1]["vol_21"].dropna()
    latest_vol = latest_row["vol_21"]
    if len(vol_history) > 0 and not np.isnan(latest_vol):
        vol_pct = float(
            (vol_history <= latest_vol).sum() / len(vol_history) * 100
        )
    else:
        vol_pct = 50.0

    vol_pct = np.clip(vol_pct, 0, 100)

    features = live_features(root)
    feature_row = latest_row[features]
    if feature_row.isna().any():
        missing = [name for name, value in feature_row.items() if pd.isna(value)]
        raise ValueError(
            f"latest panel row {as_of} is missing live features: {missing}"
        )

    X_latest = _design_matrix(feature_row, cqr_calibration)

    q10_ret = float(quantile_models[0.1].predict(X_latest)[0])
    q50_ret = float(quantile_models[0.5].predict(X_latest)[0])
    q90_ret = float(quantile_models[0.9].predict(X_latest)[0])

    q10_ret, q50_ret, q90_ret = enforce_quantile_monotonicity(
        np.array([q10_ret]), np.array([q50_ret]), np.array([q90_ret])
    )
    q10_ret, q50_ret, q90_ret = float(q10_ret[0]), float(q50_ret[0]), float(q90_ret[0])

    low_ret, high_ret = apply_served_interval(
        q10_ret, q50_ret, q90_ret, latest_row["vol_21"], cqr_calibration
    )

    # Transform to price. Point stays at the random walk (no directional skill).
    low_price = last_price * np.exp(low_ret)
    point_price = last_price  # exp(0) = 1
    high_price = last_price * np.exp(high_ret)

    # Assemble ForecastResponse
    forecast_dict = {
        "as_of": as_of,
        "horizon_days": 30,
        "last_price": float(last_price),
        "point": float(point_price),
        "interval_80": {
            "low": float(low_price),
            "high": float(high_price),
        },
        "regime": {
            "label": regime_label,
            "vol_pct": vol_pct,
        },
        "history": [
            {"date": h.date, "close": h.close} for h in history
        ],
    }

    # Context layers sit beside the calibrated cone; they never enter the
    # vanilla feature vector or the random-walk center.
    attach_context_layers(forecast_dict, root, as_of)

    # Validate by constructing the Pydantic model
    ForecastResponse(**forecast_dict)

    return forecast_dict


_REGIME_ORDER = [
    "calm_16_21",
    "breakout_21",
    "burst_spr21",
    "high_21_22",
    "cooling_22_23",
    "burst_spr23",
    "low_23_26",
]

# Lag badges describe the join, not a forecast input. Cross-market closes are
# as-of aligned onto the CBOT calendar; EIA week-ending prints publish Wednesday.
_FEATURE_GROUP_SPECS = (
    {
        "id": "price_seasonality",
        "label": "Price & seasonality",
        "features": FEATURES_VANILLA,
        "lag": "Same-session close",
        "symbols": ["ZC=F"],
    },
    {
        "id": "cross_market",
        "label": "Cross-market",
        "features": FEATURES_CROSS,
        "lag": "FX as-of join",
        "symbols": ["CL=F", "DX-Y.NYB", "BRL=X"],
    },
    {
        "id": "eia_ethanol",
        "label": "EIA ethanol",
        "features": FEATURES_EIA,
        "lag": "EIA Wed lag",
        "symbols": ["ethanol prod", "ethanol stocks"],
    },
    {
        "id": "vol_ratio",
        "label": "Short/long vol",
        "features": [FEATURE_VOL_RATIO],
        "lag": "Same-session vol",
        "symbols": [FEATURE_VOL_RATIO],
    },
)


def _feature_groups(features: list[str]) -> list[dict]:
    """Group the served feature list. Unknown names land in an Other block."""
    served = set(features)
    groups: list[dict] = []
    claimed: set[str] = set()
    for spec in _FEATURE_GROUP_SPECS:
        members = [name for name in spec["features"] if name in served]
        if not members:
            continue
        claimed.update(members)
        groups.append(
            {
                "id": spec["id"],
                "label": spec["label"],
                "count": len(members),
                "features": members,
                "lag": spec["lag"],
                "symbols": list(spec["symbols"]),
            }
        )
    leftover = [name for name in features if name not in claimed]
    if leftover:
        groups.append(
            {
                "id": "other",
                "label": "Other",
                "count": len(leftover),
                "features": leftover,
                "lag": "As specified",
                "symbols": [],
            }
        )
    return groups


def _interval_score(block: dict) -> dict:
    return {
        "pinball_tail_mean": block["pinball_tail_mean"],
        "winkler": block["winkler"],
        "coverage": block["coverage"],
        "width": block.get("width"),
        "worst_regime": block.get("worst_regime"),
        "worst_regime_coverage": block.get("worst_regime_coverage"),
    }


def _interval_lift(root: Path, spec: dict, features: list[str]) -> dict | None:
    """Compact walk-forward lift versus the 8-feature baseline, if the report exists."""
    path = root / "docs" / "interval_lift_results.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    scores = payload.get("scores") or {}
    name = spec.get("name")
    baseline = scores.get("baseline")
    served = scores.get(name) if isinstance(name, str) else None
    if not isinstance(baseline, dict) or not isinstance(served, dict):
        return None
    if "pinball_tail_mean" not in baseline or "pinball_tail_mean" not in served:
        return None
    gate = (payload.get("gates") or {}).get(name) or {}
    band = gate.get("coverage_band") if isinstance(gate, dict) else None
    if not (
        isinstance(band, list)
        and len(band) == 2
        and all(isinstance(value, (int, float)) for value in band)
    ):
        band = [0.78, 0.84]
    base_reg = baseline.get("per_regime_coverage") or {}
    served_reg = served.get("per_regime_coverage") or {}
    regimes = []
    if isinstance(base_reg, dict) and isinstance(served_reg, dict):
        for regime in _REGIME_ORDER:
            left = base_reg.get(regime)
            right = served_reg.get(regime)
            if not isinstance(left, dict) or not isinstance(right, dict):
                continue
            if "coverage" not in left or "coverage" not in right:
                continue
            regimes.append(
                {
                    "regime": regime,
                    "baseline_coverage": left["coverage"],
                    "served_coverage": right["coverage"],
                    "n": right.get("n"),
                }
            )
    return {
        "variant": name,
        "baseline_name": "baseline",
        "baseline_feature_count": len(FEATURES_VANILLA),
        "served_feature_count": len(features),
        "coverage_band": [float(band[0]), float(band[1])],
        "served": _interval_score(served),
        "baseline": _interval_score(baseline),
        "regimes": regimes,
    }


def generate_model_card_json(root: Path | None = None) -> dict:
    """Generate the model card JSON payload from fixed metadata."""
    spec = load_interval_spec(root) if root is not None else None
    features = list(spec["features"]) if spec else list(FEATURES_VANILLA)
    evaluation = (spec or {}).get("evaluation") or {
        "oos_period": "2020-2026",
        "rmse": 0.0980,
        "skill_vs_rw": -0.0303,
        "per_year_rmse": {
            "2020": 0.1332,
            "2021": 0.1072,
            "2022": 0.1171,
            "2023": 0.0786,
            "2024": 0.0589,
            "2025": 0.0826,
            "2026": 0.0614,
        },
    }
    # Point metrics stay required. Interval scores ride along when the spec has them.
    evaluation = {
        "oos_period": evaluation["oos_period"],
        "rmse": evaluation["rmse"],
        "skill_vs_rw": evaluation["skill_vs_rw"],
        "per_year_rmse": evaluation["per_year_rmse"],
    }
    spec_eval = (spec or {}).get("evaluation") or {}
    for key in (
        "pinball_tail_mean",
        "winkler",
        "coverage",
        "width",
        "worst_regime",
        "worst_regime_coverage",
    ):
        if key in spec_eval:
            evaluation[key] = spec_eval[key]
    sources = [
        "yfinance ZC=F",
        "USDA WASDE",
        "CFTC COT",
        "NOAA Drought Monitor",
        "FRED",
    ]
    if any(name.startswith(("cl_", "dx_", "brl_")) for name in features):
        sources.append("yfinance CL=F, DX-Y.NYB, BRL=X")
    if any(name.startswith("ethanol_") for name in features):
        sources.append("EIA weekly ethanol")
    if any(name.startswith("mm_") for name in features):
        sources.append("CFTC disaggregated COT")
    tail = ""
    if spec and "pinball_tail_mean" in spec.get("evaluation", {}):
        ev = spec["evaluation"]
        tail = (
            f" The served 80% interval uses {spec['name']} "
            f"(tail pinball {ev['pinball_tail_mean']:.5f}, "
            f"Winkler {ev['winkler']:.5f}, coverage {ev['coverage']:.1%})."
        )
    kind = (spec or {}).get("model_kind", "xgboost")
    model_name = (
        "Random-walk point + linear quantile interval (CQR-calibrated)"
        if kind == "linear"
        else "Random-walk point + XGBoost quantile interval (CQR-calibrated)"
    )
    model_card_dict = {
        "model": model_name,
        "horizon_days": 30,
        "target": "30-day log return",
        "features": features,
        "evaluation": evaluation,
        "data_sources": sources,
        "feature_groups": _feature_groups(features),
        "interval_lift": _interval_lift(root, spec, features) if root is not None and spec else None,
        "framing": (
            "Risk-management infrastructure under regime uncertainty, not a point-accuracy "
            "predictor. The point forecast is the random walk. The 80% interval is an "
            "XGBoost quantile band, recentered on that random walk and conformal-calibrated."
            + tail
        ),
    }

    # Validate by constructing the Pydantic model
    ModelCardResponse(**model_card_dict)

    return model_card_dict


def main():
    """Generate forecast.json and model_card.json."""
    root = locate_root()
    print(f"Root: {root}")

    # Create backend/data directory
    data_dir = root / "backend" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    quantile_models, cqr_calibration = load_models(root)

    # Generate forecasts
    print("\nGenerating forecast.json...")
    forecast_dict = generate_forecast_json(root, quantile_models, cqr_calibration)
    forecast_path = data_dir / "forecast.json"
    forecast_path.write_text(json.dumps(forecast_dict, indent=2, default=str))
    print(f"✓ {forecast_path}")

    print("\nGenerating model_card.json...")
    model_card_dict = generate_model_card_json(root)
    model_card_path = data_dir / "model_card.json"
    model_card_path.write_text(json.dumps(model_card_dict, indent=2, default=str))
    print(f"✓ {model_card_path}")

    print("\n✓ Both JSON files generated and validated against Pydantic contracts.")


if __name__ == "__main__":
    main()
