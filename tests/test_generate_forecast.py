from pathlib import Path

import pytest

from pipeline.generate_forecast import load_models


def test_load_models_requires_serialized_artifacts(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="Refusing to write an uncalibrated"):
        load_models(tmp_path)


def test_load_models_reads_committed_artifacts():
    root = Path(__file__).resolve().parents[1]
    models, calibration = load_models(root)
    assert set(models) == {0.1, 0.5, 0.9}
    assert "correction_q10" in calibration
    assert "correction_q90" in calibration
