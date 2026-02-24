"""暴露评分核心逻辑测试"""

from src.local_api.exposure_score import build_chest_roi, compute_exposure_score


def test_compute_exposure_score_weighted_sum():
    score = compute_exposure_score(
        breast_exposed=0.8, skin_ratio=0.5, breast_weight=0.7
    )
    assert abs(score - 0.71) < 1e-6


def test_build_chest_roi_clips_inside_image():
    detection = {
        "chest_center": [95.0, 95.0],
        "chest_width": 30.0,
        "chest_height": 30.0,
    }
    roi = build_chest_roi(detection, (100, 100, 3))
    assert roi == (80, 80, 100, 100)


def test_build_chest_roi_regular_box():
    detection = {
        "chest_center": [50.0, 50.0],
        "chest_width": 40.0,
        "chest_height": 20.0,
    }
    roi = build_chest_roi(detection, (100, 100, 3))
    assert roi == (30, 40, 70, 60)
