import numpy as np
import pandas as pd

from pipeline.walk_forward import (
    IntervalScore,
    conformal_quantile,
    pinball_loss,
    promotion_gate,
    recency_weights,
    walk_forward_folds,
    winkler_score,
)


def test_walk_forward_embargo_and_expanding_window():
    idx = pd.bdate_range("2018-01-01", periods=900)
    folds = walk_forward_folds(idx, oos_start="2020-01-01", step=21, embargo=30, min_train=250)
    assert folds
    for train_pos, test_pos in folds:
        assert train_pos.max() < test_pos.min() - 29
        assert train_pos.min() == 0
        assert len(train_pos) >= 250


def test_pinball_and_winkler_reward_covered_tight_intervals():
    y = np.array([0.0, 0.0, 0.0])
    tight_low, tight_high = np.array([-0.1, -0.1, -0.1]), np.array([0.1, 0.1, 0.1])
    wide_low, wide_high = np.array([-1.0, -1.0, -1.0]), np.array([1.0, 1.0, 1.0])
    assert winkler_score(y, tight_low, tight_high) < winkler_score(y, wide_low, wide_high)
    assert pinball_loss(y, tight_low, 0.1) < pinball_loss(y, wide_low, 0.1)


def _score(**overrides) -> IntervalScore:
    payload = dict(
        name="x",
        n=100,
        pinball_q10=0.02,
        pinball_q50=0.03,
        pinball_q90=0.02,
        pinball_mean=0.023,
        pinball_tail_mean=0.02,
        winkler=0.30,
        width=0.25,
        coverage=0.80,
        worst_regime="burst_spr23",
        worst_regime_coverage=0.40,
        rmse_rw=0.09,
        rmse_q50=0.10,
        per_regime_coverage={},
    )
    payload.update(overrides)
    return IntervalScore(**payload)


def test_promotion_gate_requires_all_interval_conditions():
    baseline = _score(name="baseline")
    better = _score(
        name="vol",
        pinball_tail_mean=0.018,
        pinball_mean=0.040,
        winkler=0.29,
        coverage=0.81,
    )
    assert promotion_gate(better, baseline)["passed"] is True

    worse_winkler = _score(
        name="vol", pinball_tail_mean=0.018, winkler=0.31, coverage=0.81
    )
    assert promotion_gate(worse_winkler, baseline)["passed"] is False

    bad_coverage = _score(
        name="vol", pinball_tail_mean=0.018, winkler=0.29, coverage=0.90
    )
    assert promotion_gate(bad_coverage, baseline)["passed"] is False

    worst_drop = _score(
        name="vol",
        pinball_tail_mean=0.018,
        winkler=0.29,
        coverage=0.81,
        worst_regime_coverage=0.30,
    )
    assert promotion_gate(worst_drop, baseline)["passed"] is False


def test_unserved_q50_does_not_block_a_better_interval():
    baseline = _score(name="baseline", pinball_mean=0.02, pinball_tail_mean=0.02)
    # q50 got worse, so the old three-quantile mean would reject this.
    challenger = _score(
        name="combo",
        pinball_q50=0.08,
        pinball_mean=0.04,
        pinball_tail_mean=0.018,
        winkler=0.29,
        coverage=0.81,
    )
    gate = promotion_gate(challenger, baseline)
    assert gate["pinball_tail_improves"] is True
    assert gate["passed"] is True


def test_conformal_quantile_matches_uniform_sort_and_recency_upweights_the_tail():
    scores = np.array([0.1, 0.2, 0.3, 0.4])
    assert conformal_quantile(scores, alpha=0.2) == np.sort(scores)[
        min(int(np.ceil(0.8 * 5)), 4) - 1
    ]
    weights = recency_weights(4, half_life=1)
    assert weights[-1] > weights[0]
    # A large residual on the newest row pulls the weighted quantile up.
    calm = conformal_quantile(np.array([0.1, 0.1, 0.1, 0.1]), alpha=0.2, weights=weights)
    burst = conformal_quantile(np.array([0.1, 0.1, 0.1, 1.0]), alpha=0.2, weights=weights)
    assert burst > calm
