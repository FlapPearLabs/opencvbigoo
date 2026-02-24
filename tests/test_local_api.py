"""本地推理API测试（不加载真实模型）"""

from __future__ import annotations

import base64
import importlib
import io
import zipfile
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.app import InferenceDeps, create_app
from src.local_api.feedback_store import FeedbackStore


class FakeDetector:
    def __init__(self):
        self.conf_threshold = 0.5

    def detect_array(self, image: NDArray[np.generic]) -> list[dict[str, object]]:
        _ = image
        return [
            {
                "box": [0, 0, 10, 10],
                "confidence": 0.9,
                "chest_to_body_ratio": 0.62,
                "chest_center": [8.0, 8.0],
                "chest_width": 8.0,
                "chest_height": 8.0,
                "keypoints": [],
            }
        ]


class FakeExposureScorer:
    def score(
        self, image: NDArray[np.generic], detection: dict[str, object]
    ) -> dict[str, object]:
        _ = image
        _ = detection
        return {
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "exposure": 0.68,
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        }


def _dummy_image_b64() -> str:
    img = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _client(tmp_path: Path):
    TestClient = getattr(importlib.import_module("fastapi.testclient"), "TestClient")
    deps = InferenceDeps(
        device="cpu",
        detector=FakeDetector(),
        estimator=BreastSizeEstimator(conservative=True),
        decision_engine=DecisionEngine(conservative=True),
        exposure_scorer=FakeExposureScorer(),
        feedback_store=FeedbackStore(base_dir=tmp_path / "feedback", max_images=5),
    )
    app = create_app(deps)
    return TestClient(app)


def test_health_and_infer_includes_exposure_fields(tmp_path: Path):
    client = _client(tmp_path)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["ok"] is True
    assert h.json()["device"] == "cpu"
    assert "learning_v2_enabled" in h.json()
    assert "embedding" in h.json()
    assert "calibration" in h.json()
    assert "thresholds" in h.json()
    assert "drift" in h.json()
    assert "ab" in h.json()
    assert "strategy_snapshot_count" in h.json()

    r = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "ratio" in body
    assert "exposure" in body
    assert "breast_exposed" in body
    assert "skin_ratio" in body
    assert "chest_roi" in body
    assert "blur_score" in body
    assert "roi_completeness" in body
    assert "occlusion_score" in body
    assert "learning_prob" in body
    assert "learning_prob_big" in body
    assert "learning_prob_exposure" in body
    assert "learning_prob_big_calibrated" in body
    assert "learning_prob_exposure_calibrated" in body
    assert "learning_active" in body
    assert "learning_active_exposure" in body
    assert "needs_user_feedback" in body
    assert "feedback_hint" in body
    assert "learning_v2_enabled" in body
    assert "learning_v2_mode" in body
    assert "learning_ab_enabled" in body
    assert "learning_ab_bucket" in body
    assert "learning_ab_override_rate" in body
    assert "base_should_like" in body
    assert "shadow_should_like_v2" in body
    assert "learning_override_applied" in body
    assert "embedding" in body


def test_feedback_and_export_endpoints(tmp_path: Path):
    client = _client(tmp_path)

    health = client.get("/health")
    token = health.json().get("control_token", "")
    headers = {"x-bigo-token": token}

    heartbeat = client.post("/heartbeat")
    assert heartbeat.status_code == 200

    fb = client.post(
        "/feedback",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/abc",
            "label": "both",
            "ratio": 0.62,
            "exposure": 0.68,
            "confidence": 0.88,
            "save_roi": True,
            "image_base64": _dummy_image_b64(),
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        },
    )
    assert fb.status_code == 200
    assert fb.json()["ok"] is True

    suggest = client.get("/feedback/suggest-thresholds", headers=headers)
    assert suggest.status_code == 200
    body = suggest.json()
    assert "near_large_threshold" in body
    assert "exposure_threshold" in body

    exp = client.get("/feedback/export", headers=headers)
    assert exp.status_code == 200
    data = exp.content
    zf = zipfile.ZipFile(io.BytesIO(data), "r")
    names = set(zf.namelist())
    assert "metadata.jsonl" in names
