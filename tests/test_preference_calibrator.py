"""偏好校准器测试。"""

from __future__ import annotations

from pathlib import Path

from src.local_api.preference_calibrator import PreferenceCalibrator


def test_suggest_thresholds_ready(tmp_path: Path):
    calibrator = PreferenceCalibrator(
        base_dir=tmp_path / "learning", max_points_per_task=200
    )

    for i in range(8):
        calibrator.add_feedback("big", prob=0.78 + i * 0.01, level=4, ts=100 + i)
        calibrator.add_feedback("exposure", prob=0.76 + i * 0.01, level=4, ts=200 + i)
    for i in range(8):
        calibrator.add_feedback("big", prob=0.12 + i * 0.02, level=0, ts=300 + i)
        calibrator.add_feedback("exposure", prob=0.1 + i * 0.02, level=0, ts=400 + i)

    s = calibrator.suggest_thresholds()

    assert s["big"]["ready"] is True
    assert s["exposure"]["ready"] is True
    assert s["big"]["count"] == 16
    assert s["exposure"]["count"] == 16
    assert 0.5 <= float(s["big"]["recommended_override_prob"]) <= 0.99
    assert 0.5 <= float(s["exposure"]["recommended_override_prob"]) <= 0.99
    assert float(s["big"]["recommended_uncertain_low"]) <= float(
        s["big"]["recommended_uncertain_high"]
    )
    assert float(s["exposure"]["recommended_uncertain_low"]) <= float(
        s["exposure"]["recommended_uncertain_high"]
    )


def test_suggest_thresholds_default_when_empty(tmp_path: Path):
    calibrator = PreferenceCalibrator(
        base_dir=tmp_path / "learning", max_points_per_task=200
    )
    s = calibrator.suggest_thresholds()

    assert s["big"]["ready"] is False
    assert s["big"]["count"] == 0
    assert s["big"]["recommended_override_prob"] == 0.9
    assert s["exposure"]["ready"] is False
    assert s["exposure"]["recommended_override_prob"] == 0.9
