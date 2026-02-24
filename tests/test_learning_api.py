"""学习模式 API 测试。"""

from __future__ import annotations

import base64
import importlib
import io
import json
import zipfile
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.app import InferenceDeps, create_app
from src.local_api.feedback_store import FeedbackStore
from src.local_api.learning_metrics_store import (
    LearningAuditStore,
    LearningMetricsStore,
)
from src.local_api.learning_model import LearningModel
from src.local_api.preference_calibrator import PreferenceCalibrator
from src.local_api.learning_store import LearningStore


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


class FakeEmbeddingExtractor:
    def extract(
        self,
        image: NDArray[np.generic],
        chest_roi: dict[str, int] | None,
    ) -> list[float]:
        _ = image
        _ = chest_roi
        return [0.1, 0.2, 0.3, 0.4]

    def info(self) -> dict[str, object]:
        return {"embedding_dim": 4, "backend": "fake", "device": "cpu"}


def _dummy_image_b64() -> str:
    img = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _client(tmp_path: Path, with_v2: bool = False):
    TestClient = getattr(importlib.import_module("fastapi.testclient"), "TestClient")
    deps = InferenceDeps(
        device="cpu",
        detector=FakeDetector(),
        estimator=BreastSizeEstimator(conservative=True),
        decision_engine=DecisionEngine(conservative=True),
        exposure_scorer=FakeExposureScorer(),
        feedback_store=FeedbackStore(base_dir=tmp_path / "feedback", max_images=5),
        learning_store=LearningStore(base_dir=tmp_path / "learning", max_samples=100),
        learning_metrics_store=LearningMetricsStore(base_dir=tmp_path / "learning"),
        learning_audit_store=LearningAuditStore(base_dir=tmp_path / "learning"),
        learning_model=LearningModel(
            base_dir=tmp_path / "learning_model",
            min_pos_samples=2,
            embedding_dim=4 if with_v2 else 0,
        ),
        learning_model_exposure=LearningModel(
            base_dir=tmp_path / "learning_model_exposure",
            min_pos_samples=2,
            embedding_dim=4 if with_v2 else 0,
        ),
        preference_calibrator=PreferenceCalibrator(
            base_dir=tmp_path / "learning",
            max_points_per_task=200,
        ),
        embedding_extractor=FakeEmbeddingExtractor() if with_v2 else None,
        learning_v2_enabled=with_v2,
    )
    app = create_app(deps)
    return TestClient(app)


def test_learning_status_requires_token(tmp_path: Path):
    client = _client(tmp_path)
    res = client.get("/learning/status")
    assert res.status_code == 401


def test_learning_enable_and_record(tmp_path: Path):
    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    enabled = client.post("/learning/enable", headers=headers, json={"enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["ok"] is True

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/abc",
            "ts": 1,
            "label": "pos",
            "ratio": 0.75,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "train": True,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["ok"] is True

    status = client.get("/learning/status", headers=headers)
    assert status.status_code == 200
    body = status.json()
    assert body["enabled"] is True
    assert "learning_v2_enabled" in body
    assert body["stats"]["samples_pos"] >= 1
    assert "uncertain_low" in body["model"]
    assert "uncertain_high" in body["model"]
    assert "prompt_budget_per_hour" in body["model"]
    assert "train_budget_per_hour" in body["model"]
    assert "learning_v2_mode" in body["model"]
    assert "replay_enabled" in body["model"]
    assert "model_exposure" in body
    assert "metrics" in body
    assert "thresholds" in body
    assert "drift" in body
    assert "audit" in body
    assert "ab" in body
    assert "strategy_snapshot_count" in body


def test_learning_record_neg_label(tmp_path: Path):
    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    client.post("/learning/enable", headers=headers, json={"enabled": True})
    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/neg",
            "ts": 2,
            "label": "neg",
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.3,
            "roi_w": 80,
            "roi_h": 60,
            "train": True,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["ok"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["stats"]["samples_neg"] >= 1


def test_learning_record_with_embedding(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/emb",
            "ts": 3,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.75,
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "embedding": [0.1, 0.2, 0.3, 0.4],
            "train": True,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["ok"] is True


def test_learning_record_with_levels(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/level",
            "ts": 4,
            "label": "weak_neg",
            "ratio": 0.6,
            "exposure": 0.55,
            "breast_exposed": 0.5,
            "skin_ratio": 0.4,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "big_level": 4,
            "exposure_level": 2,
            "blur_score": 0.8,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "train": True,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["ok"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["stats"]["avg_big_level"] >= 0
    assert status["stats"]["avg_exposure_level"] >= 0


def test_learning_record_updates_calibration_stats(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/calib",
            "ts": 5,
            "label": "weak_neg",
            "ratio": 0.6,
            "exposure": 0.5,
            "breast_exposed": 0.5,
            "skin_ratio": 0.4,
            "confidence": 0.8,
            "roi_w": 120,
            "roi_h": 80,
            "big_level": 4,
            "exposure_level": 1,
            "learning_prob": 0.7,
            "learning_prob_exposure": 0.25,
            "train": True,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["ok"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["calibration"]["big"]["count"] >= 1
    assert status["calibration"]["exposure"]["count"] >= 1


def test_learning_mode_endpoint(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode_shadow = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": True},
    )
    assert mode_shadow.status_code == 200
    assert mode_shadow.json()["learning_v2_mode"] == "shadow"

    mode_active = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode_active.status_code == 200
    assert mode_active.json()["learning_v2_mode"] == "active"


def test_learning_ab_endpoint(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    ab = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 0.25},
    )
    assert ab.status_code == 200
    assert ab.json()["ok"] is True
    assert ab.json()["ab"]["enabled"] is True
    assert float(ab.json()["ab"]["override_rate"]) == 0.25

    status = client.get("/learning/status", headers=headers).json()
    assert status["ab"]["enabled"] is True
    assert float(status["ab"]["override_rate"]) == 0.25


def test_learning_mode_endpoint_reject_without_v2(tmp_path: Path):
    client = _client(tmp_path, with_v2=False)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": True},
    )
    assert mode.status_code == 400


def test_learning_rollback_endpoint(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    payload = {
        "url": "u-rb",
        "label": "pos",
        "ratio": 0.75,
        "exposure": 0.7,
        "breast_exposed": 0.8,
        "skin_ratio": 0.4,
        "confidence": 0.9,
        "roi_w": 120,
        "roi_h": 80,
        "train": True,
    }
    first = client.post("/learning/record", headers=headers, json={**payload, "ts": 11})
    second = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 12}
    )
    assert first.status_code == 200
    assert second.status_code == 200

    before = client.get("/learning/status", headers=headers).json()
    ver_before = str(before["model"].get("model_version", ""))

    rb = client.post("/learning/rollback", headers=headers)
    assert rb.status_code == 200
    body = rb.json()
    assert body["ok"] is True
    assert body["rolled_back"] is True
    assert "restored_strategy" in body

    after = client.get("/learning/status", headers=headers).json()
    ver_after = str(after["model"].get("model_version", ""))
    assert ver_after != ""
    assert ver_after != ver_before


def test_learning_rollback_restores_strategy_snapshot(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    payload = {
        "url": "u-rb2",
        "label": "pos",
        "ratio": 0.75,
        "exposure": 0.7,
        "breast_exposed": 0.8,
        "skin_ratio": 0.4,
        "confidence": 0.9,
        "roi_w": 120,
        "roi_h": 80,
        "train": True,
    }

    first = client.post("/learning/record", headers=headers, json={**payload, "ts": 21})
    assert first.status_code == 200

    threshold_a = client.post(
        "/learning/thresholds",
        headers=headers,
        json={"big_override_prob": 0.81, "exposure_override_prob": 0.79},
    )
    assert threshold_a.status_code == 200
    ab_a = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 0.8},
    )
    assert ab_a.status_code == 200

    second = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 22}
    )
    assert second.status_code == 200

    threshold_b = client.post(
        "/learning/thresholds",
        headers=headers,
        json={"big_override_prob": 0.95, "exposure_override_prob": 0.95},
    )
    assert threshold_b.status_code == 200
    ab_b = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 0.1},
    )
    assert ab_b.status_code == 200

    rb = client.post("/learning/rollback", headers=headers)
    assert rb.status_code == 200
    body = rb.json()
    assert body["rolled_back"] is True
    assert body["restored_strategy"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert abs(float(status["thresholds"]["big_override_prob"]) - 0.81) < 1e-6
    assert abs(float(status["thresholds"]["exposure_override_prob"]) - 0.79) < 1e-6
    assert status["ab"]["enabled"] is True
    assert abs(float(status["ab"]["override_rate"]) - 0.8) < 1e-6


def test_learning_suggest_and_apply_thresholds(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    for i in range(12):
        if i < 6:
            lv = 4
            prob = 0.75 + i * 0.02
        else:
            lv = 0
            prob = 0.12 + (i - 6) * 0.03
        rec = client.post(
            "/learning/record",
            headers=headers,
            json={
                "url": f"u-suggest-{i}",
                "ts": 200 + i,
                "label": "weak_neg",
                "ratio": 0.5,
                "exposure": 0.5,
                "breast_exposed": 0.5,
                "skin_ratio": 0.4,
                "confidence": 0.7,
                "roi_w": 100,
                "roi_h": 80,
                "big_level": lv,
                "exposure_level": lv,
                "learning_prob": prob,
                "learning_prob_exposure": prob,
                "train": False,
            },
        )
        assert rec.status_code == 200

    suggest = client.get("/learning/suggest-thresholds", headers=headers)
    assert suggest.status_code == 200
    s = suggest.json()
    assert s["ok"] is True
    assert s["suggestions"]["big"]["count"] >= 12
    assert s["suggestions"]["exposure"]["count"] >= 12

    apply_res = client.post(
        "/learning/thresholds",
        headers=headers,
        json={
            "big_override_prob": s["suggestions"]["big"]["recommended_override_prob"],
            "exposure_override_prob": s["suggestions"]["exposure"][
                "recommended_override_prob"
            ],
            "uncertain_low": min(
                s["suggestions"]["big"]["recommended_uncertain_low"],
                s["suggestions"]["exposure"]["recommended_uncertain_low"],
            ),
            "uncertain_high": max(
                s["suggestions"]["big"]["recommended_uncertain_high"],
                s["suggestions"]["exposure"]["recommended_uncertain_high"],
            ),
        },
    )
    assert apply_res.status_code == 200
    assert apply_res.json()["ok"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["model"]["override_prob_effective"] >= 0.5
    assert status["model_exposure"]["override_prob_effective"] >= 0.5
    assert (
        status["thresholds"]["uncertain_low"] <= status["thresholds"]["uncertain_high"]
    )


def test_learning_drift_auto_degrade(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", "0.8")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", "1")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200
    assert mode.json()["learning_v2_mode"] == "active"

    payload = {
        "url": "u-drift",
        "label": "neg",
        "ratio": 0.3,
        "exposure": 0.2,
        "breast_exposed": 0.2,
        "skin_ratio": 0.2,
        "confidence": 0.7,
        "roi_w": 80,
        "roi_h": 60,
        "source": "confirm",
        "confirm_is_accurate": False,
        "predicted_like": True,
        "predicted_like_base": False,
        "feedback_hint": "override",
        "train": False,
    }
    first = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 300}
    )
    second = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 301}
    )
    assert first.status_code == 200
    assert second.status_code == 200

    status = client.get("/learning/status", headers=headers).json()
    assert status["drift"]["degraded"] is True
    assert status["drift"]["reason"] == "override_precision_low"
    assert status["learning_v2_mode"] == "shadow"

    mode_retry = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode_retry.status_code == 200
    assert mode_retry.json()["learning_v2_mode"] == "shadow"


def test_learning_drift_auto_recover(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", "0.8")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", "1")
    monkeypatch.setenv("BIGO_LEARN_RECOVERY_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_RECOVERY_OVERRIDE_PRECISION_MIN", "0.5")
    monkeypatch.setenv("BIGO_LEARN_RECOVERY_SHADOW_WIN_RATE_MIN", "0.5")
    monkeypatch.setenv("BIGO_LEARN_RECOVERY_COOLDOWN_SECONDS", "1")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    bad_payload = {
        "url": "u-recover-bad",
        "label": "neg",
        "ratio": 0.3,
        "exposure": 0.2,
        "breast_exposed": 0.2,
        "skin_ratio": 0.2,
        "confidence": 0.7,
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
            "/learning/record", headers=headers, json={**bad_payload, "ts": 401}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/record", headers=headers, json={**bad_payload, "ts": 402}
        ).status_code
        == 200
    )

    degraded = client.get("/learning/status", headers=headers).json()
    assert degraded["drift"]["degraded"] is True
    assert degraded["learning_v2_mode"] == "shadow"

    good_payload = {
        **bad_payload,
        "url": "u-recover-good",
        "confirm_is_accurate": True,
    }
    assert (
        client.post(
            "/learning/record", headers=headers, json={**good_payload, "ts": 403}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/record", headers=headers, json={**good_payload, "ts": 404}
        ).status_code
        == 200
    )

    recovered = client.get("/learning/status", headers=headers).json()
    assert recovered["drift"]["degraded"] is False
    assert recovered["learning_v2_mode"] == "active"
    assert int(recovered["drift"]["recover_count"]) >= 1


def test_learning_runtime_state_persist_after_restart(tmp_path: Path):
    client1 = _client(tmp_path, with_v2=True)
    token1 = client1.get("/health").json()["control_token"]
    headers1 = {"x-bigo-token": token1}

    enable = client1.post("/learning/enable", headers=headers1, json={"enabled": True})
    assert enable.status_code == 200
    mode = client1.post(
        "/learning/mode",
        headers=headers1,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200
    thresholds = client1.post(
        "/learning/thresholds",
        headers=headers1,
        json={
            "big_override_prob": 0.84,
            "exposure_override_prob": 0.81,
            "uncertain_low": 0.31,
            "uncertain_high": 0.61,
        },
    )
    assert thresholds.status_code == 200
    ab = client1.post(
        "/learning/ab",
        headers=headers1,
        json={"enabled": True, "override_rate": 0.35},
    )
    assert ab.status_code == 200

    status1 = client1.get("/learning/status", headers=headers1).json()
    assert status1["enabled"] is True
    assert status1["learning_v2_mode"] == "active"

    client2 = _client(tmp_path, with_v2=True)
    token2 = client2.get("/health").json()["control_token"]
    headers2 = {"x-bigo-token": token2}
    status2 = client2.get("/learning/status", headers=headers2).json()

    assert status2["enabled"] is True
    assert status2["learning_v2_mode"] == "active"
    assert abs(float(status2["thresholds"]["big_override_prob"]) - 0.84) < 1e-6
    assert abs(float(status2["thresholds"]["exposure_override_prob"]) - 0.81) < 1e-6
    assert abs(float(status2["thresholds"]["uncertain_low"]) - 0.31) < 1e-6
    assert abs(float(status2["thresholds"]["uncertain_high"]) - 0.61) < 1e-6
    assert status2["ab"]["enabled"] is True
    assert abs(float(status2["ab"]["override_rate"]) - 0.35) < 1e-6


def test_learning_reset(tmp_path: Path):
    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    client.post("/learning/enable", headers=headers, json={"enabled": True})
    client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u",
            "ts": 1,
            "label": "pos",
            "ratio": 0.75,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "big_level": 4,
            "exposure_level": 3,
            "learning_prob": 0.92,
            "learning_prob_exposure": 0.85,
            "train": True,
        },
    )

    reset = client.post("/learning/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["ok"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["stats"]["total_samples"] == 0
    assert status["metrics"]["total_events"] == 0
    assert status["calibration"]["big"]["count"] == 0
    assert status["calibration"]["exposure"]["count"] == 0
    assert status["drift"]["degraded"] is False
    assert status["thresholds"]["big_override_prob"] is None
    assert status["thresholds"]["exposure_override_prob"] is None
    assert status["ab"]["enabled"] is False


def test_learning_train_budget_limit(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", "1")
    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    payload = {
        "url": "u",
        "ts": 1,
        "label": "pos",
        "ratio": 0.75,
        "exposure": 0.7,
        "breast_exposed": 0.8,
        "skin_ratio": 0.4,
        "confidence": 0.9,
        "roi_w": 120,
        "roi_h": 80,
        "train": True,
    }
    first = client.post("/learning/record", headers=headers, json=payload)
    second = client.post("/learning/record", headers=headers, json={**payload, "ts": 2})

    assert first.status_code == 200
    assert first.json()["trained"] is True
    assert second.status_code == 200
    assert second.json()["trained"] is False
    assert second.json()["train_limited"] is True

    status = client.get("/learning/status", headers=headers).json()
    assert status["model"]["train_used_last_hour"] == 1
    monkeypatch.delenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", raising=False)


def test_learning_replay_batch_used(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_REPLAY_ENABLED", "1")
    monkeypatch.setenv("BIGO_LEARN_REPLAY_BATCH_SIZE", "2")
    monkeypatch.setenv("BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES", "1")

    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    payload = {
        "url": "u-replay",
        "ts": 1,
        "label": "pos",
        "ratio": 0.7,
        "exposure": 0.6,
        "breast_exposed": 0.7,
        "skin_ratio": 0.4,
        "confidence": 0.8,
        "roi_w": 100,
        "roi_h": 80,
        "train": True,
    }
    first = client.post("/learning/record", headers=headers, json=payload)
    second = client.post(
        "/learning/record",
        headers=headers,
        json={**payload, "ts": 2, "label": "neg"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["replay_used"] >= 1

    monkeypatch.delenv("BIGO_LEARN_REPLAY_ENABLED", raising=False)
    monkeypatch.delenv("BIGO_LEARN_REPLAY_BATCH_SIZE", raising=False)
    monkeypatch.delenv("BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES", raising=False)


def test_learning_metrics_confirm_flow(tmp_path: Path):
    client = _client(tmp_path)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-confirm",
            "ts": 10,
            "label": "neg",
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.5,
            "roi_w": 90,
            "roi_h": 70,
            "source": "confirm",
            "confirm_is_accurate": False,
            "predicted_like": True,
            "predicted_like_base": False,
            "learning_prob": 0.55,
            "learning_v2_mode": "shadow",
            "feedback_hint": "uncertain",
            "train": True,
        },
    )
    assert rec.status_code == 200

    metrics = client.get("/learning/metrics", headers=headers)
    assert metrics.status_code == 200
    m = metrics.json()
    assert m["stats"]["confirm_events"] >= 1
    assert isinstance(m["stats"]["overall_precision"], float)
    assert "shadow_diff_confirms" in m["stats"]
    assert "shadow_v2_win_rate" in m["stats"]
    assert len(m["recent"]) >= 1

    exp = client.get("/learning/metrics/export", headers=headers)
    assert exp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(exp.content), "r")
    names = set(zf.namelist())
    assert "learning_metrics_summary.json" in names
    assert "learning_metrics.jsonl" in names


def test_learning_audit_endpoint_and_export_bundle(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": True},
    )
    assert mode.status_code == 200

    thresholds = client.post(
        "/learning/thresholds",
        headers=headers,
        json={"big_override_prob": 0.88, "exposure_override_prob": 0.82},
    )
    assert thresholds.status_code == 200

    ab = client.post(
        "/learning/ab",
        headers=headers,
        json={"enabled": True, "override_rate": 0.4},
    )
    assert ab.status_code == 200

    audit = client.get("/learning/audit", headers=headers)
    assert audit.status_code == 200
    a = audit.json()
    assert a["stats"]["total_events"] >= 2
    assert a["stats"]["by_action"].get("learning_mode", 0) >= 1
    assert a["stats"]["by_action"].get("learning_thresholds", 0) >= 1
    assert a["stats"]["by_action"].get("learning_ab", 0) >= 1

    audit_exp = client.get("/learning/audit/export", headers=headers)
    assert audit_exp.status_code == 200
    audit_zip = zipfile.ZipFile(io.BytesIO(audit_exp.content), "r")
    audit_names = set(audit_zip.namelist())
    assert "learning_audit.jsonl" in audit_names
    assert "learning_audit_summary.json" in audit_names

    exp = client.get("/learning/export", headers=headers)
    assert exp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(exp.content), "r")
    names = set(zf.namelist())
    assert "learning_samples.jsonl" in names
    assert "learning_metrics.jsonl" in names
    assert "learning_audit.jsonl" in names
    assert "learning_audit_summary.json" in names
    assert "model_status_big.json" in names
    assert "model_status_exposure.json" in names
    assert "preference_calibration_stats.json" in names
    assert "learning_status_snapshot.json" in names


def test_feedback_label_trains_exposure_model(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    fb = client.post(
        "/feedback",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/fb-exp",
            "label": "exposed",
            "ratio": 0.4,
            "exposure": 0.85,
            "confidence": 0.9,
            "save_roi": False,
            "image_base64": _dummy_image_b64(),
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        },
    )
    assert fb.status_code == 200

    status = client.get("/learning/status", headers=headers).json()
    assert status["stats"]["total_samples"] >= 1
    assert status["model_exposure"]["pos_samples"] >= 1


def _read_learning_samples_from_export(
    client, headers: dict[str, str]
) -> list[dict[str, object]]:
    exp = client.get("/learning/export", headers=headers)
    assert exp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(exp.content), "r")
    raw = zf.read("learning_samples.jsonl").decode("utf-8")
    rows: list[dict[str, object]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def test_learning_record_phase_a_legacy_mapping(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/legacy-edge",
            "ts": 6001,
            "label": "pos",
            "ratio": 0.7,
            "exposure": 0.2,
            "breast_exposed": 0.3,
            "skin_ratio": 0.2,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "blur_score": 0.05,
            "roi_completeness": 0.3,
            "occlusion_score": 0.7,
            "quality_pass": False,
            "train": False,
        },
    )
    assert rec.status_code == 200

    rows = _read_learning_samples_from_export(client, headers)
    saved = rows[-1]
    assert saved["sample_type"] == "edge_pos"
    assert saved["sample_weight"] == 0.3
    assert saved["quality_pass"] is False


def test_learning_record_phase_a_explicit_fields_are_persisted(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "https://www.douyin.com/video/phase-a-explicit",
            "ts": 6002,
            "label": "neg",
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.5,
            "roi_w": 90,
            "roi_h": 70,
            "event_id": "evt-explicit",
            "frame_ts": 6002001,
            "sample_type": "hard_neg",
            "sample_weight": 1.2,
            "edge_tags": ["occlusion"],
            "quality_pass": False,
            "event_score": 0.44,
            "train": False,
        },
    )
    assert rec.status_code == 200

    rows = _read_learning_samples_from_export(client, headers)
    saved = rows[-1]
    assert saved["event_id"] == "evt-explicit"
    assert saved["frame_ts"] == 6002001
    assert saved["sample_type"] == "hard_neg"
    assert saved["sample_weight"] == 1.2
    assert saved["edge_tags"] == ["occlusion"]
    assert saved["quality_pass"] is False
    assert saved["event_score"] == 0.44


def test_learning_record_phase_a_neg_ratio_checks_replay_batch(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_REPLAY_ENABLED", "1")
    monkeypatch.setenv("BIGO_LEARN_REPLAY_BATCH_SIZE", "4")
    monkeypatch.setenv("BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES", "1")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    neg_seed = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-seed-neg",
            "ts": 7001,
            "label": "neg",
            "ratio": 0.1,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.4,
            "roi_w": 100,
            "roi_h": 70,
            "sample_type": "hard_neg",
            "sample_weight": 1.2,
            "quality_pass": False,
            "train": False,
        },
    )
    assert neg_seed.status_code == 200

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-pos-after-neg",
            "ts": 7002,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "sample_type": "clean_pos",
            "sample_weight": 1.0,
            "quality_pass": True,
            "train": True,
        },
    )
    assert rec.status_code == 200
    body = rec.json()
    assert body["trained"] is True
    assert body["train_limited"] is False

    monkeypatch.delenv("BIGO_LEARN_REPLAY_ENABLED", raising=False)
    monkeypatch.delenv("BIGO_LEARN_REPLAY_BATCH_SIZE", raising=False)
    monkeypatch.delenv("BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES", raising=False)


def test_learning_record_quality_gate_authoritative_blocks_training(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-quality-authority",
            "ts": 8001,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "sample_type": "clean_pos",
            "sample_weight": 1.0,
            "quality_pass": True,
            "blur_score": 0.01,
            "roi_completeness": 0.2,
            "occlusion_score": 0.8,
            "train": True,
        },
    )
    assert rec.status_code == 200
    body = rec.json()
    assert body["trained"] is False
    assert body["train_limited"] is True
    assert body["train_reason"] == "quality_gate_failed"


def test_learning_record_train_reason_budget_limited(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", "1")
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    payload = {
        "url": "u-train-reason",
        "label": "pos",
        "ratio": 0.8,
        "exposure": 0.7,
        "breast_exposed": 0.8,
        "skin_ratio": 0.5,
        "confidence": 0.9,
        "roi_w": 120,
        "roi_h": 80,
        "sample_type": "clean_pos",
        "sample_weight": 1.0,
        "quality_pass": True,
        "blur_score": 0.9,
        "roi_completeness": 0.9,
        "occlusion_score": 0.1,
        "train": True,
    }

    first = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 8101}
    )
    second = client.post(
        "/learning/record", headers=headers, json={**payload, "ts": 8102}
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["train_reason"] in ("trained", "negative_ratio_low")
    assert first.json()["governor_reason"] in ("allowed", "negative_ratio_low")
    assert second.json()["train_reason"] == "budget_limited"
    assert second.json()["governor_reason"] == "budget_limited"

    monkeypatch.delenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", raising=False)


def test_learning_record_governor_blocks_when_drift_degraded(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", "0.8")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", "1")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    bad_confirm = {
        "url": "u-gov-drift",
        "label": "neg",
        "ratio": 0.2,
        "exposure": 0.1,
        "breast_exposed": 0.1,
        "skin_ratio": 0.1,
        "confidence": 0.7,
        "roi_w": 90,
        "roi_h": 70,
        "source": "confirm",
        "confirm_is_accurate": False,
        "predicted_like": True,
        "predicted_like_base": False,
        "feedback_hint": "override",
        "train": False,
    }
    assert (
        client.post(
            "/learning/record", headers=headers, json={**bad_confirm, "ts": 8110}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/record", headers=headers, json={**bad_confirm, "ts": 8111}
        ).status_code
        == 200
    )

    status = client.get("/learning/status", headers=headers).json()
    assert status["drift"]["degraded"] is True

    train_try = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-gov-train-after-degrade",
            "ts": 8112,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "sample_type": "clean_pos",
            "sample_weight": 1.0,
            "quality_pass": True,
            "blur_score": 0.9,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "train": True,
        },
    )
    assert train_try.status_code == 200
    body = train_try.json()
    assert body["trained"] is False
    assert body["train_limited"] is True
    assert body["train_reason"] == "drift_degraded"
    assert body["governor_reason"] == "drift_degraded"

    audit = client.get("/learning/audit", headers=headers)
    assert audit.status_code == 200
    recent = audit.json().get("recent", [])
    train_decisions = [
        r for r in recent if str(r.get("action", "")) == "learning_train_decision"
    ]
    assert len(train_decisions) >= 1
    assert (
        train_decisions[-1].get("detail", {}).get("governor_reason") == "drift_degraded"
    )

    monkeypatch.delenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", raising=False)


def test_learning_record_governor_allows_when_gates_pass(tmp_path: Path):
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    seed_neg = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-gov-allow-neg",
            "ts": 8120,
            "label": "neg",
            "ratio": 0.1,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.4,
            "roi_w": 100,
            "roi_h": 70,
            "sample_type": "hard_neg",
            "sample_weight": 1.2,
            "quality_pass": True,
            "blur_score": 0.9,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "train": False,
        },
    )
    assert seed_neg.status_code == 200

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-gov-allow-pos",
            "ts": 8121,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "quality_pass": True,
            "blur_score": 0.9,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "train": True,
        },
    )
    assert rec.status_code == 200
    body = rec.json()
    assert body["trained"] is True
    assert body["governor_reason"] == "allowed"


def test_drift_and_edge_unready_combined_blocking(tmp_path: Path, monkeypatch):
    """测试 drift 和 edge_unready 同时触发时的训练治理行为"""
    monkeypatch.setenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", "2")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", "0.8")
    monkeypatch.setenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", "1")
    monkeypatch.setenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", "2")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    # 启用学习模式
    mode = client.post(
        "/learning/mode",
        headers=headers,
        json={"enabled": True, "shadow_only": False},
    )
    assert mode.status_code == 200

    # 触发 drift 降级
    bad_confirm = {
        "url": "u-drift-edge-combined",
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
            "/learning/record", headers=headers, json={**bad_confirm, "ts": 9200}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/learning/record", headers=headers, json={**bad_confirm, "ts": 9201}
        ).status_code
        == 200
    )

    # 验证 drift 已降级
    status = client.get("/learning/status", headers=headers).json()
    assert status["drift"]["degraded"] is True

    # 尝试训练，应该被 drift 阻止
    train_try = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-drift-edge-train",
            "ts": 9202,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "sample_type": "edge_pos",
            "sample_weight": 0.5,
            "quality_pass": True,
            "blur_score": 0.9,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "edge_tags": ["blur"],
            "train": True,
        },
    )
    assert train_try.status_code == 200
    body = train_try.json()
    assert body["trained"] is False
    assert body["train_limited"] is True
    # drift 优先级高于 edge_unready
    assert body["train_reason"] == "drift_degraded"
    assert body["governor_reason"] == "drift_degraded"

    monkeypatch.delenv("BIGO_LEARN_DRIFT_MIN_CONFIRMS", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN", raising=False)
    monkeypatch.delenv("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS", raising=False)
    monkeypatch.delenv("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE", raising=False)


def test_learning_curriculum_promotes_and_adjusts_edge_weight(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_EDGE_PROMOTION_MIN_SAMPLES", "2")
    monkeypatch.setenv("BIGO_LEARN_EDGE_PROMOTION_MIN_PRECISION", "0.6")
    monkeypatch.setenv("BIGO_LEARN_EDGE_PROMOTION_COOLDOWN_SECONDS", "1")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    confirm_payload = {
        "url": "u-curriculum-confirm",
        "label": "pos",
        "ratio": 0.7,
        "exposure": 0.3,
        "breast_exposed": 0.3,
        "skin_ratio": 0.2,
        "confidence": 0.8,
        "roi_w": 100,
        "roi_h": 70,
        "source": "confirm",
        "confirm_is_accurate": True,
        "sample_type": "edge_pos",
        "sample_weight": 0.3,
        "edge_tags": ["blur"],
        "quality_pass": False,
        "train": False,
    }

    r1 = client.post(
        "/learning/record", headers=headers, json={**confirm_payload, "ts": 8201}
    )
    r2 = client.post(
        "/learning/record", headers=headers, json={**confirm_payload, "ts": 8202}
    )
    assert r1.status_code == 200
    assert r2.status_code == 200

    status = client.get("/learning/status", headers=headers)
    assert status.status_code == 200
    body = status.json()
    assert "curriculum" in body
    assert body["curriculum"]["blur"]["level"] >= 1

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-curriculum-weight",
            "ts": 8203,
            "label": "pos",
            "ratio": 0.7,
            "exposure": 0.3,
            "breast_exposed": 0.3,
            "skin_ratio": 0.2,
            "confidence": 0.8,
            "roi_w": 100,
            "roi_h": 70,
            "sample_type": "edge_pos",
            "sample_weight": 0.3,
            "edge_tags": ["blur"],
            "quality_pass": False,
            "train": False,
        },
    )
    assert rec.status_code == 200

    rows = _read_learning_samples_from_export(client, headers)
    saved = rows[-1]
    assert saved["sample_type"] == "edge_pos"
    assert isinstance(saved["sample_weight"], (int, float))
    assert saved["sample_weight"] > 0.3

    monkeypatch.delenv("BIGO_LEARN_EDGE_PROMOTION_MIN_SAMPLES", raising=False)
    monkeypatch.delenv("BIGO_LEARN_EDGE_PROMOTION_MIN_PRECISION", raising=False)
    monkeypatch.delenv("BIGO_LEARN_EDGE_PROMOTION_COOLDOWN_SECONDS", raising=False)


def test_learning_hard_neg_mining_promotes_neg_aux_when_policy_matches(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("BIGO_LEARN_HARD_NEG_MINING_ENABLED", "1")
    monkeypatch.setenv("BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR", "2")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-hard-neg-promote",
            "ts": 8301,
            "label": "weak_neg",
            "ratio": 0.4,
            "exposure": 0.5,
            "breast_exposed": 0.4,
            "skin_ratio": 0.3,
            "confidence": 0.92,
            "roi_w": 100,
            "roi_h": 70,
            "sample_type": "neg_aux",
            "sample_weight": 0.4,
            "quality_pass": True,
            "blur_score": 0.9,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
            "source": "confirm",
            "predicted_like": True,
            "train": False,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["hard_neg_mined"] is True

    rows = _read_learning_samples_from_export(client, headers)
    saved = rows[-1]
    assert saved["sample_type"] == "hard_neg"
    assert saved["sample_weight"] == 1.2

    monkeypatch.delenv("BIGO_LEARN_HARD_NEG_MINING_ENABLED", raising=False)
    monkeypatch.delenv("BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR", raising=False)


def test_learning_hard_neg_mining_skips_low_quality_frames(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BIGO_LEARN_HARD_NEG_MINING_ENABLED", "1")
    monkeypatch.setenv("BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR", "2")

    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-hard-neg-low-quality",
            "ts": 8302,
            "label": "weak_neg",
            "ratio": 0.4,
            "exposure": 0.5,
            "breast_exposed": 0.4,
            "skin_ratio": 0.3,
            "confidence": 0.92,
            "roi_w": 100,
            "roi_h": 70,
            "sample_type": "neg_aux",
            "sample_weight": 0.4,
            "quality_pass": True,
            "blur_score": 0.01,
            "roi_completeness": 0.2,
            "occlusion_score": 0.8,
            "source": "confirm",
            "predicted_like": True,
            "train": False,
        },
    )
    assert rec.status_code == 200
    assert rec.json()["hard_neg_mined"] is False

    rows = _read_learning_samples_from_export(client, headers)
    saved = rows[-1]
    assert saved["sample_type"] == "neg_aux"
    assert saved["sample_weight"] == 0.4

    monkeypatch.delenv("BIGO_LEARN_HARD_NEG_MINING_ENABLED", raising=False)
    monkeypatch.delenv("BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR", raising=False)


def test_feedback_priority_handles_edge_cases(tmp_path: Path):
    """测试 _feedback_priority 对边界条件的处理"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    # 测试 uncertain 场景
    rec1 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-priority-uncertain",
            "ts": 9001,
            "label": "pos",
            "ratio": 0.5,
            "exposure": 0.4,
            "breast_exposed": 0.4,
            "skin_ratio": 0.3,
            "confidence": 0.5,
            "roi_w": 100,
            "roi_h": 70,
            "source": "infer",
            "predicted_like": False,
            "train": False,
        },
    )
    assert rec1.status_code == 200

    # 测试 override 场景
    rec2 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-priority-override",
            "ts": 9002,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "source": "confirm",
            "confirm_is_accurate": True,
            "predicted_like": True,
            "predicted_like_base": False,
            "feedback_hint": "override",
            "train": False,
        },
    )
    assert rec2.status_code == 200

    # 测试 quality_low 场景
    rec3 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-priority-quality-low",
            "ts": 9003,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "source": "confirm",
            "feedback_hint": "quality_low",
            "train": False,
        },
    )
    assert rec3.status_code == 200

    # 测试 edge_unready 场景
    rec4 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-priority-edge-unready",
            "ts": 9004,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "source": "confirm",
            "feedback_hint": "edge_unready",
            "train": False,
        },
    )
    assert rec4.status_code == 200

    # 测试 drift_degraded 场景
    rec5 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-priority-drift-degraded",
            "ts": 9005,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "source": "confirm",
            "feedback_hint": "drift_degraded",
            "train": False,
        },
    )
    assert rec5.status_code == 200
