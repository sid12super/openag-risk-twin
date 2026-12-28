"""Walk-forward interval evaluation: expanding window, CQR, scoring, promotion.

Point forecast stays the random walk. Quantile models use the same XGBoost
hyperparameters as the v1 conformal notebook. Folds never use k-fold.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
import xgboost as xgb

from pipeline.features import H

XGB_PARAMS = dict(
    n_estimators=300,
    max_depth=3,
    learning_rate=0.03,
    subsample=0.8,
    colsample_bytree=0.8,
    reg_lambda=1.0,
    random_state=0,
    n_jobs=-1,
)

ALPHA = 0.2  # 80% interval
CALIB_SIZE = 252
OOS_START = "2020-01-01"
STEP = 21
EMBARGO = H
MIN_TRAIN = 250
COVERAGE_LO = 0.78
COVERAGE_HI = 0.84
WORST_REGIME_DROP = 0.03
VOL_FLOOR = 0.05  # annualized vol; keeps a vol-scaled score finite
RECENCY_HALF_LIFE = 63  # trading days, calibration window only

# Tail trees only. q50 stays on XGB_PARAMS because the served point is the
# random walk; q50 is still fit so the raw quantile spread can be recentered.
XGB_TAIL_SHALLOW = dict(
    n_estimators=300,
    max_depth=2,
    min_child_weight=8,
    learning_rate=0.03,
    subsample=0.8,
    colsample_bytree=0.7,
    reg_lambda=5.0,
    random_state=0,
    n_jobs=-1,
)
XGB_TAIL_STRONG = dict(
    n_estimators=200,
    max_depth=2,
    min_child_weight=20,
    learning_rate=0.05,
    subsample=0.7,
    colsample_bytree=0.6,
    reg_lambda=10.0,
    random_state=0,
    n_jobs=-1,
)
LINEAR_ALPHA = 0.001


@dataclass
class IntervalScore:
    name: str
    n: int
    pinball_q10: float
    pinball_q50: float
    pinball_q90: float
    pinball_mean: float
    pinball_tail_mean: float
    winkler: float
    width: float
    coverage: float
    worst_regime: str
    worst_regime_coverage: float
    rmse_rw: float
    rmse_q50: float
    per_regime_coverage: dict

    def as_dict(self) -> dict:
        return asdict(self)


def walk_forward_folds(idx, oos_start=OOS_START, step=STEP, embargo=EMBARGO, min_train=MIN_TRAIN):
    """Expanding-window folds; train target windows never reach the test region."""
    idx = pd.DatetimeIndex(idx)
    start = int(np.searchsorted(idx, pd.Timestamp(oos_start)))
    folds = []
    for origin in range(start, len(idx), step):
        train_pos = np.arange(0, origin - embargo)
        test_pos = np.arange(origin, min(origin + step, len(idx)))
        if len(train_pos) >= min_train and len(test_pos) > 0:
            folds.append((train_pos, test_pos))
    return folds


def enforce_quantile_monotonicity(q_low, q_mid, q_high):
    quantiles = np.column_stack([q_low, q_mid, q_high])
    sorted_q = np.sort(quantiles, axis=1)
    return sorted_q[:, 0], sorted_q[:, 1], sorted_q[:, 2]


def pinball_loss(y, qhat, q: float) -> float:
    err = np.asarray(y) - np.asarray(qhat)
    return float(np.mean(np.maximum(q * err, (q - 1.0) * err)))


def winkler_score(y, low, high, alpha: float = ALPHA) -> float:
    y = np.asarray(y)
    low = np.asarray(low)
    high = np.asarray(high)
    width = high - low
    below = (low - y) * (y < low)
    above = (y - high) * (y > high)
    return float(np.mean(width + (2.0 / alpha) * (below + above)))


def conformal_quantile(scores, alpha=ALPHA, weights=None) -> float:
    """Finite-sample (1-alpha) quantile. Uniform weights match the v1 sort index."""
    scores = np.asarray(scores, dtype=float)
    n = len(scores)
    if n == 0:
        return 0.0
    k = min(int(np.ceil((1 - alpha) * (n + 1))), n)
    if weights is None:
        return float(np.sort(scores)[k - 1])
    weights = np.asarray(weights, dtype=float)
    order = np.argsort(scores)
    ordered = scores[order]
    cum = np.cumsum(weights[order])
    level = (k / n) * cum[-1]
    idx = int(np.searchsorted(cum, level, side="left"))
    return float(ordered[min(idx, n - 1)])


def recency_weights(n: int, half_life: int = RECENCY_HALF_LIFE) -> np.ndarray:
    """Newest calibration row has age 0. Weights are causal within the window."""
    ages = np.arange(n)[::-1].astype(float)
    return np.exp(-np.log(2.0) * ages / half_life)


def _split_train_calib(tr: pd.DataFrame, calib_size: int):
    calib_start_idx = max(0, len(tr) - calib_size)
    tr_model = tr.iloc[:calib_start_idx]
    tr_calib = tr.iloc[calib_start_idx:]
    if len(tr_model) < 50:
        tr_model = tr.iloc[: max(1, len(tr) - 20)]
        tr_calib = tr.iloc[max(1, len(tr) - 20) :]
    return tr_model, tr_calib


def _fit_xgb(tr_model, features, tail_params):
    models = {}
    for q in (0.1, 0.5, 0.9):
        params = XGB_PARAMS if tail_params is None or q == 0.5 else tail_params
        model = xgb.XGBRegressor(
            objective="reg:quantileerror",
            quantile_alpha=q,
            **params,
        )
        model.fit(tr_model[features], tr_model["y"])
        models[q] = model
    return models, None


def _fit_linear(tr_model, features):
    from sklearn.linear_model import QuantileRegressor
    from sklearn.preprocessing import StandardScaler

    filled = tr_model[features].apply(pd.to_numeric, errors="coerce")
    medians = filled.median()
    train_x = filled.fillna(medians).fillna(0.0).to_numpy(dtype=float)
    scaler = StandardScaler()
    train_x = scaler.fit_transform(train_x)
    models = {}
    for q in (0.1, 0.5, 0.9):
        model = QuantileRegressor(quantile=q, alpha=LINEAR_ALPHA, solver="highs")
        model.fit(train_x, tr_model["y"].to_numpy(dtype=float))
        models[q] = model
    return models, {"scaler": scaler, "medians": {c: float(medians[c]) for c in features}}


def _predict_matrix(models, frame, features, prep):
    if prep is None:
        return (
            models[0.1].predict(frame[features]),
            models[0.5].predict(frame[features]),
            models[0.9].predict(frame[features]),
        )
    medians = pd.Series(prep["medians"])
    raw = frame[features].apply(pd.to_numeric, errors="coerce").fillna(medians).fillna(0.0)
    matrix = prep["scaler"].transform(raw.to_numpy(dtype=float))
    return (
        models[0.1].predict(matrix),
        models[0.5].predict(matrix),
        models[0.9].predict(matrix),
    )


def _interval_from_predictions(
    q10_calib,
    q50_calib,
    q90_calib,
    y_calib,
    vol_calib,
    q10_test,
    q50_test,
    q90_test,
    vol_test,
    cqr_mode,
    alpha,
    half_life,
    vol_floor,
):
    q10_calib, q50_calib, q90_calib = enforce_quantile_monotonicity(
        q10_calib, q50_calib, q90_calib
    )
    q10_test, q50_raw, q90_test = enforce_quantile_monotonicity(
        q10_test, q50_test, q90_test
    )
    lower_calib = q10_calib - q50_calib
    upper_calib = q90_calib - q50_calib
    q10_centered = q10_test - q50_raw
    q90_centered = q90_test - q50_raw
    raw_scores = np.maximum(lower_calib - y_calib, y_calib - upper_calib)
    use_vol = cqr_mode in {"vol", "vol_recency"}
    if use_vol:
        scale_calib = np.maximum(
            np.nan_to_num(np.asarray(vol_calib, dtype=float), nan=vol_floor),
            vol_floor,
        )
        scores = raw_scores / scale_calib
        scale_test = np.maximum(
            np.nan_to_num(np.asarray(vol_test, dtype=float), nan=vol_floor),
            vol_floor,
        )
    else:
        scores = raw_scores
        scale_test = np.ones(len(q10_centered))
    weights = recency_weights(len(scores), half_life) if "recency" in cqr_mode else None
    correction = conformal_quantile(scores, alpha=alpha, weights=weights)
    return (
        q10_centered - correction * scale_test,
        q90_centered + correction * scale_test,
        q50_raw,
        correction,
    )


def fit_predict_with_cqr(
    tr,
    te,
    features,
    alpha=ALPHA,
    calib_size=CALIB_SIZE,
    tail_params=None,
    model_kind="xgboost",
    cqr_mode="marginal",
    vol_floor=VOL_FLOOR,
    half_life=RECENCY_HALF_LIFE,
):
    """Fit q10/q50/q90, CQR-calibrate, return an RW-centered interval."""
    tr_model, tr_calib = _split_train_calib(tr, calib_size)
    if model_kind == "linear":
        models, prep = _fit_linear(tr_model, features)
    else:
        models, prep = _fit_xgb(tr_model, features, tail_params)
    q10_calib, q50_calib, q90_calib = _predict_matrix(models, tr_calib, features, prep)
    q10_test, q50_test, q90_test = _predict_matrix(models, te, features, prep)
    q10, q90, q50_raw, _correction = _interval_from_predictions(
        q10_calib,
        q50_calib,
        q90_calib,
        tr_calib["y"].to_numpy(dtype=float),
        tr_calib["vol_21"].to_numpy(dtype=float),
        q10_test,
        q50_test,
        q90_test,
        te["vol_21"].to_numpy(dtype=float),
        cqr_mode,
        alpha,
        half_life,
        vol_floor,
    )
    return pd.DataFrame(
        {
            "q10": q10,
            "q50_model": q50_raw,
            "q50": np.zeros(len(te)),
            "q90": q90,
        },
        index=te.index,
    )


def fit_production_bundle(
    model_df: pd.DataFrame,
    features: list[str],
    tail_params=None,
    model_kind="xgboost",
    cqr_mode="marginal",
    vol_floor=VOL_FLOOR,
    half_life=RECENCY_HALF_LIFE,
    calib_size=CALIB_SIZE,
):
    """Fit the served models on realized rows and calibrate on the trailing year."""
    labeled = model_df.dropna(subset=features + ["y"]).copy()
    tr_model, tr_calib = _split_train_calib(labeled, calib_size)
    if model_kind == "linear":
        models, prep = _fit_linear(tr_model, features)
    else:
        models, prep = _fit_xgb(tr_model, features, tail_params)
    q10_c, q50_c, q90_c = _predict_matrix(models, tr_calib, features, prep)
    _q10, _q90, _q50, correction = _interval_from_predictions(
        q10_c,
        q50_c,
        q90_c,
        tr_calib["y"].to_numpy(dtype=float),
        tr_calib["vol_21"].to_numpy(dtype=float),
        q10_c,
        q50_c,
        q90_c,
        tr_calib["vol_21"].to_numpy(dtype=float),
        cqr_mode,
        ALPHA,
        half_life,
        vol_floor,
    )
    calibration = {
        "mode": cqr_mode,
        "kind": model_kind,
        "correction": float(correction),
        "vol_floor": float(vol_floor),
        "half_life": int(half_life),
        "features": list(features),
        "calibration_size": int(len(tr_calib)),
        "alpha": ALPHA,
    }
    if cqr_mode in {"vol", "vol_recency"}:
        # Live width is correction * max(vol_21, floor). Constants stay present
        # so older readers still see the keys; the mode selects the formula.
        calibration["correction_q10"] = 0.0
        calibration["correction_q90"] = 0.0
    else:
        calibration["correction_q10"] = float(-correction)
        calibration["correction_q90"] = float(correction)
    if prep is not None:
        calibration["scaler"] = prep["scaler"]
        calibration["medians"] = prep["medians"]
    return models, calibration


def evaluate_feature_set(
    model_df: pd.DataFrame,
    features: list[str],
    name: str,
    **fit_kwargs,
) -> tuple[pd.DataFrame, IntervalScore]:
    folds = walk_forward_folds(model_df.index)
    parts = []
    print(f"  {name}: {len(folds)} folds, {len(features)} features", flush=True)
    for i, (train_pos, test_pos) in enumerate(folds):
        if i % 10 == 0:
            print(f"    fold {i}/{len(folds)}", flush=True)
        tr, te = model_df.iloc[train_pos], model_df.iloc[test_pos]
        pred = fit_predict_with_cqr(tr, te, features, **fit_kwargs)
        pred["y"] = te["y"].to_numpy()
        pred["regime"] = te["regime"].astype(str).to_numpy()
        parts.append(pred)
    oos = pd.concat(parts)
    return oos, score_oos(oos, name)


def score_oos(oos: pd.DataFrame, name: str) -> IntervalScore:
    y = oos["y"]
    covered = (y >= oos["q10"]) & (y <= oos["q90"])
    per_regime = {}
    worst_regime = ""
    worst_cov = 1.0
    for regime, group in oos.groupby("regime"):
        cov = float(((group["y"] >= group["q10"]) & (group["y"] <= group["q90"])).mean())
        per_regime[str(regime)] = {"coverage": cov, "n": int(len(group))}
        if cov < worst_cov:
            worst_cov = cov
            worst_regime = str(regime)

    pin10 = pinball_loss(y, oos["q10"], 0.1)
    # q50 pinball is the unserved median. The gate uses the two served tails.
    pin50 = pinball_loss(y, oos["q50_model"], 0.5)
    pin90 = pinball_loss(y, oos["q90"], 0.9)
    rmse_rw = float(np.sqrt(np.mean(np.square(y - 0.0))))
    rmse_q50 = float(np.sqrt(np.mean(np.square(y - oos["q50_model"]))))
    return IntervalScore(
        name=name,
        n=int(len(oos)),
        pinball_q10=pin10,
        pinball_q50=pin50,
        pinball_q90=pin90,
        pinball_mean=float(np.mean([pin10, pin50, pin90])),
        pinball_tail_mean=float(0.5 * (pin10 + pin90)),
        winkler=winkler_score(y, oos["q10"], oos["q90"]),
        width=float((oos["q90"] - oos["q10"]).mean()),
        coverage=float(covered.mean()),
        worst_regime=worst_regime,
        worst_regime_coverage=float(worst_cov),
        rmse_rw=rmse_rw,
        rmse_q50=rmse_q50,
        per_regime_coverage=per_regime,
    )


def block_improved(challenger: IntervalScore, baseline: IntervalScore) -> bool:
    """A block improved the served interval if a tail or Winkler got better."""
    return (
        challenger.pinball_tail_mean < baseline.pinball_tail_mean
        or challenger.winkler < baseline.winkler
    )


def promotion_gate(challenger: IntervalScore, baseline: IntervalScore) -> dict:
    """Gate on the served 80% interval. q50 pinball is reported and not a gate."""
    tail_improves = challenger.pinball_tail_mean < baseline.pinball_tail_mean
    winkler_ok = challenger.winkler <= baseline.winkler
    coverage_ok = COVERAGE_LO <= challenger.coverage <= COVERAGE_HI
    worst_ok = (
        challenger.worst_regime_coverage
        >= baseline.worst_regime_coverage - WORST_REGIME_DROP
    )
    passed = tail_improves and winkler_ok and coverage_ok and worst_ok
    return {
        "passed": passed,
        "pinball_tail_improves": tail_improves,
        "winkler_ok": winkler_ok,
        "coverage_ok": coverage_ok,
        "worst_regime_ok": worst_ok,
        "coverage_band": [COVERAGE_LO, COVERAGE_HI],
        "worst_regime_drop_tol": WORST_REGIME_DROP,
    }


def rw_rmse_by_year(oos: pd.DataFrame) -> dict[str, float]:
    """Served-point RMSE. The point is zero log return in every variant."""
    frame = oos.copy()
    frame["year"] = frame.index.year.astype(str)
    out = {}
    for year, group in frame.groupby("year"):
        out[str(year)] = float(np.sqrt(np.mean(np.square(group["y"].to_numpy()))))
    return out
