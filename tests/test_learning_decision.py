"""学习模式混合决策测试。"""

from __future__ import annotations

import base64
import importlib
import time
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.app import InferenceDeps, create_app
from src.local_api.feedback_store import FeedbackStore
from src.local_api.learning_metrics_store import LearningMetricsStore
from src.local_api.learning_store import LearningStore


class FakeDetector:
    def __init__(self):
        self.conf_threshold = 0.5

    def detect_array(self, image: NDArray[np.generic]) -> list[dict[str, object]]:
        _ = image
        return [
            {
                "box": [0, 0, 10, 10],
                "confidence": 0.7,
                "chest_to_body_ratio": 0.45,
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
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "exposure": 0.1,
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        }


class StubLearningModel:
    def __init__(self, active: bool, prob: float, threshold: float = 0.9):
        self._active = active
        self._prob = prob
        self._threshold = threshold

    def status(self) -> dict[str, object]:
        return {
            "active": self._active,
            "override_prob": self._threshold,
            "pos_samples": 100 if self._active else 0,
            "model_version": "stub-v1" if self._active else "",
        }

    def predict_proba(self, features: dict[str, object]) -> float:
        _ = features
        return self._prob

    def train_incremental(self, samples: list[dict[str, object]]) -> dict[str, object]:
        _ = samples
        return self.status()

    def rollback(self) -> bool:
        return False

    def reset(self) -> None:
        self._active = False


class StubEmbeddingExtractor:
    def extract(
        self,
        image: NDArray[np.generic],
        chest_roi: dict[str, int] | None,
    ) -> list[float]:
        _ = image
        _ = chest_roi
        return [0.1, 0.2, 0.3, 0.4]

    def info(self) -> dict[str, object]:
        return {"embedding_dim": 4, "backend": "stub", "device": "cpu"}


def _dummy_image_b64() -> str:
    img = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _dummy_image_b64_high_quality() -> str:
    rng = np.random.default_rng(42)
    img = rng.integers(0, 256, size=(32, 32, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _client(
    tmp_path: Path,
    model: StubLearningModel,
    learning_v2_enabled: bool = False,
    exposure_model: StubLearningModel | None = None,
):
    TestClient = getattr(importlib.import_module("fastapi.testclient"), "TestClient")
    deps = InferenceDeps(
        device="cpu",
        detector=FakeDetector(),
        estimator=BreastSizeEstimator(conservative=True),
        decision_engine=DecisionEngine(conservative=True),
        exposure_scorer=FakeExposureScorer(),
        feedback_store=FeedbackStore(base_dir=tmp_path / "feedback", max_images=5),
        learning_store=LearningStore(base_dir=tmp_path / "learning", max_samples=100),
        learning_metrics_store=LearningMetricsStore(
            base_dir=tmp_path / "learning_metrics"
        ),
        learning_model=model,
        learning_model_exposure=exposure_model,
        embedding_extractor=StubEmbeddingExtractor() if learning_v2_enabled else None,
        learning_v2_enabled=learning_v2_enabled,
    )
    app = create_app(deps)
    return TestClient(app)


def test_infer_unchanged_when_inactive(tmp_path: Path):
    client = _client(tmp_path, StubLearningModel(active=False, prob=0.99))
    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["should_like"] is False
    assert "learning_prob_big" in body
    assert "learning_prob_exposure" in body
    assert body["learning_active"] is False
    assert body["learning_active_exposure"] is False
    assert body["needs_user_feedback"] is False
    assert "learning_ab_enabled" in body
    assert "learning_ab_bucket" in body
    assert "learning_ab_override_rate" in body


def test_override_true(tmp_path: Path):
    client = _client(tmp_path, StubLearningModel(active=True, prob=0.95, threshold=0.9))
    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64_high_quality(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["should_like"] is True
    assert body["learning_active"] is True
    assert body["learning_active_exposure"] is False
    assert body["needs_user_feedback"] is True
    assert body["feedback_hint"] == "override"


def test_uncertain_feedback_prompt(tmp_path: Path):
    client = _client(tmp_path, StubLearningModel(active=True, prob=0.5, threshold=0.9))
    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["should_like"] is False
    assert body["learning_active"] is True
    assert body["needs_user_feedback"] is True
    assert body["feedback_hint"] == "uncertain"


def test_infer_v2_embedding_output(tmp_path: Path):
    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
    )
    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["learning_v2_enabled"] is True
    assert isinstance(body["embedding"], list)
    assert len(body["embedding"]) == 4


def test_v2_shadow_mode_no_override(tmp_path: Path):
    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
    )
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}
    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": True},
    )
    assert mode.status_code == 200

    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    body = res.json()
    assert body["learning_v2_mode"] == "shadow"
    assert body["base_should_like"] is False
    assert body["shadow_should_like_v2"] is True
    assert body["learning_override_applied"] is False
    assert body["should_like"] is False


def test_dual_head_requires_exposure_override(tmp_path: Path):
    big_model = StubLearningModel(active=True, prob=0.95, threshold=0.9)
    exposure_model = StubLearningModel(active=True, prob=0.2, threshold=0.9)
    client = _client(
        tmp_path, big_model, learning_v2_enabled=True, exposure_model=exposure_model
    )

    mode = client.post(
        "/learning/mode",
        headers={"x-bigo-token": client.get("/health").json()["control_token"]},
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    res = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    )
    body = res.json()
    assert body["learning_active"] is True
    assert body["learning_active_exposure"] is True
    assert body["should_like"] is False
    assert body["shadow_should_like_v2"] is False


def test_uncertain_prompt_budget_limit(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", "1")
    monkeypatch.setenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", "1")
    client = _client(tmp_path, StubLearningModel(active=True, prob=0.5, threshold=0.9))

    payload = {
        "image_base64": _dummy_image_b64(),
        "conf_threshold": 0.5,
        "near_large_threshold": 0.55,
        "exposure_threshold": 0.35,
    }
    first = client.post("/infer", json=payload).json()
    time.sleep(1.1)
    second = client.post("/infer", json=payload).json()

    assert first["needs_user_feedback"] is True
    assert second["needs_user_feedback"] is False

    monkeypatch.delenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", raising=False)
    monkeypatch.delenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", raising=False)


def test_prompt_optimizer_suppresses_low_value_uncertain_first(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", "2")
    monkeypatch.setenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", "1")
    client = _client(tmp_path, StubLearningModel(active=True, prob=0.5, threshold=0.9))

    payload = {
        "image_base64": _dummy_image_b64_high_quality(),
        "conf_threshold": 0.5,
        "near_large_threshold": 0.55,
        "exposure_threshold": 0.35,
    }
    first = client.post("/infer", json=payload).json()
    time.sleep(1.1)
    second = client.post("/infer", json=payload).json()

    assert first["feedback_hint"] == "uncertain"
    assert first["needs_user_feedback"] is True
    assert second["needs_user_feedback"] is False
    assert second["feedback_hint"] == ""

    monkeypatch.delenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", raising=False)
    monkeypatch.delenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", raising=False)


def test_prompt_optimizer_keeps_high_value_override_under_pressure(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", "2")
    monkeypatch.setenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", "1")
    client = _client(tmp_path, StubLearningModel(active=True, prob=0.95, threshold=0.9))

    payload = {
        "image_base64": _dummy_image_b64_high_quality(),
        "conf_threshold": 0.5,
        "near_large_threshold": 0.55,
        "exposure_threshold": 0.35,
    }
    first = client.post("/infer", json=payload).json()
    time.sleep(1.1)
    second = client.post("/infer", json=payload).json()

    assert first["feedback_hint"] == "override"
    assert first["needs_user_feedback"] is True
    assert second["feedback_hint"] == "override"
    assert second["needs_user_feedback"] is True

    monkeypatch.delenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", raising=False)
    monkeypatch.delenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", raising=False)


def test_drift_degraded_blocks_override(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", "0.8")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", "1")

    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
        exposure_model=StubLearningModel(active=True, prob=0.95, threshold=0.9),
    )

    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}
    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200
    assert mode.json()["learning_v2_mode"] == "active"

    confirm_payload = {
        "url": "u-drift",
        "label": "neg",
        "ratio": 0.2,
        "exposure": 0.1,
        "breast_exposed": 0.1,
        "skin_ratio": 0.1,
        "confidence": 0.5,
        "roi_w": 80,
        "roi_h": 60,
        "source": "confirm",
        "confirm_is_accurate": False,
        "predicted_like": True,
        "predicted_like_base": False,
        "feedback_hint": "override",
        "train": False,
    }
    assert (
        client.post(
            "/learning/record", headers=headers, json={**confirm_payload, "ts": 10}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/record", headers=headers, json={**confirm_payload, "ts": 11}
        ).status_code
        == 200
    )

    status = client.get("/learning/status", headers=headers).json()
    assert status["drift"]["degraded"] is True
    assert status["learning_v2_mode"] == "shadow"

    infer = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
        },
    ).json()
    assert infer["shadow_should_like_v2"] is True
    assert infer["learning_override_applied"] is False
    assert infer["should_like"] is False

    monkeypatch.delenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", raising=False)


def test_ab_split_blocks_or_allows_override(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", "0")
    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
        exposure_model=StubLearningModel(active=True, prob=0.95, threshold=0.9),
    )

    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    ab_control = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 0.0},
    )
    assert ab_control.status_code == 200

    infer_control = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
            "ab_key": "video-control",
        },
    ).json()
    assert infer_control["learning_ab_enabled"] is True
    assert infer_control["learning_ab_bucket"] == "control"
    assert infer_control["shadow_should_like_v2"] is True
    assert infer_control["learning_override_applied"] is False
    assert infer_control["should_like"] is False

    ab_treatment = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 1.0},
    )
    assert ab_treatment.status_code == 200

    infer_treatment = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64_high_quality(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
            "ab_key": "video-treatment",
        },
    ).json()
    assert infer_treatment["learning_ab_enabled"] is True
    assert infer_treatment["learning_ab_bucket"] == "treatment"
    assert infer_treatment["learning_override_applied"] is True
    assert infer_treatment["should_like"] is True

    monkeypatch.delenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", raising=False)


def test_quality_low_blocks_override_even_in_treatment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", "0")
    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
        exposure_model=StubLearningModel(active=True, prob=0.95, threshold=0.9),
    )

    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}
    assert (
        client.post(
            "/learning/mode",
            headers=headers,
            json={"enabled": True, "shadow_only": False},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/ab",
            headers=headers,
            json={"enabled": True, "override_rate": 1.0},
        ).status_code
        == 200
    )

    infer = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
            "ab_key": "quality-low",
        },
    ).json()
    assert infer["shadow_should_like_v2"] is True
    assert infer["learning_override_applied"] is False
    assert infer["should_like"] is False
    assert infer["feedback_hint"] == "quality_low"

    monkeypatch.delenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", raising=False)


def test_edge_unready_blocks_override_even_in_treatment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", "1")

    client = _client(
        tmp_path,
        StubLearningModel(active=True, prob=0.95, threshold=0.9),
        learning_v2_enabled=True,
        exposure_model=StubLearningModel(active=True, prob=0.95, threshold=0.9),
    )

    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    ab = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 1.0},
    )
    assert ab.status_code == 200

    infer = client.post(
        "/infer",
        json={
            "image_base64": _dummy_image_b64_high_quality(),
            "conf_threshold": 0.5,
            "near_large_threshold": 0.55,
            "exposure_threshold": 0.35,
            "ab_key": "edge-unready",
        },
    )
    assert infer.status_code == 200
    body = infer.json()
    assert body["shadow_should_like_v2"] is True
    assert body["should_like"] is False
    assert body["feedback_hint"] == "edge_unready"

    monkeypatch.delenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", raising=False)


def test_concurrent_prompts_budget_management(tmp_path: Path, monkeypatch):
    """测试并发 prompts 的预算管理"""
    import concurrent.futures

    monkeypatch.setenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", "3")
    monkeypatch.setenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", "1")

    client = _client(tmp_path, StubLearningModel(active=True, prob=0.5, threshold=0.9))

    payload = {
        "image_base64": _dummy_image_b64_high_quality(),
        "conf_threshold": 0.5,
        "near_large_threshold": 0.55,
        "exposure_threshold": 0.35,
    }

    results = []

    def make_request(i):
        try:
            resp = client.post("/infer", json=payload)
            return (i, resp.status_code, resp.json().get("needs_user_feedback", False))
        except Exception as e:
            return (i, -1, str(e))

    # 发送 5 个并发请求
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(make_request, i) for i in range(5)]
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())

    # 验证：至少有一个请求成功
    successful = [r for r in results if r[1] == 200]
    assert len(successful) >= 1, "At least one request should succeed"

    # 验证：needs_user_feedback 的数量不超过预算
    prompts = [r for r in successful if r[2] is True]
    assert len(prompts) <= 3, f"Prompts should not exceed budget: {len(prompts)}"

    monkeypatch.delenv("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR", raising=False)
    monkeypatch.delenv("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS", raising=False)
