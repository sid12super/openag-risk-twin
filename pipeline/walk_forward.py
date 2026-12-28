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


@dataclass
class IntervalScore:
    name: str
    n: int
    pinball_q10: float
    pinball_q50: float
    pinball_q90: float
    pinball_mean: float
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


def fit_predict_with_cqr(tr, te, features, alpha=ALPHA, calib_size=CALIB_SIZE):
    """Fit q10/q50/q90, CQR-calibrate, return RW-centered interval + raw q50."""
    calib_start_idx = max(0, len(tr) - calib_size)
    tr_model = tr.iloc[:calib_start_idx]
    tr_calib = tr.iloc[calib_start_idx:]
    if len(tr_model) < 50:
        tr_model = tr.iloc[: max(1, len(tr) - 20)]
        tr_calib = tr.iloc[max(1, len(tr) - 20) :]

    models = {}
    for q in [0.1, 0.5, 0.9]:
        model = xgb.XGBRegressor(
            objective="reg:quantileerror",
            quantile_alpha=q,
            **XGB_PARAMS,
        )
        model.fit(tr_model[features], tr_model["y"])
        models[q] = model

    q10_calib = models[0.1].predict(tr_calib[features])
    q50_calib = models[0.5].predict(tr_calib[features])
    q90_calib = models[0.9].predict(tr_calib[features])
    q10_calib, q50_calib, q90_calib = enforce_quantile_monotonicity(
        q10_calib, q50_calib, q90_calib
    )

    q10_test = models[0.1].predict(te[features])
    q50_test = models[0.5].predict(te[features])
    q90_test = models[0.9].predict(te[features])
    q10_test, q50_raw, q90_test = enforce_quantile_monotonicity(
        q10_test, q50_test, q90_test
    )

    y_calib = tr_calib["y"].values
    lower_calib = q10_calib - q50_calib
    upper_calib = q90_calib - q50_calib
    q10_centered = q10_test - q50_raw
    q90_centered = q90_test - q50_raw

    scores = np.maximum(lower_calib - y_calib, y_calib - upper_calib)
    n = len(scores)
    k = min(int(np.ceil((1 - alpha) * (n + 1))), n)
    correction = float(np.sort(scores)[k - 1])

    return pd.DataFrame(
        {
            "q10": q10_centered - correction,
            "q50_model": q50_raw,
            "q50": np.zeros_like(q50_raw),
            "q90": q90_centered + correction,
        },
        index=te.index,
    )


def evaluate_feature_set(model_df: pd.DataFrame, features: list[str], name: str) -> tuple[pd.DataFrame, IntervalScore]:
    folds = walk_forward_folds(model_df.index)
    parts = []
    print(f"  {name}: {len(folds)} folds, {len(features)} features", flush=True)
    for i, (train_pos, test_pos) in enumerate(folds):
        if i % 10 == 0:
            print(f"    fold {i}/{len(folds)}", flush=True)
        tr, te = model_df.iloc[train_pos], model_df.iloc[test_pos]
        pred = fit_predict_with_cqr(tr, te, features)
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
    # q50 pinball uses the quantile model's median; the served point stays RW.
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
    """A block improved OOS interval scores if pinball or Winkler got better."""
    return (
        challenger.pinball_mean < baseline.pinball_mean
        or challenger.winkler < baseline.winkler
    )


def promotion_gate(challenger: IntervalScore, baseline: IntervalScore) -> dict:
    pinball_improves = challenger.pinball_mean < baseline.pinball_mean
    winkler_ok = challenger.winkler <= baseline.winkler
    coverage_ok = COVERAGE_LO <= challenger.coverage <= COVERAGE_HI
    worst_ok = (
        challenger.worst_regime_coverage
        >= baseline.worst_regime_coverage - WORST_REGIME_DROP
    )
    passed = pinball_improves and winkler_ok and coverage_ok and worst_ok
    return {
        "passed": passed,
        "pinball_improves": pinball_improves,
        "winkler_ok": winkler_ok,
        "coverage_ok": coverage_ok,
        "worst_regime_ok": worst_ok,
        "coverage_band": [COVERAGE_LO, COVERAGE_HI],
        "worst_regime_drop_tol": WORST_REGIME_DROP,
    }
