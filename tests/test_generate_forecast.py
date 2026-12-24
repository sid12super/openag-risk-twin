from pathlib import Path

import pytest

from pipeline.generate_forecast import attach_context_layers, load_models
from pipeline.sources import curve_yf, wasde


def test_load_models_requires_serialized_artifacts(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="Refusing to write an uncalibrated"):
        load_models(tmp_path)


def test_load_models_reads_committed_artifacts():
    root = Path(__file__).resolve().parents[1]
    models, calibration = load_models(root)
    assert set(models) == {0.1, 0.5, 0.9}
    assert "correction_q10" in calibration
    assert "correction_q90" in calibration


def test_attach_context_layers_falls_back_when_sources_fail(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        curve_yf,
        "term_structure_snapshot",
        lambda as_of: (_ for _ in ()).throw(RuntimeError("offline")),
    )
    monkeypatch.setattr(
        wasde,
        "fundamentals_snapshot",
        lambda raw: (_ for _ in ()).throw(RuntimeError("bad wasde")),
    )
    payload = {"as_of": "2026-12-23"}
    out = attach_context_layers(payload, tmp_path, as_of=None)
    assert out["term_structure"]["status"] == "unavailable"
    assert out["fundamentals"]["status"] == "unavailable"
