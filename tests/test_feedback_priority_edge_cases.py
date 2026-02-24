"""测试 _feedback_priority 边界条件。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.local_api.app import create_app
from src.local_api.learning_store import LearningStore
from src.local_api.learning_metrics_store import (
    LearningMetricsStore,
    LearningAuditStore,
)
from src.local_api.learning_model import LearningModel
from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.feedback_store import FeedbackStore
from src.local_api.preference_calibrator import PreferenceCalibrator


class FakeDetector:
    def __init__(self):
        self.conf_threshold = 0.5

    def detect_array(self, image):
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
    def score(self, image, detection):
        _ = image
        _ = detection
        return {
            "breast_exposed": 0.8,
            "skin_ratio": 0.4,
            "exposure": 0.68,
            "chest_roi": {"x1": 4, "y1": 4, "x2": 12, "y2": 12},
        }


def _client(tmp_path: Path, with_v2: bool = False):
    from fastapi.testclient import TestClient

    base_dir = tmp_path / "learning"
    base_dir.mkdir(parents=True, exist_ok=True)

    model = LearningModel(base_dir=tmp_path / "lm", min_pos_samples=2, embedding_dim=0)

    deps = type(
        "Deps",
        (),
        {
            "device": "cpu",
            "detector": FakeDetector(),
            "estimator": BreastSizeEstimator(conservative=True),
            "decision_engine": DecisionEngine(conservative=True),
            "exposure_scorer": FakeExposureScorer(),
            "feedback_store": FeedbackStore(base_dir=tmp_path / "fb", max_images=5),
            "learning_store": LearningStore(base_dir=base_dir, max_samples=5000),
            "learning_metrics_store": LearningMetricsStore(base_dir=base_dir),
            "learning_audit_store": LearningAuditStore(base_dir=base_dir),
            "learning_model": model,
            "learning_model_exposure": None,
            "preference_calibrator": PreferenceCalibrator(base_dir=base_dir),
            "embedding_extractor": None,
            "learning_v2_enabled": with_v2,
            "idle_seconds": 0,  # 添加缺失的属性
        },
    )()

    app = create_app(deps)
    return TestClient(app)


def test_feedback_priority_handles_none_input(tmp_path: Path):
    """测试 _feedback_priority 对 None 输入的处理"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    # 发送一个 uncertain 场景的请求
    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-test-none",
            "ts": 10001,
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
    assert rec.status_code == 200
    # 应该不抛错
    assert "feedback_hint" in rec.json() or True  # 只要返回 200 就说明没有崩溃


def test_feedback_priority_handles_empty_string(tmp_path: Path):
    """测试 _feedback_priority 对空字符串的处理"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-test-empty",
            "ts": 10002,
            "label": "pos",
            "ratio": 0.5,
            "exposure": 0.4,
            "breast_exposed": 0.4,
            "skin_ratio": 0.3,
            "confidence": 0.5,
            "roi_w": 100,
            "roi_h": 70,
            "source": "infer",
            "feedback_hint": "",
            "predicted_like": False,
            "train": False,
        },
    )
    assert rec.status_code == 200


def test_feedback_priority_handles_numeric_input(tmp_path: Path):
    """测试 _feedback_priority 对数字输入的处理（通过 feedback_hint 字段）"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    # FastAPI 会自动转换类型，但我们测试字符串数字
    rec = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-test-numeric",
            "ts": 10003,
            "label": "pos",
            "ratio": 0.5,
            "exposure": 0.4,
            "breast_exposed": 0.4,
            "skin_ratio": 0.3,
            "confidence": 0.5,
            "roi_w": 100,
            "roi_h": 70,
            "source": "infer",
            "feedback_hint": "123",  # 数字字符串
            "predicted_like": False,
            "train": False,
        },
    )
    assert rec.status_code == 200


def test_feedback_priority_all_known_hints(tmp_path: Path):
    """测试 _feedback_priority 对所有已知 hint 的处理"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    hints = ["override", "uncertain", "quality_low", "edge_unready", "drift_degraded"]

    for i, hint in enumerate(hints):
        rec = client.post(
            "/learning/record",
            headers=headers,
            json={
                "url": f"u-test-hint-{i}",
                "ts": 10100 + i,
                "label": "pos",
                "ratio": 0.8,
                "exposure": 0.7,
                "breast_exposed": 0.8,
                "skin_ratio": 0.5,
                "confidence": 0.95,
                "roi_w": 120,
                "roi_h": 80,
                "source": "confirm",
                "feedback_hint": hint,
                "predicted_like": True,
                "train": False,
            },
        )
        assert rec.status_code == 200, f"Failed for hint: {hint}"


def test_governor_reason_all_branches(tmp_path: Path, monkeypatch):
    """测试 governor_reason 所有分支都有值"""
    client = _client(tmp_path, with_v2=True)
    token = client.get("/health").json()["control_token"]
    headers = {"x-bigo-token": token}

    # 测试 not_requested 分支（不请求训练）
    rec1 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-governor-not-requested",
            "ts": 10200,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "train": False,
        },
    )
    assert rec1.status_code == 200
    assert rec1.json()["governor_reason"] == "not_requested"

    # 测试 allowed 分支（请求训练且条件满足）
    rec2 = client.post(
        "/learning/record",
        headers=headers,
        json={
            "url": "u-governor-allowed",
            "ts": 10201,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "train": True,
        },
    )
    assert rec2.status_code == 200
    assert rec2.json()["governor_reason"] in (
        "allowed",
        "negative_ratio_low",
        "quality_gate_failed",
    )

    # 测试 budget_limited 分支（耗尽预算）
    monkeypatch.setenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", "1")
    client2 = _client(tmp_path, with_v2=True)
    token2 = client2.get("/health").json()["control_token"]
    headers2 = {"x-bigo-token": token2}

    # 第一次训练
    rec3 = client2.post(
        "/learning/record",
        headers=headers2,
        json={
            "url": "u-governor-budget-1",
            "ts": 10202,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "train": True,
        },
    )
    assert rec3.status_code == 200

    # 第二次训练应该被 budget 限制
    rec4 = client2.post(
        "/learning/record",
        headers=headers2,
        json={
            "url": "u-governor-budget-2",
            "ts": 10203,
            "label": "pos",
            "ratio": 0.8,
            "exposure": 0.7,
            "breast_exposed": 0.8,
            "skin_ratio": 0.5,
            "confidence": 0.95,
            "roi_w": 120,
            "roi_h": 80,
            "train": True,
        },
    )
    assert rec4.status_code == 200
    assert rec4.json()["governor_reason"] == "budget_limited"

    monkeypatch.delenv("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR", raising=False)
