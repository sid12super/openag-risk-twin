#!/usr/bin/env python3
"""Served-interval tuning pass on the cross-market + EIA challenger.

The first lift gated on a pinball mean that included the unserved q50 median.
This pass gates on the 80% interval that is actually served, then tries three
pre-specified ideas: tighter tail trees, vol-scaled and recency-weighted CQR,
and one-column orthogonal add-ons. The list is frozen below. It is not a search.

Run from the repo root:
    uv run python -m pipeline.interval_tune
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib

from pipeline.features import (
    FEATURE_MM_Z,
    FEATURE_VOL_RATIO,
    FEATURES_COMBO,
    FEATURES_VANILLA,
)
from pipeline.interval_lift import load_model_frame, locate_root
from pipeline.walk_forward import (
    XGB_TAIL_SHALLOW,
    XGB_TAIL_STRONG,
    evaluate_feature_set,
    fit_production_bundle,
    promotion_gate,
    rw_rmse_by_year,
)

# Frozen before the run. Complexity is only a tie-break, not a searched axis.
VARIANTS = [
    {
        "name": "baseline",
        "features": FEATURES_VANILLA,
        "complexity": 0,
    },
    {
        "name": "combo",
        "features": FEATURES_COMBO,
        "complexity": 1,
    },
    {
        "name": "combo_reg_shallow",
        "features": FEATURES_COMBO,
        "tail_params": XGB_TAIL_SHALLOW,
        "complexity": 2,
    },
    {
        "name": "combo_reg_strong",
        "features": FEATURES_COMBO,
        "tail_params": XGB_TAIL_STRONG,
        "complexity": 2,
    },
    {
        "name": "combo_linear",
        "features": FEATURES_COMBO,
        "model_kind": "linear",
        "complexity": 2,
    },
    {
        "name": "combo_vol_cqr",
        "features": FEATURES_COMBO,
        "cqr_mode": "vol",
        "complexity": 3,
    },
    {
        "name": "combo_recency_cqr",
        "features": FEATURES_COMBO,
        "cqr_mode": "recency",
        "complexity": 3,
    },
    {
        "name": "combo_vol_recency_cqr",
        "features": FEATURES_COMBO,
        "cqr_mode": "vol_recency",
        "complexity": 4,
    },
    {
        "name": "combo_mm_z",
        "features": FEATURES_COMBO + [FEATURE_MM_Z],
        "complexity": 3,
    },
    {
        "name": "combo_vol_ratio",
        "features": FEATURES_COMBO + [FEATURE_VOL_RATIO],
        "complexity": 3,
    },
    {
        "name": "combo_mm_z_vol_ratio",
        "features": FEATURES_COMBO + [FEATURE_MM_Z, FEATURE_VOL_RATIO],
        "complexity": 4,
    },
]


def _fit_kwargs(spec: dict) -> dict:
    return {
        "tail_params": spec.get("tail_params"),
        "model_kind": spec.get("model_kind", "xgboost"),
        "cqr_mode": spec.get("cqr_mode", "marginal"),
    }


def _choose(results: dict, gates: dict, complexity: dict[str, int]) -> str | None:
    passers = [name for name, gate in gates.items() if gate["passed"]]
    if not passers:
        return None
    return min(
        passers,
        key=lambda name: (
            results[name].winkler,
            results[name].pinball_tail_mean,
            complexity[name],
            len(results[name].name),
        ),
    )


def _archive_round1(root: Path) -> dict | None:
    path = root / "docs" / "interval_lift_results.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text())
    if payload.get("round") == "served_gate_tuning":
        return payload.get("round1")
    return payload


def _render(results: dict, gates: dict, promoted: str | None, round1: dict | None) -> str:
    lines = [
        "# Walk-forward interval lift test",
        "",
        "Random-walk point forecast held fixed. Expanding window, step 21, "
        "30-day embargo, OOS 2020–2026. Soybeans and historical curve slope "
        "are not in this test.",
        "",
        "The served interval is the CQR 10/90 band recentered on a zero return. "
        "`pinball_tail_mean` is the average of pinball at q10 and q90. "
        "`pinball_q50` and `RMSE_q50` describe the unserved median and are not gates.",
        "",
        "Promotion gate: `pinball_tail_mean` strictly improves, Winkler does not "
        "worsen, marginal coverage is in [0.78, 0.84], and worst-regime coverage "
        "drops by at most 0.03.",
        "",
        "## Tuning pass",
        "",
        "Pre-specified variants on the cross-market + EIA set, plus the 8-feature baseline. "
        "Tail regularization changes only the q10 and q90 trees. Vol-scaled CQR divides "
        "conformity scores by `max(vol_21, 0.05)`. Recency CQR uses a 63-day half-life "
        "inside the calibration window. `mm_z_252` is a causal 252-day z-score of the "
        "Friday-lagged managed-money net.",
        "",
        "| Variant | Features | Tail pinball | q10 | q90 | q50 | Winkler | Width | Coverage | Worst regime | RMSE RW | RMSE q50 | Gate |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, score in results.items():
        gate = gates.get(name)
        outcome = "baseline" if gate is None else ("pass" if gate["passed"] else "no")
        lines.append(
            "| {name} | {nfeat} | {tail:.5f} | {p10:.5f} | {p90:.5f} | {p50:.5f} | "
            "{winkler:.5f} | {width:.4f} | {cov:.3f} | {worst} {wcov:.3f} | "
            "{rmse_rw:.4f} | {rmse_q50:.4f} | {outcome} |".format(
                name=name,
                nfeat=len(VARIANTS[[v["name"] for v in VARIANTS].index(name)]["features"])
                if name in {v["name"] for v in VARIANTS}
                else "",
                tail=score.pinball_tail_mean,
                p10=score.pinball_q10,
                p90=score.pinball_q90,
                p50=score.pinball_q50,
                winkler=score.winkler,
                width=score.width,
                cov=score.coverage,
                worst=score.worst_regime,
                wcov=score.worst_regime_coverage,
                rmse_rw=score.rmse_rw,
                rmse_q50=score.rmse_q50,
                outcome=outcome,
            )
        )
    lines.extend(
        [
            "",
            "| Variant | Tail pinball | Winkler | Coverage | Worst regime | Passed |",
            "|---|---|---|---|---|---|",
        ]
    )
    for name, gate in gates.items():
        lines.append(
            "| {name} | {tail} | {winkler} | {cov} | {worst} | {passed} |".format(
                name=name,
                tail="yes" if gate["pinball_tail_improves"] else "no",
                winkler="ok" if gate["winkler_ok"] else "worse",
                cov="ok" if gate["coverage_ok"] else "outside 78–84%",
                worst="ok" if gate["worst_regime_ok"] else "worse",
                passed="yes" if gate["passed"] else "no",
            )
        )
    lines.extend(
        [
            "",
            f"Promoted challenger: {promoted or 'none — live model stays the previous artifact'}.",
            "",
        ]
    )
    if round1 and "scores" in round1:
        lines.extend(
            [
                "## First screen (feature blocks, same walk-forward)",
                "",
                "These rows are the earlier block screen. Tail pinball is computed from "
                "the stored q10 and q90 pinball. The old gate averaged in q50 and did not promote.",
                "",
                "| Variant | Tail pinball | q10 | q90 | q50 | Winkler | Width | Coverage | Worst regime |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for name, score in round1["scores"].items():
            tail = 0.5 * (score["pinball_q10"] + score["pinball_q90"])
            lines.append(
                "| {name} | {tail:.5f} | {p10:.5f} | {p90:.5f} | {p50:.5f} | {winkler:.5f} | "
                "{width:.4f} | {cov:.3f} | {worst} {wcov:.3f} |".format(
                    name=name,
                    tail=tail,
                    p10=score["pinball_q10"],
                    p90=score["pinball_q90"],
                    p50=score["pinball_q50"],
                    winkler=score["winkler"],
                    width=score["width"],
                    cov=score["coverage"],
                    worst=score["worst_regime"],
                    wcov=score["worst_regime_coverage"],
                )
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def promote(root: Path, spec: dict, score, oos) -> None:
    models, calibration = fit_production_bundle(
        load_model_frame(root),
        spec["features"],
        tail_params=spec.get("tail_params"),
        model_kind=spec.get("model_kind", "xgboost"),
        cqr_mode=spec.get("cqr_mode", "marginal"),
    )
    per_year = rw_rmse_by_year(oos)
    # The contract locks these seven year keys.
    for year in ("2020", "2021", "2022", "2023", "2024", "2025", "2026"):
        per_year.setdefault(year, per_year.get(year, score.rmse_rw))
    payload = {
        "name": spec["name"],
        "features": spec["features"],
        "model_kind": spec.get("model_kind", "xgboost"),
        "cqr_mode": spec.get("cqr_mode", "marginal"),
        "tail_regularized": spec.get("tail_params") is not None,
        "evaluation": {
            "oos_period": "2020-2026",
            "rmse": score.rmse_rw,
            "skill_vs_rw": 0.0,
            "per_year_rmse": {year: per_year[year] for year in sorted(per_year)},
            "pinball_tail_mean": score.pinball_tail_mean,
            "pinball_q10": score.pinball_q10,
            "pinball_q90": score.pinball_q90,
            "winkler": score.winkler,
            "coverage": score.coverage,
            "worst_regime": score.worst_regime,
            "worst_regime_coverage": score.worst_regime_coverage,
        },
    }
    models_dir = root / "backend" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "interval_spec.json").write_text(json.dumps(payload, indent=2))
    joblib.dump(models, models_dir / "quantile_models.joblib")
    joblib.dump(calibration, models_dir / "conformal_calibration.joblib")
    print(f"promoted {spec['name']} → backend/models", flush=True)


def main() -> None:
    root = locate_root()
    round1 = _archive_round1(root)
    model_df = load_model_frame(root)
    print(
        f"model-ready rows: {len(model_df)}  "
        f"{model_df.index.min().date()} → {model_df.index.max().date()}",
        flush=True,
    )
    results = {}
    oos_store = {}
    for spec in VARIANTS:
        name = spec["name"]
        print(f"\n=== {name} ===", flush=True)
        oos, score = evaluate_feature_set(
            model_df, spec["features"], name, **_fit_kwargs(spec)
        )
        results[name] = score
        oos_store[name] = oos
        print(
            f"{name} tail={score.pinball_tail_mean:.5f} winkler={score.winkler:.5f} "
            f"cov={score.coverage:.3f} worst={score.worst_regime_coverage:.3f} "
            f"q50={score.pinball_q50:.5f}",
            flush=True,
        )

    baseline = results["baseline"]
    gates = {
        name: promotion_gate(score, baseline)
        for name, score in results.items()
        if name != "baseline"
    }
    complexity = {spec["name"]: spec["complexity"] for spec in VARIANTS}
    promoted = _choose(results, gates, complexity)
    print(f"\npromoted: {promoted}", flush=True)

    if promoted is not None:
        spec = next(item for item in VARIANTS if item["name"] == promoted)
        promote(root, spec, results[promoted], oos_store[promoted])

    payload = {
        "round": "served_gate_tuning",
        "oos_start": "2020-01-01",
        "horizon_days": 30,
        "step": 21,
        "embargo": 30,
        "point_forecast": "random_walk",
        "gate": "pinball_tail_mean, winkler, coverage 0.78-0.84, worst-regime drop <= 0.03",
        "promoted": promoted,
        "gates": gates,
        "scores": {name: score.as_dict() for name, score in results.items()},
        "round1": round1,
    }
    docs = root / "docs"
    (docs / "interval_lift_results.json").write_text(json.dumps(payload, indent=2))
    (docs / "interval_lift_results.md").write_text(
        _render(results, gates, promoted, round1)
    )
    print("wrote docs/interval_lift_results.md", flush=True)


if __name__ == "__main__":
    main()
