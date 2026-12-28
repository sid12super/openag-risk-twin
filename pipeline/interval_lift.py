#!/usr/bin/env python3
"""Walk-forward interval lift test for candidate feature blocks.

Compares the live 8-feature baseline against vol-structure, cross-market,
lagged disaggregated COT, lagged EIA ethanol, and a compact combination of
blocks that individually improved out-of-sample interval scores.

The random-walk point forecast stays fixed. Promotion requires pinball to
improve, Winkler not to worsen, marginal coverage near 80%, and worst-regime
coverage not to deteriorate materially.

Run from the repo root:
    uv run python -m pipeline.interval_lift
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.features import FEATURE_BLOCKS, FEATURES_VANILLA, block_features, engineer_features
from pipeline.walk_forward import (
    block_improved,
    evaluate_feature_set,
    promotion_gate,
)


def locate_root() -> Path:
    return next(
        p for p in [Path.cwd(), *Path.cwd().parents] if (p / "pyproject.toml").exists()
    )


def load_model_frame(root: Path) -> pd.DataFrame:
    con = duckdb.connect(str(root / "data" / "openag.duckdb"), read_only=True)
    panel = con.sql('SELECT * FROM panel ORDER BY "Date"').df()
    con.close()
    panel["Date"] = pd.to_datetime(panel["Date"])
    panel = panel.set_index("Date")
    df = engineer_features(panel)
    # Identical rows for every variant: vanilla + target only. Extra-block NaNs
    # stay in place so XGBoost can treat missing COT/EIA history as missing.
    model_df = df.dropna(subset=FEATURES_VANILLA + ["y"]).copy()
    return model_df


def _fmt(score) -> str:
    return (
        f"{score.name:<10} n={score.n:<5} "
        f"pin={score.pinball_mean:.5f} "
        f"winkler={score.winkler:.5f} "
        f"width={score.width:.4f} "
        f"cov={score.coverage:.3f} "
        f"worst={score.worst_regime}:{score.worst_regime_coverage:.3f} "
        f"rmse_q50={score.rmse_q50:.4f}"
    )


def main() -> None:
    root = locate_root()
    model_df = load_model_frame(root)
    print(
        f"model-ready rows: {len(model_df)}  "
        f"{model_df.index.min().date()} → {model_df.index.max().date()}"
    )

    results = {}
    oos_store = {}
    print("\n=== baseline ===")
    oos, score = evaluate_feature_set(model_df, FEATURE_BLOCKS["baseline"], "baseline")
    results["baseline"] = score
    oos_store["baseline"] = oos
    print(_fmt(score))

    improving = []
    for name in ["vol", "cross", "cot", "eia"]:
        print(f"\n=== {name} ===")
        oos, score = evaluate_feature_set(model_df, FEATURE_BLOCKS[name], name)
        results[name] = score
        oos_store[name] = oos
        print(_fmt(score))
        if block_improved(score, results["baseline"]):
            improving.append(name)

    combo_features = block_features("combo", improving)
    combo_name = "combo"
    print(f"\n=== combo ({'+'.join(improving) or 'none'}) ===")
    print(f"features ({len(combo_features)}): {combo_features}")
    oos, score = evaluate_feature_set(model_df, combo_features, combo_name)
    results[combo_name] = score
    oos_store[combo_name] = oos
    print(_fmt(score))

    baseline = results["baseline"]
    gates = {
        name: promotion_gate(score, baseline)
        for name, score in results.items()
        if name != "baseline"
    }
    promoted = None
    passers = [name for name, gate in gates.items() if gate["passed"]]
    if passers:
        promoted = min(passers, key=lambda n: (results[n].winkler, results[n].pinball_mean))

    payload = {
        "oos_start": "2020-01-01",
        "horizon_days": 30,
        "step": 21,
        "embargo": 30,
        "point_forecast": "random_walk",
        "improving_blocks": improving,
        "combo_features": combo_features,
        "promoted": promoted,
        "gates": gates,
        "scores": {name: score.as_dict() for name, score in results.items()},
    }

    out_dir = root / "docs"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "interval_lift_results.json"
    json_path.write_text(json.dumps(payload, indent=2))

    lines = [
        "# Walk-forward interval lift test",
        "",
        "Random-walk point forecast held fixed. Expanding window, step 21, "
        "30-day embargo, OOS 2020–2026. Soybeans and historical curve slope "
        "are not in this test. Pinball q50 is the quantile model's median; "
        "the served point remains the random walk, so RMSE of the point is "
        "identical across variants.",
        "",
        "| Variant | Features | Pinball mean | Pinball q10 | Pinball q50 | Pinball q90 | Winkler | Width | Coverage | Worst regime | RMSE RW | RMSE q50 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    feature_counts = {
        "baseline": FEATURE_BLOCKS["baseline"],
        "vol": FEATURE_BLOCKS["vol"],
        "cross": FEATURE_BLOCKS["cross"],
        "cot": FEATURE_BLOCKS["cot"],
        "eia": FEATURE_BLOCKS["eia"],
        "combo": combo_features,
    }
    for name, score in results.items():
        lines.append(
            "| {name} | {nfeat} | {pin:.5f} | {p10:.5f} | {p50:.5f} | {p90:.5f} | "
            "{winkler:.5f} | {width:.4f} | {cov:.3f} | {worst} {wcov:.3f} | {rmse_rw:.4f} | {rmse_q50:.4f} |".format(
                name=name,
                nfeat=len(feature_counts[name]),
                pin=score.pinball_mean,
                p10=score.pinball_q10,
                p50=score.pinball_q50,
                p90=score.pinball_q90,
                winkler=score.winkler,
                width=score.width,
                cov=score.coverage,
                worst=score.worst_regime,
                wcov=score.worst_regime_coverage,
                rmse_rw=score.rmse_rw,
                rmse_q50=score.rmse_q50,
            )
        )
    lines.extend(
        [
            "",
            f"Improving blocks (pinball or Winkler vs baseline): {improving or 'none'}.",
            f"Promoted challenger: {promoted or 'none — live 8-feature model stays in production'}.",
            "",
            "Promotion gate: served-tail pinball mean improves, Winkler does not worsen, "
            "marginal coverage in [0.78, 0.84], worst-regime coverage drop ≤ 0.03. "
            "q50 pinball and point RMSE are reported and are not gates.",
            "",
            "| Variant | Pinball | Winkler | Coverage | Worst regime | Passed |",
            "|---|---|---|---|---|---|",
        ]
    )
    for name, gate in gates.items():
        lines.append(
            "| {name} | {pin} | {winkler} | {cov} | {worst} | {passed} |".format(
                name=name,
                pin="yes" if gate["pinball_tail_improves"] else "no",
                winkler="ok" if gate["winkler_ok"] else "worse",
                cov="ok" if gate["coverage_ok"] else "outside 78–84%",
                worst="ok" if gate["worst_regime_ok"] else "worse",
                passed="yes" if gate["passed"] else "no",
            )
        )
    lines.append("")
    md_path = out_dir / "interval_lift_results.md"
    md_path.write_text("\n".join(lines) + "\n")
    print(f"\nwrote {json_path}")
    print(f"wrote {md_path}")
    print(f"promoted: {promoted}")


if __name__ == "__main__":
    main()
