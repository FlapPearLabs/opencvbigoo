from __future__ import annotations

import argparse
import base64
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
import numpy as np

from src.decision.engine import DecisionEngine
from src.detection.yolov8_pose_detector import BreastSizeEstimator
from src.local_api.app import InferenceDeps, create_app
from src.local_api.feedback_store import FeedbackStore
from src.local_api.learning_metrics_store import (
    LearningAuditStore,
    LearningMetricsStore,
)
from src.local_api.learning_model import LearningModel
from src.local_api.learning_store import LearningStore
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


def _image_b64() -> str:
    rng = np.random.default_rng(42)
    img = rng.integers(0, 256, size=(32, 32, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    if not ok:
        raise RuntimeError("failed to encode image")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _edge_score(metrics: dict) -> float:
    edge_mastery = metrics.get("edge_mastery", {}) if isinstance(metrics, dict) else {}
    if not isinstance(edge_mastery, dict):
        return 0.0
    vals = []
    for edge in ("blur", "occlusion", "partial", "low_exposure"):
        row = edge_mastery.get(edge, {})
        if not isinstance(row, dict):
            continue
        precision = float(row.get("precision", 0.0))
        confidence = float(row.get("confidence", 0.0))
        vals.append(max(0.0, min(1.0, precision * confidence)))
    if not vals:
        return 0.0
    return float(sum(vals) / len(vals))


def run_harness(sessions: int) -> dict:
    TestClient = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient
    with tempfile.TemporaryDirectory(prefix="bigo-harness-") as td:
        base = Path(td)
        deps = InferenceDeps(
            device="cpu",
            detector=FakeDetector(),
            estimator=BreastSizeEstimator(conservative=True),
            decision_engine=DecisionEngine(conservative=True),
            exposure_scorer=FakeExposureScorer(),
            feedback_store=FeedbackStore(base_dir=base / "feedback", max_images=5),
            learning_store=LearningStore(base_dir=base / "learning", max_samples=5000),
            learning_metrics_store=LearningMetricsStore(base_dir=base / "learning"),
            learning_audit_store=LearningAuditStore(base_dir=base / "learning"),
            learning_model=LearningModel(
                base_dir=base / "learning_model",
                min_pos_samples=2,
                embedding_dim=0,
            ),
            learning_model_exposure=LearningModel(
                base_dir=base / "learning_model_exposure",
                min_pos_samples=2,
                embedding_dim=0,
            ),
            preference_calibrator=PreferenceCalibrator(base_dir=base / "learning"),
            embedding_extractor=None,
            learning_v2_enabled=False,
        )
        client = TestClient(create_app(deps))
        token = client.get("/health").json()["control_token"]
        headers = {"x-bigo-token": token}

        checkpoints = []
        img = _image_b64()
        for i in range(max(1, sessions)):
            infer = client.post(
                "/infer",
                json={
                    "image_base64": img,
                    "conf_threshold": 0.5,
                    "near_large_threshold": 0.55,
                    "exposure_threshold": 0.35,
                    "ab_key": f"sess-{i}",
                },
            )
            if infer.status_code != 200:
                raise RuntimeError(f"infer failed: {infer.status_code}")

            tag = ("blur", "occlusion", "partial", "low_exposure")[i % 4]
            rec = client.post(
                "/learning/record",
                headers=headers,
                json={
                    "url": f"u-h-{i}",
                    "ts": 1000 + i,
                    "label": "pos",
                    "ratio": 0.7,
                    "exposure": 0.3,
                    "breast_exposed": 0.3,
                    "skin_ratio": 0.2,
                    "confidence": 0.9,
                    "roi_w": 120,
                    "roi_h": 80,
                    "source": "confirm",
                    "confirm_is_accurate": True,
                    "predicted_like": True,
                    "predicted_like_base": False,
                    "feedback_hint": "override",
                    "sample_type": "edge_pos",
                    "sample_weight": 0.3,
                    "edge_tags": [tag],
                    "quality_pass": True,
                    "blur_score": 0.9,
                    "roi_completeness": 0.9,
                    "occlusion_score": 0.1,
                    "train": True,
                },
            )
            if rec.status_code != 200:
                raise RuntimeError(f"learning record failed: {rec.status_code}")

            if (i + 1) % max(1, sessions // 6) == 0:
                m = client.get("/learning/metrics", headers=headers).json()
                score = _edge_score(m.get("stats", {}))
                checkpoints.append({"step": i + 1, "edge_score": score})

        scores = [float(x["edge_score"]) for x in checkpoints]
        trend_non_decreasing = all(
            scores[idx] <= scores[idx + 1] + 1e-9 for idx in range(len(scores) - 1)
        )
        final_metrics = client.get("/learning/metrics", headers=headers).json()

        return {
            "sessions": sessions,
            "checkpoints": checkpoints,
            "trend_non_decreasing": trend_non_decreasing,
            "final_metrics": final_metrics.get("stats", {}),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="BigO long-run E2E harness")
    parser.add_argument("--sessions", type=int, default=48)
    parser.add_argument("--output", type=str, required=True)
    args = parser.parse_args()

    try:
        result = run_harness(max(1, int(args.sessions)))
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "output": str(out),
                    "trend": result["trend_non_decreasing"],
                }
            )
        )
        return 0 if bool(result.get("trend_non_decreasing")) else 1

    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
