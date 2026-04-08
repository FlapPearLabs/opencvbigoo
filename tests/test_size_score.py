"""/infer 中 size_score 与 total_score 归一化测试。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import cast

import cv2
import numpy as np
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from starlette.types import ASGIApp

from src.local_api.app import InferResponse, InferenceDeps, REFERENCE_RATIO, create_app
from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.feedback_store import FeedbackStore


ImageArray = NDArray[np.uint8]
JSONDict = dict[str, object]


class FakeDetector:
    conf_threshold: float
    _ratio: float

    def __init__(self, ratio: float) -> None:
        self.conf_threshold = 0.5
        self._ratio = ratio

    def detect_array(self, image: ImageArray) -> list[JSONDict]:
        _ = image
        return [
            {
                "chest_to_body_ratio": self._ratio,
                "chest_center": [8.0, 8.0],
                "chest_width": 8.0,
                "chest_height": 8.0,
            }
        ]


class FakeEstimator:
    def estimate(self, detection: JSONDict) -> JSONDict:
        ratio_val = detection.get("chest_to_body_ratio", 0.0)
        ratio = float(ratio_val) if isinstance(ratio_val, (int, float)) else 0.0
        return {"ratio": ratio, "is_large": ratio >= 0.55}


class _Level:
    value: str = "large"


class _Decision:
    level: _Level
    confidence: float
    should_like: bool

    def __init__(self) -> None:
        self.level = _Level()
        self.confidence = 0.9
        self.should_like = True


class FakeDecisionEngine:
    def make_decision(self, detections: list[JSONDict]) -> _Decision:
        _ = detections
        return _Decision()


class FakeExposureScorer:
    _exposure: float

    def __init__(self, exposure: float) -> None:
        self._exposure = exposure

    def score(self, image: ImageArray, detection: JSONDict) -> JSONDict:
        _ = image
        _ = detection
        return {
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "exposure": self._exposure,
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        }


def _dummy_image_b64() -> str:
    img = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _infer(tmp_path: Path, ratio: float, exposure: float) -> JSONDict:
    deps = InferenceDeps(
        device="cpu",
        detector=FakeDetector(ratio=ratio),
        estimator=cast(BreastSizeEstimator, cast(object, FakeEstimator())),
        decision_engine=cast(DecisionEngine, cast(object, FakeDecisionEngine())),
        exposure_scorer=FakeExposureScorer(exposure=exposure),
        feedback_store=FeedbackStore(base_dir=tmp_path / "feedback", max_images=5),
    )
    client = TestClient(cast(ASGIApp, cast(object, create_app(deps))))
    res = client.post("/infer", json={"image_base64": _dummy_image_b64()})
    assert res.status_code == 200
    return cast(JSONDict, res.json())


def test_size_score_at_reference_ratio(tmp_path: Path):
    body = _infer(tmp_path, ratio=REFERENCE_RATIO, exposure=0.6)
    assert body["size_score"] == 1.0


def test_size_score_below_reference(tmp_path: Path):
    body = _infer(tmp_path, ratio=0.375, exposure=0.6)
    assert body["size_score"] == 0.5


def test_size_score_above_reference(tmp_path: Path):
    body = _infer(tmp_path, ratio=1.5, exposure=0.6)
    assert body["size_score"] == 1.0


def test_size_score_zero(tmp_path: Path):
    body = _infer(tmp_path, ratio=0.0, exposure=0.6)
    assert body["size_score"] == 0.0


def test_total_score_calculation(tmp_path: Path):
    body = _infer(tmp_path, ratio=0.375, exposure=0.8)
    assert body["size_score"] == 0.5
    assert body["total_score"] == 0.4


def test_total_score_clamped(tmp_path: Path):
    body = _infer(tmp_path, ratio=1.5, exposure=1.0)
    assert body["size_score"] == 1.0
    assert body["total_score"] == 1.0


def test_infer_response_has_size_score():
    fields = InferResponse.model_fields
    assert "size_score" in fields


def test_infer_response_has_total_score():
    fields = InferResponse.model_fields
    assert "total_score" in fields
