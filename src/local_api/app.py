"""本地推理HTTP服务（供浏览器插件/脚本调用）。"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import logging
import os
import secrets
import time
import threading
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol, TypeVar, cast

import cv2
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field

from src.decision.engine import Decision, DecisionEngine
from src.detection.breast_yolo_detector import BreastYOLODetector
from src.detection.yolov8_pose_detector import BreastSizeEstimator, YOLOv8PoseDetector
from src.local_api.exposure_score import ExposureScorer, build_chest_roi
from src.local_api.feedback_store import FeedbackStore
from src.local_api.embedding import ROIEmbeddingExtractor
from src.local_api.config import (
    load_learning_runtime_config,
    load_model_bootstrap_config,
)
from src.local_api import learning_metrics_store as learning_metrics_store_module
from src.local_api.learning_metrics_store import (
    LearningMetricsStore,
)
from src.local_api.learning_model import LearningModel
from src.local_api.preference_calibrator import PreferenceCalibrator
from src.local_api.learning_store import LearningStore
from src.utils.device import get_best_torch_device


JSONDict = dict[str, object]
JSONRows = list[JSONDict]
ImageArray = NDArray[np.uint8]
RouteHandler = TypeVar("RouteHandler", bound=Callable[..., object])
REFERENCE_RATIO: float = 0.75  # approximate upper-bound of chest_to_body_ratio
logger = logging.getLogger(__name__)


class FastAPIRouterLike(Protocol):
    lifespan_context: object


class FastAPIAppLike(Protocol):
    router: FastAPIRouterLike

    def add_middleware(self, middleware_class: object, **kwargs: object) -> None: ...

    def get(
        self, path: str, **kwargs: object
    ) -> Callable[[RouteHandler], RouteHandler]: ...

    def post(
        self, path: str, **kwargs: object
    ) -> Callable[[RouteHandler], RouteHandler]: ...


class HTTPExceptionFactory(Protocol):
    def __call__(self, *, status_code: int, detail: object) -> Exception: ...


class ResponseFactory(Protocol):
    def __call__(
        self,
        content: object,
        *,
        media_type: str,
        headers: dict[str, str] | None = None,
    ) -> object: ...


class HeaderFactory(Protocol):
    def __call__(self, *, default: str = "") -> str: ...


class InferRequest(BaseModel):
    image_base64: str = Field(
        ..., description="Base64编码的PNG/JPG图像数据（不含data:前缀）"
    )
    conf_threshold: float = Field(0.6, ge=0.0, le=1.0)
    near_large_threshold: float = Field(0.60, ge=0.0, le=1.0)
    exposure_threshold: float = Field(0.0, ge=0.0, le=1.0)
    ab_key: str = ""


class InferResponse(BaseModel):
    device: str
    decision: str | None
    should_like: bool
    confidence: float
    is_large: bool
    ratio: float
    exposure: float
    breast_exposed: float
    breast_covered: float = 0.0
    skin_ratio: float
    chest_roi: dict[str, int]
    blur_score: float
    roi_completeness: float
    occlusion_score: float
    learning_prob: float
    learning_prob_big: float
    learning_prob_exposure: float
    learning_prob_big_calibrated: float
    learning_prob_exposure_calibrated: float
    learning_active: bool
    learning_active_exposure: bool
    needs_user_feedback: bool
    feedback_hint: str
    learning_v2_enabled: bool
    learning_v2_mode: str
    learning_ab_enabled: bool
    learning_ab_bucket: str
    learning_ab_override_rate: float
    base_should_like: bool
    shadow_should_like_v2: bool
    learning_override_applied: bool
    size_score: float
    total_score: float
    breast_detected: bool = False
    embedding: list[float]


class FeedbackRequest(BaseModel):
    url: str
    label: str
    ratio: float = Field(..., ge=0.0, le=1.0)
    exposure: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    save_roi: bool = False
    image_base64: str | None = None
    chest_roi: dict[str, int] | None = None


class LearningEnableRequest(BaseModel):
    enabled: bool


class LearningModeRequest(BaseModel):
    enabled: bool
    shadow_only: bool = False


class LearningThresholdsRequest(BaseModel):
    big_override_prob: float | None = Field(default=None, ge=0.5, le=0.99)
    exposure_override_prob: float | None = Field(default=None, ge=0.5, le=0.99)
    uncertain_low: float | None = Field(default=None, ge=0.0, le=1.0)
    uncertain_high: float | None = Field(default=None, ge=0.0, le=1.0)


class LearningABRequest(BaseModel):
    enabled: bool | None = None
    override_rate: float | None = Field(default=None, ge=0.0, le=1.0)


class LearningRecordRequest(BaseModel):
    url: str
    ts: int = Field(..., ge=0)
    label: str
    ratio: float = Field(..., ge=0.0, le=1.0)
    exposure: float = Field(..., ge=0.0, le=1.0)
    breast_exposed: float = Field(..., ge=0.0, le=1.0)
    skin_ratio: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    roi_w: int = Field(0, ge=0)
    roi_h: int = Field(0, ge=0)
    blur_score: float = Field(0.0, ge=0.0, le=1.0)
    roi_completeness: float = Field(0.0, ge=0.0, le=1.0)
    occlusion_score: float = Field(0.0, ge=0.0, le=1.0)
    big_level: int = Field(-1, ge=-1, le=4)
    exposure_level: int = Field(-1, ge=-1, le=4)
    exposure_label: str = ""
    embedding: list[float] = Field(default_factory=list, max_length=128)
    source: str = ""
    confirm_is_accurate: bool | None = None
    predicted_like: bool | None = None
    predicted_like_base: bool | None = None
    predicted_exposure_like: bool | None = None
    predicted_exposure_like_base: bool | None = None
    learning_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    learning_prob_exposure: float | None = Field(default=None, ge=0.0, le=1.0)
    learning_v2_mode: str = ""
    feedback_hint: str = ""
    train: bool = True
    # Phase A 新增字段：事件中心采样支持
    event_id: str = ""
    frame_ts: int = Field(default=0, ge=0)
    sample_type: str = ""  # clean_pos, edge_pos, hard_neg, unknown, neg_aux
    sample_weight: float = Field(default=1.0, ge=0.0, le=2.0)
    edge_tags: list[str] = Field(default_factory=list)
    quality_pass: bool = True
    event_score: float = Field(default=0.0, ge=0.0, le=1.0)


def _decode_image(image_base64: str) -> ImageArray:
    try:
        raw = base64.b64decode(image_base64, validate=True)
    except Exception as e:
        raise ValueError(f"invalid base64: {e}")

    data: NDArray[np.uint8] = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("invalid image")
    return cast(ImageArray, img)


def _num(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def _int(value: object, default: int = 0) -> int:
    return int(value) if isinstance(value, (int, float)) else default


def _clamp01(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


def _as_json_dict(value: object) -> JSONDict | None:
    if not isinstance(value, dict):
        return None
    out: JSONDict = {}
    raw_dict = cast(dict[object, object], value)
    for k, v in raw_dict.items():
        if isinstance(k, str):
            out[k] = v
    return out


def _stable_ratio(text: str) -> float:
    if not text:
        return 0.0
    h = 2166136261
    for ch in text:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return float((h % 10000) / 10000.0)


def _label_to_target(label: str) -> float:
    if label == "pos":
        return 1.0
    if label == "neg":
        return 0.0
    return 0.5


def _level_to_target(level: int) -> float:
    lv = min(4, max(0, int(level)))
    return float(lv) / 4.0


def _level_to_label(level: int) -> str:
    lv = min(4, max(0, int(level)))
    if lv >= 3:
        return "pos"
    if lv <= 1:
        return "neg"
    return "weak_neg"


def _target_to_level(target: float) -> int:
    return min(4, max(0, int(round(_clamp01(target) * 4.0))))


# ============================================================================
# Phase A: 事件中心采样 - 质量闸门与样本分类
# ============================================================================

# 质量闸门默认阈值
QUALITY_BLUR_MIN: float = 0.15
QUALITY_COMPLETENESS_MIN: float = 0.45
QUALITY_OCCLUSION_MAX: float = 0.55

# 打分函数权重
SCORE_WEIGHT_P_BIG: float = 0.30
SCORE_WEIGHT_RATIO: float = 0.30
SCORE_WEIGHT_COMPLETENESS: float = 0.20
SCORE_WEIGHT_NOT_OCCLUDED: float = 0.20

# 样本类型默认值
DEFAULT_SAMPLE_WEIGHT: dict[str, float] = {
    "clean_pos": 1.0,
    "edge_pos": 0.3,
    "hard_neg": 1.2,
    "neg_aux": 0.4,
    "unknown": 0.0,
}

# Burst 节流参数
BURST_COOLDOWN_SEC: int = 3
BURST_MAX_PER_VIDEO: int = 2
BURST_MAX_FRAMES: int = 12

# 负样本保底比例
NEG_SAMPLE_MIN_RATIO: float = 0.20

# Top-K 参数
TOP_K_FRAMES: int = 3
TOP_K_MIN_INTERVAL_MS: int = 300
EDGE_TYPES: tuple[str, ...] = ("blur", "occlusion", "partial", "low_exposure")


def _check_quality_gate(
    blur_score: float,
    roi_completeness: float,
    occlusion_score: float,
) -> bool:
    """质量闸门检查：是否符合高质量正样本标准"""
    return (
        blur_score >= QUALITY_BLUR_MIN
        and roi_completeness >= QUALITY_COMPLETENESS_MIN
        and occlusion_score <= QUALITY_OCCLUSION_MAX
    )


def _detect_edge_tags(
    blur_score: float,
    roi_completeness: float,
    occlusion_score: float,
    exposure: float,
) -> list[str]:
    """检测边缘标签：返回该帧所属的边缘类型列表"""
    tags: list[str] = []
    if blur_score < QUALITY_BLUR_MIN:
        tags.append("blur")
    if occlusion_score > QUALITY_OCCLUSION_MAX:
        tags.append("occlusion")
    if roi_completeness < QUALITY_COMPLETENESS_MIN:
        tags.append("partial")
    # 侧面检测需要额外特征，暂时简化
    if exposure < 0.15:
        tags.append("low_exposure")
    return tags


def _compute_frame_score(
    p_big: float,
    ratio: float,
    roi_completeness: float,
    occlusion_score: float,
) -> float:
    """计算帧综合得分：用于 Top-K 排序"""
    base_score = (
        SCORE_WEIGHT_P_BIG * p_big
        + SCORE_WEIGHT_RATIO * ratio
        + SCORE_WEIGHT_COMPLETENESS * roi_completeness
        + SCORE_WEIGHT_NOT_OCCLUDED * (1.0 - occlusion_score)
    )
    return _clamp01(base_score)


def _classify_sample_type(
    label: str,
    quality_pass: bool,
    edge_tags: list[str],
) -> tuple[str, float]:
    """分类样本类型并返回默认权重

    Returns:
        (sample_type, sample_weight)
    """
    # 负样本统一处理
    if label in ("neg", "weak_neg"):
        if label == "neg":
            return ("hard_neg", DEFAULT_SAMPLE_WEIGHT["hard_neg"])
        else:
            return ("neg_aux", DEFAULT_SAMPLE_WEIGHT["neg_aux"])

    # 正样本分类
    if label == "pos":
        if quality_pass and not edge_tags:
            return ("clean_pos", DEFAULT_SAMPLE_WEIGHT["clean_pos"])
        else:
            return ("edge_pos", DEFAULT_SAMPLE_WEIGHT["edge_pos"])

    # 默认未知
    return ("unknown", DEFAULT_SAMPLE_WEIGHT["unknown"])


def _infer_sample_type_from_legacy(
    label: str,
    quality_pass: bool,
) -> tuple[str, float]:
    """旧客户端兼容：根据 label 和 quality_pass 推断 sample_type

    这是 /learning/record 扩展字段缺失时的默认映射逻辑
    """
    if label == "pos":
        if quality_pass:
            return ("clean_pos", DEFAULT_SAMPLE_WEIGHT["clean_pos"])
        else:
            return ("edge_pos", DEFAULT_SAMPLE_WEIGHT["edge_pos"])
    elif label == "neg":
        return ("hard_neg", DEFAULT_SAMPLE_WEIGHT["hard_neg"])
    elif label == "weak_neg":
        return ("neg_aux", DEFAULT_SAMPLE_WEIGHT["neg_aux"])
    else:
        return ("unknown", DEFAULT_SAMPLE_WEIGHT["unknown"])


def _is_valid_sample_type(sample_type: str) -> bool:
    return sample_type in ("clean_pos", "edge_pos", "hard_neg", "neg_aux", "unknown")


def _validate_negative_sample_ratio(
    sample_types: list[str],
) -> bool:
    """验证负样本保底比例

    训练批次中 hard_neg + neg_aux 必须 >= 20%
    """
    if not sample_types:
        return False
    neg_count = sum(1 for t in sample_types if t in ("hard_neg", "neg_aux"))
    return (neg_count / len(sample_types)) >= NEG_SAMPLE_MIN_RATIO


def _take_spread(items: JSONRows, take: int) -> JSONRows:
    if take <= 0 or not items:
        return []
    n = len(items)
    if take >= n:
        return list(items)
    if take == 1:
        return [items[n // 2]]

    idxs: list[int] = []
    for i in range(take):
        idx = int(round(i * (n - 1) / (take - 1)))
        idxs.append(idx)

    used: set[int] = set()
    out: JSONRows = []
    for idx in idxs:
        j = idx
        while j in used and j < n - 1:
            j += 1
        while j in used and j > 0:
            j -= 1
        used.add(j)
        out.append(items[j])
    return out


def _empty_curriculum_state() -> JSONDict:
    out: JSONDict = {}
    for edge in EDGE_TYPES:
        out[edge] = {
            "level": 0,
            "last_change_ts": 0,
            "promotions": 0,
            "demotions": 0,
            "last_reason": "",
            "ready": False,
        }
    return out


def _normalize_curriculum_state(raw: object) -> JSONDict:
    base = _empty_curriculum_state()
    raw_dict = _as_json_dict(raw)
    if raw_dict is None:
        return base
    for edge in EDGE_TYPES:
        row = _as_json_dict(raw_dict.get(edge))
        if row is None:
            continue
        base[edge] = {
            "level": max(0, min(4, _int(row.get("level"), 0))),
            "last_change_ts": _int(row.get("last_change_ts"), 0),
            "promotions": max(0, _int(row.get("promotions"), 0)),
            "demotions": max(0, _int(row.get("demotions"), 0)),
            "last_reason": str(row.get("last_reason", "")),
            "ready": bool(row.get("ready", False)),
        }
    return base


def _curriculum_level_for_tags(curriculum: JSONDict, tags: list[str]) -> int:
    if not tags:
        return 0
    max_level = 0
    for tag in tags:
        if tag not in EDGE_TYPES:
            continue
        item = _as_json_dict(curriculum.get(tag))
        level = _int(item.get("level"), 0) if item is not None else 0
        max_level = max(max_level, level)
    return max_level


def _apply_curriculum_weight(
    sample_type: str,
    sample_weight: float,
    edge_tags: list[str],
    curriculum: JSONDict,
    step: float,
    max_weight: float,
) -> float:
    if sample_type != "edge_pos":
        return sample_weight
    level = _curriculum_level_for_tags(curriculum, edge_tags)
    if level <= 0:
        return sample_weight
    boosted = float(sample_weight) + float(step) * float(level)
    boosted = min(float(max_weight), max(0.0, boosted))
    return round(boosted, 4)


# ============================================================================)


def _roi_quality_features(
    image: ImageArray,
    chest_roi: dict[str, int],
    detection: dict[str, object],
) -> tuple[float, float, float]:
    h = int(image.shape[0]) if len(image.shape) > 0 else 0
    w = int(image.shape[1]) if len(image.shape) > 1 else 0
    x1 = max(0, min(_int(chest_roi.get("x1", 0), 0), w))
    y1 = max(0, min(_int(chest_roi.get("y1", 0), 0), h))
    x2 = max(0, min(_int(chest_roi.get("x2", 0), 0), w))
    y2 = max(0, min(_int(chest_roi.get("y2", 0), 0), h))

    if x2 <= x1 or y2 <= y1:
        return (0.0, 0.0, 1.0)

    roi = image[y1:y2, x1:x2]
    if roi.size <= 0:
        return (0.0, 0.0, 1.0)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur_raw = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    blur_score = _clamp01(blur_raw / 300.0)

    roi_area = float(max(1, (x2 - x1) * (y2 - y1)))
    chest_w = _num(detection.get("chest_width"), 0.0)
    chest_h = _num(detection.get("chest_height"), 0.0)
    expected_area = chest_w * chest_h
    if expected_area <= 0:
        roi_completeness = 1.0
    else:
        roi_completeness = _clamp01(roi_area / float(max(1e-6, expected_area)))

    occlusion_score = _clamp01(1.0 - roi_completeness)
    return (blur_score, roi_completeness, occlusion_score)


def _extract_roi_jpeg(
    image: ImageArray, chest_roi: dict[str, int] | None
) -> bytes | None:
    if chest_roi is None:
        return None

    x1 = int(chest_roi.get("x1", 0))
    y1 = int(chest_roi.get("y1", 0))
    x2 = int(chest_roi.get("x2", 0))
    y2 = int(chest_roi.get("y2", 0))

    h, w = image.shape[:2]
    x1 = max(0, min(x1, w))
    x2 = max(0, min(x2, w))
    y1 = max(0, min(y1, h))
    y2 = max(0, min(y2, h))
    if x2 <= x1 or y2 <= y1:
        return None

    roi = image[y1:y2, x1:x2]
    if roi.size == 0:
        return None

    ok, buf = cv2.imencode(".jpg", roi, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    if not ok:
        return None
    return bytes(buf.tobytes())


class DetectorLike(Protocol):
    conf_threshold: float

    def detect_array(self, image: ImageArray) -> list[dict[str, object]]: ...


class YOLOv8PoseDetectorAdapter:
    def __init__(self, detector: YOLOv8PoseDetector):
        self._detector = detector
        self.conf_threshold = float(getattr(detector, "conf_threshold", 0.5))

    def detect_array(self, image: ImageArray) -> list[dict[str, object]]:
        self._detector.conf_threshold = float(self.conf_threshold)
        results = self._detector.model(image, conf=self.conf_threshold, verbose=False)

        detections: list[dict[str, object]] = []
        for result in results:
            keypoints_obj = getattr(result, "keypoints", None)
            if keypoints_obj is None:
                continue

            keypoints = keypoints_obj.xy.cpu().numpy()
            scores = keypoints_obj.conf.cpu().numpy()
            boxes = result.boxes.xyxy.cpu().numpy()
            for i, (kpts, box) in enumerate(zip(keypoints, boxes)):
                detection = self._detector._analyze_pose(kpts, scores[i], box)
                if isinstance(detection, dict):
                    detections.append(cast(dict[str, object], detection))

        return detections


class ExposureLike(Protocol):
    def score(
        self,
        image: ImageArray,
        detection: dict[str, object],
    ) -> dict[str, object]: ...


class LearningStoreLike(Protocol):
    def add_sample(self, sample: JSONDict) -> JSONDict: ...

    def read_samples(self) -> JSONRows: ...

    def stats(self) -> JSONDict: ...

    def reset(self) -> None: ...

    def export_zip_bytes(self) -> bytes: ...


class LearningModelLike(Protocol):
    def train_incremental(self, samples: JSONRows) -> JSONDict: ...

    def predict_proba(self, features: JSONDict) -> float: ...

    def status(self) -> JSONDict: ...

    def rollback(self) -> bool: ...

    def reset(self) -> None: ...


class LearningMetricsStoreLike(Protocol):
    def add_event(self, event: JSONDict) -> JSONDict: ...

    def read_events(self) -> JSONRows: ...

    def stats(self) -> JSONDict: ...

    def reset(self) -> None: ...

    def export_zip_bytes(self) -> bytes: ...


class LearningAuditStoreLike(Protocol):
    def add_event(self, event: JSONDict) -> JSONDict: ...

    def read_events(self) -> JSONRows: ...

    def stats(self) -> JSONDict: ...

    def reset(self) -> None: ...

    def export_zip_bytes(self) -> bytes: ...


class PreferenceCalibratorLike(Protocol):
    def add_feedback(self, task: str, prob: float, level: int, ts: int) -> None: ...

    def calibrate(self, task: str, raw_prob: float) -> float: ...

    def stats(self) -> JSONDict: ...

    def suggest_thresholds(self) -> JSONDict: ...

    def reset(self) -> None: ...


class EmbeddingExtractorLike(Protocol):
    def extract(
        self,
        image: ImageArray,
        chest_roi: dict[str, int] | None,
    ) -> list[float]: ...

    def info(self) -> JSONDict: ...


@dataclass(frozen=True)
class InferenceDeps:
    device: str
    detector: DetectorLike
    estimator: BreastSizeEstimator
    decision_engine: DecisionEngine
    exposure_scorer: ExposureLike
    feedback_store: FeedbackStore
    learning_store: LearningStoreLike | None = None
    learning_model: LearningModelLike | None = None
    learning_model_exposure: LearningModelLike | None = None
    learning_metrics_store: LearningMetricsStoreLike | None = None
    learning_audit_store: LearningAuditStoreLike | None = None
    preference_calibrator: PreferenceCalibratorLike | None = None
    embedding_extractor: EmbeddingExtractorLike | None = None
    learning_v2_enabled: bool = False
    shutdown_handler: Callable[[], None] | None = None
    breast_detector: BreastYOLODetector | None = None
    idle_seconds: int = 600


def _default_feedback_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "BigO" / "feedback"
    return Path.home() / ".bigo" / "feedback"


def _default_learning_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "BigO" / "learning"
    return Path.home() / ".bigo" / "learning"


def _match_chest(people, regions, threshold, auto_threshold=0.85, threshold_ratio=0.60):
    """优先选择达到自动置信度的最大比例，同一人物只采用最可信的框。"""
    candidates = {}
    for region in sorted(regions, key=lambda r: r["confidence"], reverse=True):
        if region["confidence"] < threshold:
            break
        roi = region["chest_roi"]
        w, h = roi["x2"] - roi["x1"], roi["y2"] - roi["y1"]
        if w <= 0 or h <= 0:
            continue
        cx, cy = roi["x1"] + w / 2, roi["y1"] + h / 2
        matches = []
        for idx, person in enumerate(people):
            left, top, right, bottom = person["box"]
            if (left <= cx <= right and top < cy < top + (bottom - top) * 0.7
                    and min(right, roi["x2"]) - max(left, roi["x1"]) >= 0.85 * w
                    and min(bottom, roi["y2"]) - max(top, roi["y1"]) >= 0.85 * h):
                matches.append(idx)
        if len(matches) != 1 or matches[0] in candidates:
            continue
        person = people[matches[0]]
        width = person["box"][2] - person["box"][0]
        candidates[matches[0]] = {
            **person, "confidence": region["confidence"], "chest_to_body_ratio": _clamp01(w / width),
            "chest_roi": roi, "chest_center": [cx, cy], "chest_width": w, "chest_height": h,
        }
    return max(candidates.values(), default=None,
               key=lambda c: (c["chest_to_body_ratio"] >= threshold_ratio and c["confidence"] >= auto_threshold,
                              c["chest_to_body_ratio"], c["confidence"]))


def build_default_deps(
    shutdown_handler: Callable[[], None] | None = None,
) -> InferenceDeps:
    model_cfg = load_model_bootstrap_config()
    device = get_best_torch_device()
    learning_v2_enabled = model_cfg.learning_v2_enabled
    embedding_dim = model_cfg.embedding_dim
    root = Path(__file__).resolve().parents[2]
    pose_path = root / "yolov8n-pose.pt"
    if not pose_path.is_file():
        raise FileNotFoundError(pose_path)
    detector = YOLOv8PoseDetectorAdapter(YOLOv8PoseDetector(str(pose_path), conf_threshold=0.5))
    estimator = BreastSizeEstimator(conservative=True)
    decision_engine = DecisionEngine(conservative=True)
    exposure_scorer = ExposureScorer(breast_weight=0.7)
    feedback_store = FeedbackStore(base_dir=_default_feedback_dir(), max_images=200)
    learning_store = LearningStore(base_dir=_default_learning_dir(), max_samples=5000)
    learning_metrics_store = LearningMetricsStore(
        base_dir=_default_learning_dir(),
        max_events=10000,
    )
    learning_audit_store = learning_metrics_store_module.LearningAuditStore(
        base_dir=_default_learning_dir(),
        max_events=5000,
    )
    preference_calibrator = PreferenceCalibrator(
        base_dir=_default_learning_dir(),
        max_points_per_task=5000,
    )
    learning_model = LearningModel(
        base_dir=_default_learning_dir() / "model",
        min_pos_samples=model_cfg.min_pos_samples,
        override_prob=model_cfg.override_prob,
        weak_neg_weight=model_cfg.weak_neg_weight,
        embedding_dim=embedding_dim if learning_v2_enabled else 0,
    )
    learning_model_exposure = LearningModel(
        base_dir=_default_learning_dir() / "model_exposure",
        min_pos_samples=model_cfg.exposure_min_pos_samples,
        override_prob=model_cfg.exposure_override_prob,
        weak_neg_weight=model_cfg.exposure_weak_neg_weight,
        embedding_dim=embedding_dim if learning_v2_enabled else 0,
    )
    embedding_extractor = (
        ROIEmbeddingExtractor(device=device, embedding_dim=embedding_dim)
        if learning_v2_enabled
        else None
    )
    breast_model_path = os.environ.get("BIGO_BREAST_MODEL") or (
        root / "data/models/breast_detector/weights/best.pt"
    )
    breast_detector = BreastYOLODetector(str(breast_model_path), conf_threshold=0.05)

    idle_seconds = model_cfg.idle_seconds

    return InferenceDeps(
        device=device,
        detector=detector,
        estimator=estimator,
        decision_engine=decision_engine,
        exposure_scorer=exposure_scorer,
        feedback_store=feedback_store,
        learning_store=learning_store,
        learning_model=learning_model,
        learning_model_exposure=learning_model_exposure,
        learning_metrics_store=learning_metrics_store,
        learning_audit_store=learning_audit_store,
        preference_calibrator=preference_calibrator,
        embedding_extractor=embedding_extractor,
        learning_v2_enabled=learning_v2_enabled,
        shutdown_handler=shutdown_handler,
        breast_detector=breast_detector,
        idle_seconds=idle_seconds,
    )


def create_app(deps: InferenceDeps | None = None) -> FastAPIAppLike:
    import importlib

    fastapi = importlib.import_module("fastapi")
    middleware_cors = importlib.import_module("fastapi.middleware.cors")

    FastAPI = cast(Callable[..., FastAPIAppLike], getattr(fastapi, "FastAPI"))
    HTTPException = cast(HTTPExceptionFactory, getattr(fastapi, "HTTPException"))
    Response = cast(ResponseFactory, getattr(fastapi, "Response"))
    Header = cast(HeaderFactory, getattr(fastapi, "Header"))
    CORSMiddleware = cast(object, getattr(middleware_cors, "CORSMiddleware"))

    app: FastAPIAppLike = FastAPI(title="BigO Local Inference", version="0.4.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],  # 扩展由后台请求，网页无需读取控制令牌。
        allow_origin_regex=r"chrome-extension://.*",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if deps is None:
        deps = build_default_deps()
    breast_detector = getattr(deps, "breast_detector", None)

    runtime_cfg = load_learning_runtime_config()

    last_heartbeat = {"ts": time.time()}
    learning_enabled = {"value": False}
    uncertain_low_default = runtime_cfg.uncertain_low_default
    uncertain_high_default = runtime_cfg.uncertain_high_default
    prompt_budget_per_hour = runtime_cfg.prompt_budget_per_hour
    prompt_cooldown_seconds = runtime_cfg.prompt_cooldown_seconds
    train_budget_per_hour = runtime_cfg.train_budget_per_hour
    replay_enabled = runtime_cfg.replay_enabled
    replay_batch_size = runtime_cfg.replay_batch_size
    replay_min_total_samples = runtime_cfg.replay_min_total_samples
    drift_min_confirms = runtime_cfg.drift_min_confirms
    drift_override_precision_min = runtime_cfg.drift_override_precision_min
    drift_shadow_win_rate_min = runtime_cfg.drift_shadow_win_rate_min
    drift_cooldown_seconds = runtime_cfg.drift_cooldown_seconds
    recovery_min_confirms = runtime_cfg.recovery_min_confirms
    recovery_override_precision_min = runtime_cfg.recovery_override_precision_min
    recovery_shadow_win_rate_min = runtime_cfg.recovery_shadow_win_rate_min
    recovery_cooldown_seconds = runtime_cfg.recovery_cooldown_seconds
    ab_enabled_default = runtime_cfg.ab_enabled_default
    ab_override_rate_default = _clamp01(runtime_cfg.ab_override_rate_default)
    strategy_snapshot_limit = runtime_cfg.strategy_snapshot_limit
    edge_promotion_min_samples = runtime_cfg.edge_promotion_min_samples
    edge_promotion_min_precision = runtime_cfg.edge_promotion_min_precision
    edge_promotion_cooldown_seconds = runtime_cfg.edge_promotion_cooldown_seconds
    edge_demotion_precision_min = runtime_cfg.edge_demotion_precision_min
    edge_demotion_cooldown_seconds = runtime_cfg.edge_demotion_cooldown_seconds
    edge_required_level_for_override = runtime_cfg.edge_required_level_for_override
    edge_weight_promotion_step = runtime_cfg.edge_weight_promotion_step
    edge_weight_max = runtime_cfg.edge_weight_max
    hard_neg_mining_enabled = runtime_cfg.hard_neg_mining_enabled
    hard_neg_mining_max_per_hour = runtime_cfg.hard_neg_mining_max_per_hour

    learning_v2_state = {
        "enabled": bool(
            deps.learning_v2_enabled and deps.embedding_extractor is not None
        ),
        "shadow_only": False,
    }
    threshold_overrides: dict[str, float | None] = {
        "big_override_prob": None,
        "exposure_override_prob": None,
        "uncertain_low": uncertain_low_default,
        "uncertain_high": uncertain_high_default,
    }
    drift_state: JSONDict = {
        "degraded": False,
        "reason": "",
        "last_trigger_ts": 0,
        "trigger_count": 0,
        "last_recover_ts": 0,
        "recover_count": 0,
    }
    ab_state: JSONDict = {
        "enabled": ab_enabled_default,
        "override_rate": ab_override_rate_default,
    }
    strategy_snapshots: JSONRows = []
    edge_curriculum_state: JSONDict = _empty_curriculum_state()

    runtime_state_dir: Path | None = None
    if deps.learning_store is not None:
        base_dir_obj = getattr(deps.learning_store, "base_dir", None)
        if isinstance(base_dir_obj, Path):
            runtime_state_dir = base_dir_obj
    if runtime_state_dir is None:
        runtime_state_dir = _default_learning_dir()
    runtime_state_dir.mkdir(parents=True, exist_ok=True)
    runtime_state_file = runtime_state_dir / "runtime_state.json"

    prompt_events: list[float] = []
    train_events: list[float] = []
    hard_neg_mining_events: list[float] = []
    last_prompt_ts = {"ts": 0.0}
    control_token = os.environ.get("BIGO_CONTROL_TOKEN", "") or secrets.token_urlsafe(
        24
    )

    def _require_token(token: str):
        if token != control_token:
            raise HTTPException(status_code=401, detail="invalid control token")

    def _prune_hourly(events: list[float]) -> None:
        cutoff = time.time() - 3600.0
        events[:] = [x for x in events if x >= cutoff]

    def _feedback_priority(hint: str) -> int:
        # 边界条件：确保 hint 是字符串
        if not isinstance(hint, str):
            hint = str(hint) if hint is not None else ""
        if hint in ("drift_degraded", "edge_unready", "override"):
            return 3
        if hint in ("quality_low",):
            return 2
        if hint in ("uncertain",):
            return 1
        return 0

    def _allow_feedback_prompt(hint: str = "") -> bool:
        _prune_hourly(prompt_events)
        now_ts = time.time()
        budget = max(1, int(prompt_budget_per_hour))
        used = len(prompt_events)
        # 预算紧张时优先保留高信息提示，抑制低价值重复 uncertain
        near_full = budget > 1 and used >= (budget - 1)
        if near_full and _feedback_priority(hint) <= 1:
            return False
        if len(prompt_events) >= prompt_budget_per_hour:
            return False
        if now_ts - float(last_prompt_ts["ts"]) < float(prompt_cooldown_seconds):
            return False
        prompt_events.append(now_ts)
        last_prompt_ts["ts"] = now_ts
        return True

    def _allow_training_now() -> bool:
        _prune_hourly(train_events)
        if len(train_events) >= train_budget_per_hour:
            return False
        train_events.append(time.time())
        return True

    def _allow_hard_neg_mining_now() -> bool:
        _prune_hourly(hard_neg_mining_events)
        if not hard_neg_mining_enabled or hard_neg_mining_max_per_hour <= 0:
            return False
        if len(hard_neg_mining_events) >= hard_neg_mining_max_per_hour:
            return False
        hard_neg_mining_events.append(time.time())
        return True

    def _learning_v2_mode() -> str:
        if not bool(learning_v2_state["enabled"]):
            return "off"
        return "shadow" if bool(learning_v2_state["shadow_only"]) else "active"

    def _current_uncertain_bounds() -> tuple[float, float]:
        low = _clamp01(
            _num(threshold_overrides.get("uncertain_low"), uncertain_low_default)
        )
        high = _clamp01(
            _num(threshold_overrides.get("uncertain_high"), uncertain_high_default)
        )
        if low > high:
            low, high = high, low
        threshold_overrides["uncertain_low"] = low
        threshold_overrides["uncertain_high"] = high
        return (low, high)

    def _effective_override_prob(task: str, model_override_prob: object) -> float:
        override_from_model = max(0.5, min(0.99, _num(model_override_prob, 0.9)))
        if task == "big":
            v = threshold_overrides.get("big_override_prob")
        elif task == "exposure":
            v = threshold_overrides.get("exposure_override_prob")
        else:
            v = None
        if isinstance(v, (int, float)):
            return max(0.5, min(0.99, float(v)))
        return override_from_model

    def _model_versions() -> tuple[str, str]:
        big_ver = ""
        exp_ver = ""
        if deps.learning_model is not None:
            big_ver = str(deps.learning_model.status().get("model_version", ""))
        if deps.learning_model_exposure is not None:
            exp_ver = str(
                deps.learning_model_exposure.status().get("model_version", "")
            )
        return (big_ver, exp_ver)

    def _ab_status() -> JSONDict:
        return {
            "enabled": bool(ab_state.get("enabled", False)),
            "override_rate": _clamp01(_num(ab_state.get("override_rate"), 0.0)),
        }

    def _ab_bucket(ab_key: str) -> tuple[str, bool]:
        enabled = bool(ab_state.get("enabled", False))
        rate = _clamp01(_num(ab_state.get("override_rate"), 0.0))
        if not enabled:
            return ("all", True)

        key = str(ab_key or "")
        if not key:
            key = str(int(time.time() * 1000))
        bucket = "treatment" if _stable_ratio(key) < rate else "control"
        return (bucket, bucket == "treatment")

    def _serialize_runtime_state() -> JSONDict:
        return {
            "learning_enabled": bool(learning_enabled.get("value", False)),
            "learning_v2_state": {
                "enabled": bool(learning_v2_state.get("enabled", False)),
                "shadow_only": bool(learning_v2_state.get("shadow_only", False)),
            },
            "threshold_overrides": {
                "big_override_prob": threshold_overrides.get("big_override_prob"),
                "exposure_override_prob": threshold_overrides.get(
                    "exposure_override_prob"
                ),
                "uncertain_low": threshold_overrides.get("uncertain_low"),
                "uncertain_high": threshold_overrides.get("uncertain_high"),
            },
            "drift_state": {
                "degraded": bool(drift_state.get("degraded", False)),
                "reason": str(drift_state.get("reason", "")),
                "last_trigger_ts": _int(drift_state.get("last_trigger_ts", 0), 0),
                "trigger_count": _int(drift_state.get("trigger_count", 0), 0),
                "last_recover_ts": _int(drift_state.get("last_recover_ts", 0), 0),
                "recover_count": _int(drift_state.get("recover_count", 0), 0),
            },
            "ab_state": _ab_status(),
            "edge_curriculum_state": edge_curriculum_state,
            "strategy_snapshots": strategy_snapshots,
            "saved_at": int(time.time() * 1000),
        }

    def _save_runtime_state() -> None:
        with contextlib.suppress(Exception):
            _ = runtime_state_file.write_text(
                json.dumps(_serialize_runtime_state(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _load_runtime_state() -> None:
        if not runtime_state_file.exists():
            return
        with contextlib.suppress(Exception):
            raw_text = runtime_state_file.read_text(encoding="utf-8")
            raw_obj = cast(object, json.loads(raw_text))
            raw = _as_json_dict(raw_obj)
            if raw is None:
                return

            learning_enabled["value"] = bool(raw.get("learning_enabled", False))

            v2 = _as_json_dict(raw.get("learning_v2_state"))
            if v2 is not None:
                enabled = bool(v2.get("enabled", False))
                if deps.embedding_extractor is None:
                    enabled = False
                learning_v2_state["enabled"] = enabled
                learning_v2_state["shadow_only"] = bool(v2.get("shadow_only", False))
                if not enabled:
                    learning_v2_state["shadow_only"] = False

            t = _as_json_dict(raw.get("threshold_overrides"))
            if t is not None:
                v = t.get("big_override_prob")
                threshold_overrides["big_override_prob"] = (
                    max(0.5, min(0.99, float(v)))
                    if isinstance(v, (int, float))
                    else None
                )
                v = t.get("exposure_override_prob")
                threshold_overrides["exposure_override_prob"] = (
                    max(0.5, min(0.99, float(v)))
                    if isinstance(v, (int, float))
                    else None
                )
                threshold_overrides["uncertain_low"] = _clamp01(
                    _num(t.get("uncertain_low"), uncertain_low_default)
                )
                threshold_overrides["uncertain_high"] = _clamp01(
                    _num(t.get("uncertain_high"), uncertain_high_default)
                )

            d = _as_json_dict(raw.get("drift_state"))
            if d is not None:
                drift_state["degraded"] = bool(d.get("degraded", False))
                drift_state["reason"] = str(d.get("reason", ""))
                drift_state["last_trigger_ts"] = _int(d.get("last_trigger_ts", 0), 0)
                drift_state["trigger_count"] = _int(d.get("trigger_count", 0), 0)
                drift_state["last_recover_ts"] = _int(d.get("last_recover_ts", 0), 0)
                drift_state["recover_count"] = _int(d.get("recover_count", 0), 0)

            ab_raw = _as_json_dict(raw.get("ab_state"))
            if ab_raw is not None:
                ab_state["enabled"] = bool(ab_raw.get("enabled", False))
                ab_state["override_rate"] = _clamp01(
                    _num(ab_raw.get("override_rate"), ab_override_rate_default)
                )

            edge_curriculum_state.clear()
            edge_curriculum_state.update(
                _normalize_curriculum_state(raw.get("edge_curriculum_state"))
            )

            snaps_obj = raw.get("strategy_snapshots")
            if isinstance(snaps_obj, list):
                parsed: JSONRows = []
                for item in cast(list[object], snaps_obj):
                    item_dict = _as_json_dict(item)
                    if item_dict is not None:
                        parsed.append(item_dict)
                strategy_snapshots[:] = parsed[-strategy_snapshot_limit:]

            _current_uncertain_bounds()
            if bool(drift_state.get("degraded", False)) and bool(
                learning_v2_state.get("enabled", False)
            ):
                learning_v2_state["shadow_only"] = True

    def _push_strategy_snapshot(reason: str) -> None:
        big_ver, exp_ver = _model_versions()
        snapshot: JSONDict = {
            "ts": int(time.time() * 1000),
            "reason": str(reason),
            "model_big_version": big_ver,
            "model_exposure_version": exp_ver,
            "learning_v2_state": {
                "enabled": bool(learning_v2_state.get("enabled", False)),
                "shadow_only": bool(learning_v2_state.get("shadow_only", False)),
            },
            "threshold_overrides": {
                "big_override_prob": threshold_overrides.get("big_override_prob"),
                "exposure_override_prob": threshold_overrides.get(
                    "exposure_override_prob"
                ),
                "uncertain_low": threshold_overrides.get("uncertain_low"),
                "uncertain_high": threshold_overrides.get("uncertain_high"),
            },
            "ab_state": _ab_status(),
        }

        if strategy_snapshots:
            prev = strategy_snapshots[-1]
            if (
                str(prev.get("model_big_version", ""))
                == str(snapshot.get("model_big_version", ""))
                and str(prev.get("model_exposure_version", ""))
                == str(snapshot.get("model_exposure_version", ""))
                and prev.get("learning_v2_state") == snapshot.get("learning_v2_state")
                and prev.get("threshold_overrides")
                == snapshot.get("threshold_overrides")
                and prev.get("ab_state") == snapshot.get("ab_state")
            ):
                return

        strategy_snapshots.append(snapshot)
        if len(strategy_snapshots) > strategy_snapshot_limit:
            strategy_snapshots[:] = strategy_snapshots[-strategy_snapshot_limit:]
        _save_runtime_state()

    def _restore_strategy_from_snapshot(snapshot: JSONDict) -> bool:
        v2 = _as_json_dict(snapshot.get("learning_v2_state"))
        if v2 is not None:
            enabled = bool(v2.get("enabled", False))
            if deps.embedding_extractor is None:
                enabled = False
            learning_v2_state["enabled"] = enabled
            learning_v2_state["shadow_only"] = bool(v2.get("shadow_only", False))
            if not enabled:
                learning_v2_state["shadow_only"] = False

        t = _as_json_dict(snapshot.get("threshold_overrides"))
        if t is not None:
            v = t.get("big_override_prob")
            threshold_overrides["big_override_prob"] = (
                max(0.5, min(0.99, float(v))) if isinstance(v, (int, float)) else None
            )
            v = t.get("exposure_override_prob")
            threshold_overrides["exposure_override_prob"] = (
                max(0.5, min(0.99, float(v))) if isinstance(v, (int, float)) else None
            )
            threshold_overrides["uncertain_low"] = _clamp01(
                _num(t.get("uncertain_low"), uncertain_low_default)
            )
            threshold_overrides["uncertain_high"] = _clamp01(
                _num(t.get("uncertain_high"), uncertain_high_default)
            )

        ab_raw = _as_json_dict(snapshot.get("ab_state"))
        if ab_raw is not None:
            ab_state["enabled"] = bool(ab_raw.get("enabled", False))
            ab_state["override_rate"] = _clamp01(
                _num(ab_raw.get("override_rate"), ab_override_rate_default)
            )

        if bool(drift_state.get("degraded", False)) and bool(
            learning_v2_state.get("enabled", False)
        ):
            learning_v2_state["shadow_only"] = True

        _current_uncertain_bounds()
        _save_runtime_state()
        return True

    def _restore_snapshot_for_versions(big_ver: str, exp_ver: str) -> bool:
        for snapshot in reversed(strategy_snapshots):
            snap_big = str(snapshot.get("model_big_version", ""))
            snap_exp = str(snapshot.get("model_exposure_version", ""))
            if big_ver and snap_big != big_ver:
                continue
            if exp_ver and snap_exp != exp_ver:
                continue
            return _restore_strategy_from_snapshot(snapshot)
        return False

    def _clear_drift_state() -> None:
        drift_state["degraded"] = False
        drift_state["reason"] = ""
        _save_runtime_state()

    def _degrade_learning(reason: str) -> None:
        drift_state["degraded"] = True
        drift_state["reason"] = reason
        drift_state["last_trigger_ts"] = int(time.time() * 1000)
        drift_state["trigger_count"] = _int(drift_state.get("trigger_count", 0), 0) + 1
        if bool(learning_v2_state["enabled"]):
            learning_v2_state["shadow_only"] = True
        _save_runtime_state()

    def _recover_learning() -> None:
        drift_state["degraded"] = False
        drift_state["reason"] = ""
        drift_state["last_recover_ts"] = int(time.time() * 1000)
        drift_state["recover_count"] = _int(drift_state.get("recover_count", 0), 0) + 1
        if bool(learning_v2_state["enabled"]):
            learning_v2_state["shadow_only"] = False
        _save_runtime_state()

    def _maybe_auto_degrade_from_metrics() -> bool:
        if deps.learning_metrics_store is None:
            return False

        now_ms = int(time.time() * 1000)
        last_trigger_ts = _int(drift_state.get("last_trigger_ts", 0), 0)
        if now_ms - last_trigger_ts < drift_cooldown_seconds * 1000:
            return False

        stats = deps.learning_metrics_store.stats()
        confirm_events = _int(stats.get("confirm_events"), 0)
        if confirm_events < drift_min_confirms:
            return False

        override_precision = _num(stats.get("override_precision"), 1.0)
        if override_precision < drift_override_precision_min:
            _degrade_learning("override_precision_low")
            _audit(
                "learning_auto_degrade",
                {
                    "reason": "override_precision_low",
                    "override_precision": override_precision,
                },
            )
            return True

        if bool(learning_v2_state["enabled"]):
            shadow_diff_confirms = _int(stats.get("shadow_diff_confirms"), 0)
            if shadow_diff_confirms >= drift_min_confirms:
                shadow_win_rate = _num(stats.get("shadow_v2_win_rate"), 1.0)
                if shadow_win_rate < drift_shadow_win_rate_min:
                    _degrade_learning("shadow_win_rate_low")
                    _audit(
                        "learning_auto_degrade",
                        {
                            "reason": "shadow_win_rate_low",
                            "shadow_win_rate": shadow_win_rate,
                        },
                    )
                    return True
        return False

    def _maybe_auto_recover_from_metrics() -> bool:
        if deps.learning_metrics_store is None:
            return False
        if not bool(drift_state.get("degraded", False)):
            return False

        now_ms = int(time.time() * 1000)
        last_recover_ts = _int(drift_state.get("last_recover_ts", 0), 0)
        if now_ms - last_recover_ts < recovery_cooldown_seconds * 1000:
            return False

        stats = deps.learning_metrics_store.stats()
        confirm_events = _int(stats.get("confirm_events"), 0)
        if confirm_events < recovery_min_confirms:
            return False

        override_precision = _num(stats.get("override_precision"), 0.0)
        if override_precision < recovery_override_precision_min:
            return False

        if bool(learning_v2_state.get("enabled", False)):
            shadow_diff_confirms = _int(stats.get("shadow_diff_confirms"), 0)
            if shadow_diff_confirms < drift_min_confirms:
                return False
            shadow_win_rate = _num(stats.get("shadow_v2_win_rate"), 0.0)
            if shadow_win_rate < recovery_shadow_win_rate_min:
                return False

        _recover_learning()
        _audit(
            "learning_auto_recover",
            {
                "reason": "metrics_recovered",
                "override_precision": override_precision,
            },
        )
        return True

    def _edge_override_ready(edge_tags: list[str]) -> bool:
        if not edge_tags:
            return True
        required = max(0, min(4, int(edge_required_level_for_override)))
        if required <= 0:
            return True
        for tag in edge_tags:
            if tag not in EDGE_TYPES:
                continue
            row = _as_json_dict(edge_curriculum_state.get(tag))
            if row is None:
                return False
            if _int(row.get("level"), 0) < required:
                return False
        return True

    def _update_edge_curriculum_from_metrics() -> bool:
        if deps.learning_metrics_store is None:
            return False

        stats = deps.learning_metrics_store.stats()
        mastery = _as_json_dict(stats.get("edge_mastery"))
        if mastery is None:
            return False

        now_ms = int(time.time() * 1000)
        changed = False

        for edge in EDGE_TYPES:
            m = _as_json_dict(mastery.get(edge))
            if m is None:
                continue
            count = _int(m.get("count"), 0)
            precision = _num(m.get("precision"), 0.0)

            cur = _as_json_dict(edge_curriculum_state.get(edge))
            level = _int(cur.get("level"), 0) if cur is not None else 0
            level = max(0, min(4, level))
            last_change_ts = _int(cur.get("last_change_ts"), 0) if cur else 0
            promotions = _int(cur.get("promotions"), 0) if cur else 0
            demotions = _int(cur.get("demotions"), 0) if cur else 0
            last_reason = str(cur.get("last_reason", "")) if cur else ""

            next_level = level
            next_reason = last_reason
            can_promote = (
                now_ms - last_change_ts >= edge_promotion_cooldown_seconds * 1000
            )
            can_demote = (
                now_ms - last_change_ts >= edge_demotion_cooldown_seconds * 1000
            )

            if (
                count >= edge_promotion_min_samples
                and precision >= edge_promotion_min_precision
                and level < 4
                and can_promote
            ):
                next_level = level + 1
                promotions += 1
                next_reason = "promote_precision"
            elif (
                count >= edge_promotion_min_samples
                and precision < edge_demotion_precision_min
                and level > 0
                and can_demote
            ):
                next_level = level - 1
                demotions += 1
                next_reason = "demote_precision"

            ready = next_level >= max(0, min(4, int(edge_required_level_for_override)))

            next_row: JSONDict = {
                "level": next_level,
                "last_change_ts": now_ms if next_level != level else last_change_ts,
                "promotions": promotions,
                "demotions": demotions,
                "last_reason": next_reason,
                "ready": ready,
            }

            if cur != next_row:
                edge_curriculum_state[edge] = next_row
                changed = True

        if changed:
            _audit(
                "edge_curriculum_update",
                {
                    "required_level": edge_required_level_for_override,
                    "state": edge_curriculum_state,
                },
            )
            _save_runtime_state()
        return changed

    def _thresholds_status() -> JSONDict:
        uncertain_low_now, uncertain_high_now = _current_uncertain_bounds()
        return {
            "big_override_prob": threshold_overrides.get("big_override_prob"),
            "exposure_override_prob": threshold_overrides.get("exposure_override_prob"),
            "uncertain_low": uncertain_low_now,
            "uncertain_high": uncertain_high_now,
            "defaults": {
                "uncertain_low": uncertain_low_default,
                "uncertain_high": uncertain_high_default,
            },
        }

    def _audit(action: str, detail: JSONDict | None = None) -> None:
        if deps.learning_audit_store is None:
            return
        deps.learning_audit_store.add_event(
            {
                "ts": int(time.time() * 1000),
                "action": str(action),
                "source": "api",
                "detail": detail or {},
            }
        )

    _load_runtime_state()

    def _build_replay_batch(
        current: JSONDict,
        history: JSONRows,
    ) -> JSONRows:
        if not replay_enabled or replay_batch_size <= 0:
            return [current]
        if len(history) < replay_min_total_samples:
            return [current]

        # Phase B: 分层回放采样 - 根据 sample_type 分层抽样
        current_sample_type = str(current.get("sample_type", ""))

        # 如果历史数据有 sample_type 字段，使用分层采样
        has_sample_types = any(str(h.get("sample_type", "")) for h in history)

        if has_sample_types and current_sample_type:
            return _build_stratified_replay_batch(current, history, replay_batch_size)

        # 降级到原来的均匀采样
        take = min(replay_batch_size, len(history))
        if take <= 0:
            return [current]

        stride = max(1, len(history) // take)
        replay = [history[i] for i in range(0, len(history), stride)][:take]
        return [current, *replay]

    def _build_stratified_replay_batch(
        current: JSONDict,
        history: JSONRows,
        batch_size: int,
    ) -> JSONRows:
        """分层回放采样：按 sample_type 分层抽样，确保类别平衡"""
        # 按 sample_type 分组
        groups: dict[str, list[JSONDict]] = {
            "clean_pos": [],
            "edge_pos": [],
            "hard_neg": [],
            "neg_aux": [],
            "unknown": [],
            "other": [],  # 旧数据没有 sample_type
        }

        for h in history:
            st = str(h.get("sample_type", "other"))
            if st not in groups:
                st = "other"
            groups[st].append(h)

        current_sample_type = str(current.get("sample_type", ""))

        # 目标：确保负样本比例 >= 20%
        # 计算当前批次已有的负样本
        current_is_neg = current_sample_type in ("hard_neg", "neg_aux")

        # 计算需要从每层取多少
        # 策略：优先保证 clean_pos，然后保证负样本比例
        result = [current]
        remaining_slots = batch_size - 1

        # 目标负样本数
        target_neg_ratio = 0.20
        target_neg_count = max(1, int(batch_size * target_neg_ratio))
        current_neg_count = 1 if current_is_neg else 0
        need_neg = max(0, target_neg_count - current_neg_count)

        # 优先取 clean_pos（高质量正样本）
        clean_pos_available = groups["clean_pos"]
        clean_pos_take = min(len(clean_pos_available), remaining_slots // 2)
        if clean_pos_take > 0:
            selected = _take_spread(clean_pos_available, clean_pos_take)
            result.extend(selected)
            remaining_slots -= clean_pos_take

        # 确保负样本比例
        if need_neg > 0 and remaining_slots > 0:
            neg_available = groups["hard_neg"] + groups["neg_aux"]
            neg_take = min(len(neg_available), need_neg)
            if neg_take > 0:
                selected = _take_spread(neg_available, neg_take)
                result.extend(selected)
                remaining_slots -= neg_take

        # 填充边缘正样本
        if remaining_slots > 0:
            edge_available = groups["edge_pos"]
            edge_take = min(len(edge_available), remaining_slots)
            if edge_take > 0:
                selected = _take_spread(edge_available, edge_take)
                result.extend(selected)
                remaining_slots -= edge_take

        # 仍有多余位置则均匀采样
        if remaining_slots > 0:
            all_remaining = []
            for g in groups.values():
                all_remaining.extend(g)
            # 排除已选的
            result_ids = set(id(r) for r in result)
            remaining = [r for r in all_remaining if id(r) not in result_ids]
            extra_take = min(len(remaining), remaining_slots)
            if extra_take > 0:
                selected = _take_spread(remaining, extra_take)
                result.extend(selected)

        return result

    def _norm_label(value: object) -> str:
        v = str(value)
        if v in ("pos", "neg", "weak_neg"):
            return v
        return ""

    def _feedback_to_dual_labels(label: str) -> tuple[str, str]:
        if label == "both":
            return ("pos", "pos")
        if label == "chest_big":
            return ("pos", "weak_neg")
        if label == "exposed":
            return ("weak_neg", "pos")
        if label == "neither":
            return ("neg", "neg")
        return ("weak_neg", "weak_neg")

    def _feedback_to_dual_levels(label: str) -> tuple[int, int]:
        if label == "both":
            return (4, 4)
        if label == "chest_big":
            return (4, 1)
        if label == "exposed":
            return (1, 4)
        if label == "neither":
            return (0, 0)
        return (2, 2)

    async def _watchdog_loop() -> None:
        while True:
            await asyncio.sleep(5)
            if time.time() - last_heartbeat["ts"] < deps.idle_seconds:
                continue

            deps.feedback_store.cleanup_runtime()
            if deps.shutdown_handler:
                deps.shutdown_handler()
            break

    @asynccontextmanager
    async def _lifespan(_app: object):
        task = asyncio.create_task(_watchdog_loop())
        try:
            yield
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app.router.lifespan_context = _lifespan

    @app.get("/health")
    def health():
        embedding_info: JSONDict = {}
        if deps.embedding_extractor is not None:
            embedding_info = deps.embedding_extractor.info()
        calibration = (
            deps.preference_calibrator.stats()
            if deps.preference_calibrator is not None
            else {
                "big": {"count": 0, "avg_level": 0.0},
                "exposure": {"count": 0, "avg_level": 0.0},
            }
        )
        return {
            "ok": True,
            "device": deps.device,
            "breast_model_loaded": breast_detector is not None,
            "api_version": "0.4.0",
            "auxiliary": getattr(deps.exposure_scorer, "mode", "unknown"),
            "exposure_max": getattr(deps.exposure_scorer, "maximum", 1.0),
            "auto_confidence": getattr(deps.decision_engine, "auto_like_threshold", 0.85),
            "last_heartbeat": int(last_heartbeat["ts"] * 1000),
            "idle_seconds": deps.idle_seconds,
            "learning_v2_enabled": bool(learning_v2_state["enabled"]),
            "learning_v2_mode": _learning_v2_mode(),
            "ab": _ab_status(),
            "embedding": embedding_info,
            "calibration": calibration,
            "thresholds": _thresholds_status(),
            "strategy_snapshot_count": len(strategy_snapshots),
            "drift": {
                "degraded": bool(drift_state.get("degraded", False)),
                "reason": str(drift_state.get("reason", "")),
                "last_trigger_ts": _int(drift_state.get("last_trigger_ts", 0), 0),
                "last_recover_ts": _int(drift_state.get("last_recover_ts", 0), 0),
            },
            "control_token": control_token,
        }

    @app.post("/heartbeat")
    def heartbeat():
        last_heartbeat["ts"] = time.time()
        return {"ok": True}

    @app.post("/cleanup")
    def cleanup(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        deps.feedback_store.cleanup_runtime()
        return {"ok": True}

    @app.post("/shutdown")
    def shutdown(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.shutdown_handler:
            deps.shutdown_handler()
        return {"ok": True}

    # 两个 YOLO 预测器和 OpenCV DNN 共享状态，单机推理串行执行。
    inference_lock = threading.Lock()

    @app.post("/infer", response_model=InferResponse)
    def infer(req: InferRequest):
        if req.exposure_threshold > getattr(deps.exposure_scorer, "maximum", 1.0):
            raise HTTPException(status_code=422, detail="Exposure threshold exceeds active model range")
        with inference_lock:
            return infer_frame(req)

    def infer_frame(req: InferRequest):
        last_heartbeat["ts"] = time.time()
        ab_cfg = _ab_status()
        ab_bucket_now, ab_allow_override = _ab_bucket(req.ab_key)

        try:
            img: NDArray[np.generic] = _decode_image(req.image_base64)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        deps.detector.conf_threshold = float(req.conf_threshold)
        detections = deps.detector.detect_array(img)
        matched = None
        if breast_detector is not None and detections:
            regions = breast_detector.detect_array(img)
            matched = _match_chest(detections, regions, req.conf_threshold,
                                   deps.decision_engine.auto_like_threshold, req.near_large_threshold)
            detections = [matched] if matched else []
        if not detections:
            return InferResponse(
                device=deps.device,
                decision=None,
                should_like=False,
                confidence=0.0,
                is_large=False,
                ratio=0.0,
                exposure=0.0,
                breast_exposed=0.0,
                skin_ratio=0.0,
                chest_roi={"x1": 0, "y1": 0, "x2": 0, "y2": 0},
                blur_score=0.0,
                roi_completeness=0.0,
                occlusion_score=1.0,
                learning_prob=0.0,
                learning_prob_big=0.0,
                learning_prob_exposure=0.0,
                learning_prob_big_calibrated=0.0,
                learning_prob_exposure_calibrated=0.0,
                learning_active=False,
                learning_active_exposure=False,
                needs_user_feedback=False,
                feedback_hint="",
                learning_v2_enabled=bool(learning_v2_state["enabled"]),
                learning_v2_mode=_learning_v2_mode(),
                learning_ab_enabled=bool(ab_cfg.get("enabled", False)),
                learning_ab_bucket=ab_bucket_now,
                learning_ab_override_rate=_clamp01(
                    _num(ab_cfg.get("override_rate"), 0.0)
                ),
                base_should_like=False,
                shadow_should_like_v2=False,
                learning_override_applied=False,
                size_score=0.0,
                total_score=0.0,
                breast_detected=False,
                embedding=[],
            )

        best = max(detections, key=lambda d: _num(d.get("chest_to_body_ratio"), 0.0))
        estimate = deps.estimator.estimate(best)
        decision: Decision = (deps.decision_engine.make_decision(detections, min_ratio=req.near_large_threshold)
                              if matched else deps.decision_engine.make_decision(detections))

        exposure_result = deps.exposure_scorer.score(img, best)
        ratio = _num(estimate.get("ratio"), 0.0)
        exposure = _num(exposure_result.get("exposure"), 0.0)

        # 扩展和接口使用相同的比例阈值。旧的纯姿态调用保留原有决策。
        should_like = bool(decision.should_like)
        should_like = should_like and ratio >= req.near_large_threshold
        should_like = should_like and exposure >= req.exposure_threshold
        base_should_like = should_like

        x1, y1, x2, y2 = build_chest_roi(best, img.shape)
        chest_roi_obj = {"x1": x1, "y1": y1, "x2": x2, "y2": y2}

        blur_score, roi_completeness, occlusion_score = _roi_quality_features(
            img,
            {
                "x1": int(chest_roi_obj.get("x1", 0)),
                "y1": int(chest_roi_obj.get("y1", 0)),
                "x2": int(chest_roi_obj.get("x2", 0)),
                "y2": int(chest_roi_obj.get("y2", 0)),
            },
            best,
        )

        learning_v2_enabled_now = bool(learning_v2_state["enabled"])
        learning_v2_mode = _learning_v2_mode()
        learning_v2_shadow_only = learning_v2_mode == "shadow"

        embedding: list[float] = []
        if learning_v2_enabled_now and deps.embedding_extractor is not None:
            embedding = deps.embedding_extractor.extract(img, chest_roi_obj)

        learning_prob_big = 0.0
        learning_prob_exposure = 0.0
        learning_prob_big_calibrated = 0.0
        learning_prob_exposure_calibrated = 0.0
        learning_prob = 0.0
        learning_active = False
        learning_active_exposure = False
        learning_override_applied = False
        shadow_should_like_v2 = base_should_like
        needs_user_feedback = False
        feedback_hint = ""

        big_override_candidate = False
        exposure_override_candidate = False
        quality_low = blur_score < 0.15 or roi_completeness < 0.45
        edge_tags_current = _detect_edge_tags(
            blur_score,
            roi_completeness,
            occlusion_score,
            exposure,
        )
        edge_ready_for_override = _edge_override_ready(edge_tags_current)
        uncertain_low_now, uncertain_high_now = _current_uncertain_bounds()
        override_blocked_by_drift = bool(drift_state.get("degraded", False))

        if deps.learning_model is not None:
            status_big = deps.learning_model.status()
            learning_active = bool(status_big.get("active", False))
            if learning_active:
                learning_prob_big = deps.learning_model.predict_proba(
                    {
                        "ratio": ratio,
                        "exposure": exposure,
                        "breast_exposed": _num(
                            exposure_result.get("breast_exposed"), 0.0
                        ),
                        "skin_ratio": _num(exposure_result.get("skin_ratio"), 0.0),
                        "confidence": float(decision.confidence),
                        "roi_w": float(
                            int(chest_roi_obj.get("x2", 0))
                            - int(chest_roi_obj.get("x1", 0))
                        ),
                        "roi_h": float(
                            int(chest_roi_obj.get("y2", 0))
                            - int(chest_roi_obj.get("y1", 0))
                        ),
                        "blur_score": blur_score,
                        "roi_completeness": roi_completeness,
                        "occlusion_score": occlusion_score,
                        "embedding": embedding,
                    }
                )
                if deps.preference_calibrator is not None:
                    learning_prob_big_calibrated = deps.preference_calibrator.calibrate(
                        "big", learning_prob_big
                    )
                else:
                    learning_prob_big_calibrated = learning_prob_big
                big_override_base = _effective_override_prob(
                    "big", status_big.get("override_prob", 0.9)
                )
                big_override_threshold = min(
                    0.99,
                    big_override_base + (0.03 if quality_low else 0.0),
                )
                big_override_candidate = (
                    learning_prob_big_calibrated >= big_override_threshold
                )

                if (
                    uncertain_low_now
                    <= learning_prob_big_calibrated
                    <= uncertain_high_now
                ):
                    needs_user_feedback = True
                    if not feedback_hint:
                        feedback_hint = "uncertain"

        if deps.learning_model_exposure is not None:
            status_exp = deps.learning_model_exposure.status()
            learning_active_exposure = bool(status_exp.get("active", False))
            if learning_active_exposure:
                learning_prob_exposure = deps.learning_model_exposure.predict_proba(
                    {
                        "ratio": ratio,
                        "exposure": exposure,
                        "breast_exposed": _num(
                            exposure_result.get("breast_exposed"), 0.0
                        ),
                        "skin_ratio": _num(exposure_result.get("skin_ratio"), 0.0),
                        "confidence": float(decision.confidence),
                        "roi_w": float(
                            int(chest_roi_obj.get("x2", 0))
                            - int(chest_roi_obj.get("x1", 0))
                        ),
                        "roi_h": float(
                            int(chest_roi_obj.get("y2", 0))
                            - int(chest_roi_obj.get("y1", 0))
                        ),
                        "blur_score": blur_score,
                        "roi_completeness": roi_completeness,
                        "occlusion_score": occlusion_score,
                        "embedding": embedding,
                    }
                )
                if deps.preference_calibrator is not None:
                    learning_prob_exposure_calibrated = (
                        deps.preference_calibrator.calibrate(
                            "exposure", learning_prob_exposure
                        )
                    )
                else:
                    learning_prob_exposure_calibrated = learning_prob_exposure
                exposure_override_base = _effective_override_prob(
                    "exposure", status_exp.get("override_prob", 0.9)
                )
                exposure_override_threshold = min(
                    0.99,
                    exposure_override_base + (0.03 if quality_low else 0.0),
                )
                exposure_override_candidate = (
                    learning_prob_exposure_calibrated >= exposure_override_threshold
                )
                if (
                    uncertain_low_now
                    <= learning_prob_exposure_calibrated
                    <= uncertain_high_now
                ):
                    needs_user_feedback = True
                    if not feedback_hint:
                        feedback_hint = "uncertain"
        else:
            learning_active_exposure = False
            learning_prob_exposure = exposure
            if deps.preference_calibrator is not None:
                learning_prob_exposure_calibrated = (
                    deps.preference_calibrator.calibrate(
                        "exposure", learning_prob_exposure
                    )
                )
            else:
                learning_prob_exposure_calibrated = learning_prob_exposure
            exposure_override_candidate = True

        if learning_prob_big_calibrated == 0.0:
            if deps.preference_calibrator is not None:
                learning_prob_big_calibrated = deps.preference_calibrator.calibrate(
                    "big", learning_prob_big
                )
            else:
                learning_prob_big_calibrated = learning_prob_big

        if big_override_candidate and exposure_override_candidate:
            shadow_should_like_v2 = True
            if not base_should_like:
                feedback_hint = "override"
            if quality_low:
                should_like = False
                feedback_hint = "quality_low"
                needs_user_feedback = True
            elif learning_active_exposure and not edge_ready_for_override:
                should_like = False
                feedback_hint = "edge_unready"
                needs_user_feedback = True
            elif (
                not learning_v2_shadow_only
                and matched is None
                and not override_blocked_by_drift
                and ab_allow_override
            ):
                should_like = True
                learning_override_applied = not base_should_like
            elif override_blocked_by_drift and not feedback_hint:
                feedback_hint = "drift_degraded"

        if feedback_hint in ("override", "drift_degraded"):
            needs_user_feedback = True

        if quality_low and (learning_active or learning_active_exposure):
            needs_user_feedback = True
            if not feedback_hint:
                feedback_hint = "quality_low"

        if needs_user_feedback and not _allow_feedback_prompt(feedback_hint):
            needs_user_feedback = False
            feedback_hint = ""

        learning_prob = learning_prob_big_calibrated
        size_score = _clamp01(ratio if matched else ratio / REFERENCE_RATIO)
        total_score = _clamp01(size_score * _clamp01(exposure))

        return InferResponse(
            device=deps.device,
            decision=("auto_like" if should_like else
                      "manual" if decision.level.value == "manual" and exposure >= req.exposure_threshold
                      else "skip") if matched else decision.level.value,
            should_like=should_like,
            confidence=float(decision.confidence),
            is_large=ratio >= req.near_large_threshold if matched else bool(estimate.get("is_large", False)),
            ratio=ratio,
            exposure=exposure,
            breast_exposed=_num(exposure_result.get("breast_exposed"), 0.0),
            breast_covered=_num(exposure_result.get("breast_covered"), 0.0),
            skin_ratio=_num(exposure_result.get("skin_ratio"), 0.0),
            chest_roi={
                "x1": int(chest_roi_obj.get("x1", 0)),
                "y1": int(chest_roi_obj.get("y1", 0)),
                "x2": int(chest_roi_obj.get("x2", 0)),
                "y2": int(chest_roi_obj.get("y2", 0)),
            },
            blur_score=blur_score,
            roi_completeness=roi_completeness,
            occlusion_score=occlusion_score,
            learning_prob=learning_prob,
            learning_prob_big=learning_prob_big,
            learning_prob_exposure=learning_prob_exposure,
            learning_prob_big_calibrated=learning_prob_big_calibrated,
            learning_prob_exposure_calibrated=learning_prob_exposure_calibrated,
            learning_active=learning_active,
            learning_active_exposure=learning_active_exposure,
            needs_user_feedback=needs_user_feedback,
            feedback_hint=feedback_hint,
            learning_v2_enabled=learning_v2_enabled_now,
            learning_v2_mode=learning_v2_mode,
            learning_ab_enabled=bool(ab_cfg.get("enabled", False)),
            learning_ab_bucket=ab_bucket_now,
            learning_ab_override_rate=_clamp01(_num(ab_cfg.get("override_rate"), 0.0)),
            base_should_like=base_should_like,
            shadow_should_like_v2=shadow_should_like_v2,
            learning_override_applied=learning_override_applied,
            size_score=size_score,
            total_score=total_score,
            breast_detected=matched is not None,
            embedding=embedding,
        )

    @app.post("/feedback")
    def feedback(req: FeedbackRequest, x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        last_heartbeat["ts"] = time.time()

        roi_jpeg: bytes | None = None
        if req.save_roi and req.image_base64 and req.chest_roi:
            try:
                img = _decode_image(req.image_base64)
                roi_jpeg = _extract_roi_jpeg(img, req.chest_roi)
            except ValueError:
                roi_jpeg = None

        record = deps.feedback_store.add_feedback(
            url=req.url,
            label=req.label,
            ratio=req.ratio,
            exposure=req.exposure,
            confidence=req.confidence,
            save_roi=req.save_roi,
            roi_jpeg_bytes=roi_jpeg,
        )

        learned = False
        train_limited = False
        if deps.learning_store is not None and deps.learning_model is not None:
            big_label, exposure_label = _feedback_to_dual_labels(req.label)
            big_level, exposure_level = _feedback_to_dual_levels(req.label)

            emb: list[float] = []
            blur_score = 0.0
            roi_completeness = 0.0
            occlusion_score = 1.0
            if (
                deps.embedding_extractor is not None
                and req.image_base64 is not None
                and req.chest_roi is not None
            ):
                with contextlib.suppress(ValueError):
                    img = _decode_image(req.image_base64)
                    emb = deps.embedding_extractor.extract(img, req.chest_roi)
                    blur_score, roi_completeness, occlusion_score = (
                        _roi_quality_features(
                            img,
                            req.chest_roi,
                            {
                                "chest_width": _num(req.chest_roi.get("x2", 0), 0.0)
                                - _num(req.chest_roi.get("x1", 0), 0.0),
                                "chest_height": _num(req.chest_roi.get("y2", 0), 0.0)
                                - _num(req.chest_roi.get("y1", 0), 0.0),
                            },
                        )
                    )

            now_ms = int(time.time() * 1000)
            chest = req.chest_roi or {}
            roi_w = max(0, int(chest.get("x2", 0)) - int(chest.get("x1", 0)))
            roi_h = max(0, int(chest.get("y2", 0)) - int(chest.get("y1", 0)))

            row = deps.learning_store.add_sample(
                {
                    "url": req.url,
                    "ts": now_ms,
                    "label": big_label,
                    "exposure_label": exposure_label,
                    "ratio": req.ratio,
                    "exposure": req.exposure,
                    "breast_exposed": req.exposure,
                    "skin_ratio": req.exposure,
                    "confidence": req.confidence,
                    "roi_w": roi_w,
                    "roi_h": roi_h,
                    "blur_score": blur_score,
                    "roi_completeness": roi_completeness,
                    "occlusion_score": occlusion_score,
                    "big_level": big_level,
                    "exposure_level": exposure_level,
                    "target": _level_to_target(big_level),
                    "target_exposure": _level_to_target(exposure_level),
                    "embedding": emb,
                }
            )

            if _allow_training_now():
                deps.learning_model.train_incremental([row])
                if deps.learning_model_exposure is not None:
                    row_exp = dict(row)
                    row_exp["label"] = exposure_label
                    row_exp["target"] = _level_to_target(exposure_level)
                    deps.learning_model_exposure.train_incremental([row_exp])
                learned = True
                _push_strategy_snapshot("train_feedback")
            else:
                train_limited = True

            if deps.learning_metrics_store is not None:
                deps.learning_metrics_store.add_event(
                    {
                        "ts": now_ms,
                        "source": "feedback_label",
                        "label": big_label,
                        "big_level": big_level,
                        "exposure_level": exposure_level,
                        "learning_v2_mode": _learning_v2_mode(),
                        "trained": learned,
                        "train_limited": train_limited,
                        "replay_used": 0,
                    }
                )

        return {
            "ok": True,
            "id": record.get("id"),
            "learned": learned,
            "train_limited": train_limited,
        }

    @app.get("/feedback/suggest-thresholds")
    def suggest_thresholds(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        return deps.feedback_store.suggest_thresholds()

    @app.get("/feedback/export")
    def export_feedback(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        payload = deps.feedback_store.export_zip_bytes()
        headers = {
            "Content-Disposition": "attachment; filename=feedback_dataset.zip",
        }
        return Response(content=payload, media_type="application/zip", headers=headers)

    @app.post("/learning/enable")
    def learning_enable(
        req: LearningEnableRequest,
        x_bigo_token: str = Header(default=""),
    ):
        _require_token(x_bigo_token)
        learning_enabled["value"] = bool(req.enabled)
        _save_runtime_state()
        _audit("learning_enable", {"enabled": learning_enabled["value"]})
        return {"ok": True, "enabled": learning_enabled["value"]}

    @app.post("/learning/mode")
    def learning_mode(
        req: LearningModeRequest,
        x_bigo_token: str = Header(default=""),
    ):
        _require_token(x_bigo_token)
        if req.enabled and deps.embedding_extractor is None:
            raise HTTPException(status_code=400, detail="learning v2 unavailable")
        learning_v2_state["enabled"] = bool(req.enabled)
        learning_v2_state["shadow_only"] = bool(req.shadow_only and req.enabled)
        if bool(drift_state.get("degraded", False)) and bool(req.enabled):
            learning_v2_state["shadow_only"] = True
        _save_runtime_state()
        _push_strategy_snapshot("manual_mode_change")
        _audit(
            "learning_mode",
            {
                "enabled": bool(learning_v2_state["enabled"]),
                "shadow_only": bool(learning_v2_state["shadow_only"]),
                "mode": _learning_v2_mode(),
            },
        )
        return {
            "ok": True,
            "learning_v2_enabled": bool(learning_v2_state["enabled"]),
            "learning_v2_mode": _learning_v2_mode(),
        }

    @app.post("/learning/ab")
    def learning_ab(
        req: LearningABRequest,
        x_bigo_token: str = Header(default=""),
    ):
        _require_token(x_bigo_token)
        if req.enabled is not None:
            ab_state["enabled"] = bool(req.enabled)
        if req.override_rate is not None:
            ab_state["override_rate"] = _clamp01(float(req.override_rate))

        _save_runtime_state()
        _push_strategy_snapshot("manual_ab_change")
        _audit("learning_ab", {"ab": _ab_status()})
        return {"ok": True, "ab": _ab_status()}

    @app.post("/learning/thresholds")
    def learning_thresholds(
        req: LearningThresholdsRequest,
        x_bigo_token: str = Header(default=""),
    ):
        _require_token(x_bigo_token)

        if req.big_override_prob is not None:
            threshold_overrides["big_override_prob"] = float(req.big_override_prob)
        if req.exposure_override_prob is not None:
            threshold_overrides["exposure_override_prob"] = float(
                req.exposure_override_prob
            )
        if req.uncertain_low is not None:
            threshold_overrides["uncertain_low"] = float(req.uncertain_low)
        if req.uncertain_high is not None:
            threshold_overrides["uncertain_high"] = float(req.uncertain_high)

        _current_uncertain_bounds()
        _save_runtime_state()
        _push_strategy_snapshot("manual_threshold_change")
        _audit("learning_thresholds", {"thresholds": _thresholds_status()})

        return {
            "ok": True,
            "thresholds": _thresholds_status(),
        }

    @app.get("/learning/suggest-thresholds")
    def learning_suggest_thresholds(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)

        if deps.preference_calibrator is not None:
            suggestions = deps.preference_calibrator.suggest_thresholds()
        else:
            suggestions = {
                "big": {
                    "ready": False,
                    "count": 0,
                    "recommended_override_prob": 0.9,
                    "recommended_uncertain_low": 0.4,
                    "recommended_uncertain_high": 0.6,
                },
                "exposure": {
                    "ready": False,
                    "count": 0,
                    "recommended_override_prob": 0.9,
                    "recommended_uncertain_low": 0.4,
                    "recommended_uncertain_high": 0.6,
                },
            }

        return {
            "ok": True,
            "suggestions": suggestions,
            "thresholds": _thresholds_status(),
        }

    @app.get("/learning/status")
    def learning_status(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        _prune_hourly(prompt_events)
        _prune_hourly(train_events)
        uncertain_low_now, uncertain_high_now = _current_uncertain_bounds()
        store_stats = (
            deps.learning_store.stats()
            if deps.learning_store is not None
            else {
                "total_samples": 0,
                "samples_pos": 0,
                "samples_neg": 0,
                "samples_weak_neg": 0,
                "last_sample_ts": 0,
            }
        )
        model_status = (
            deps.learning_model.status()
            if deps.learning_model is not None
            else {
                "active": False,
                "model_version": "",
                "override_prob": 0.9,
                "min_pos_samples": 20,
            }
        )
        model_exposure_status = (
            deps.learning_model_exposure.status()
            if deps.learning_model_exposure is not None
            else {
                "active": False,
                "model_version": "",
                "override_prob": 0.9,
                "min_pos_samples": 20,
            }
        )
        model_status = {
            **model_status,
            "override_prob_effective": _effective_override_prob(
                "big", model_status.get("override_prob", 0.9)
            ),
            "uncertain_low": uncertain_low_now,
            "uncertain_high": uncertain_high_now,
            "prompt_budget_per_hour": prompt_budget_per_hour,
            "prompt_used_last_hour": len(prompt_events),
            "prompt_cooldown_seconds": prompt_cooldown_seconds,
            "train_budget_per_hour": train_budget_per_hour,
            "train_used_last_hour": len(train_events),
            "learning_v2_enabled": bool(learning_v2_state["enabled"]),
            "learning_v2_mode": _learning_v2_mode(),
            "replay_enabled": replay_enabled,
            "replay_batch_size": replay_batch_size,
            "replay_min_total_samples": replay_min_total_samples,
            "edge_required_level_for_override": edge_required_level_for_override,
            "edge_promotion_min_samples": edge_promotion_min_samples,
            "edge_promotion_min_precision": edge_promotion_min_precision,
            "edge_weight_promotion_step": edge_weight_promotion_step,
            "edge_weight_max": edge_weight_max,
            "hard_neg_mining_enabled": hard_neg_mining_enabled,
            "hard_neg_mining_max_per_hour": hard_neg_mining_max_per_hour,
        }
        model_exposure_status = {
            **model_exposure_status,
            "override_prob_effective": _effective_override_prob(
                "exposure", model_exposure_status.get("override_prob", 0.9)
            ),
            "uncertain_low": uncertain_low_now,
            "uncertain_high": uncertain_high_now,
        }
        model_status_any: JSONDict = dict(model_status)
        model_exposure_any: JSONDict = dict(model_exposure_status)
        if deps.embedding_extractor is not None:
            model_status_any["embedding"] = deps.embedding_extractor.info()
            model_exposure_any["embedding"] = deps.embedding_extractor.info()
        metrics_stats = (
            deps.learning_metrics_store.stats()
            if deps.learning_metrics_store is not None
            else {
                "total_events": 0,
                "confirm_events": 0,
                "overall_precision": 0.0,
                "override_precision": 0.0,
                "uncertain_precision": 0.0,
                "shadow_diff_confirms": 0,
                "shadow_v2_win_rate": 0.0,
                "avg_replay_used": 0.0,
                "avg_big_level": 0.0,
                "avg_exposure_level": 0.0,
                "train_limited_events": 0,
                "last_event_ts": 0,
            }
        )
        calibration = (
            deps.preference_calibrator.stats()
            if deps.preference_calibrator is not None
            else {
                "big": {"count": 0, "avg_level": 0.0},
                "exposure": {"count": 0, "avg_level": 0.0},
            }
        )
        audit_stats = (
            deps.learning_audit_store.stats()
            if deps.learning_audit_store is not None
            else {
                "total_events": 0,
                "last_event_ts": 0,
                "by_action": {},
            }
        )
        return {
            "enabled": learning_enabled["value"],
            "learning_v2_enabled": bool(learning_v2_state["enabled"]),
            "learning_v2_mode": _learning_v2_mode(),
            "ab": _ab_status(),
            "stats": store_stats,
            "model": model_status_any,
            "model_exposure": model_exposure_any,
            "metrics": metrics_stats,
            "calibration": calibration,
            "audit": audit_stats,
            "thresholds": _thresholds_status(),
            "curriculum": edge_curriculum_state,
            "strategy_snapshot_count": len(strategy_snapshots),
            "drift": {
                "degraded": bool(drift_state.get("degraded", False)),
                "reason": str(drift_state.get("reason", "")),
                "last_trigger_ts": _int(drift_state.get("last_trigger_ts", 0), 0),
                "trigger_count": _int(drift_state.get("trigger_count", 0), 0),
                "last_recover_ts": _int(drift_state.get("last_recover_ts", 0), 0),
                "recover_count": _int(drift_state.get("recover_count", 0), 0),
                "min_confirms": drift_min_confirms,
                "override_precision_min": drift_override_precision_min,
                "shadow_win_rate_min": drift_shadow_win_rate_min,
                "cooldown_seconds": drift_cooldown_seconds,
                "recovery_min_confirms": recovery_min_confirms,
                "recovery_override_precision_min": recovery_override_precision_min,
                "recovery_shadow_win_rate_min": recovery_shadow_win_rate_min,
                "recovery_cooldown_seconds": recovery_cooldown_seconds,
            },
        }

    @app.post("/learning/record")
    def learning_record(
        req: LearningRecordRequest,
        x_bigo_token: str = Header(default=""),
    ):
        _require_token(x_bigo_token)
        if deps.learning_store is None:
            raise HTTPException(status_code=503, detail="learning store unavailable")

        if req.label not in ("pos", "weak_neg", "neg"):
            raise HTTPException(
                status_code=400, detail="label must be pos, weak_neg or neg"
            )

        # 服务端质量闸门（权威）
        has_quality_features = (
            req.blur_score > 0.0
            or req.roi_completeness > 0.0
            or req.occlusion_score > 0.0
        )
        server_quality_pass = _check_quality_gate(
            req.blur_score,
            req.roi_completeness,
            req.occlusion_score,
        )
        quality_pass_final = bool(req.quality_pass)
        if has_quality_features:
            quality_pass_final = bool(req.quality_pass and server_quality_pass)

        # Phase A: 样本类型分类（支持新字段或从旧字段推断）
        if req.sample_type and _is_valid_sample_type(req.sample_type):
            sample_type = req.sample_type
            sample_weight = req.sample_weight
        else:
            # 旧客户端兼容：根据 label 和 quality_pass 推断
            sample_type, sample_weight = _infer_sample_type_from_legacy(
                req.label, quality_pass_final
            )

        event_id = (
            req.event_id or f"evt_{int(_stable_ratio(f'{req.url}:{req.ts}') * 1000000)}"
        )
        frame_ts = req.frame_ts if req.frame_ts > 0 else req.ts

        # Phase A: 边缘标签检测（如果前端未提供则自动检测）
        edge_tags = req.edge_tags
        if not edge_tags and req.label == "pos" and has_quality_features:
            edge_tags = _detect_edge_tags(
                req.blur_score,
                req.roi_completeness,
                req.occlusion_score,
                req.exposure,
            )

        # 正样本类型与质量状态对齐（防止客户端误报 clean_pos）
        if (
            req.label == "pos"
            and has_quality_features
            and not quality_pass_final
            and sample_type == "clean_pos"
        ):
            sample_type = "edge_pos"

        hard_neg_mined = False
        should_mine_hard_neg = (
            req.label in ("neg", "weak_neg")
            and str(req.source) == "confirm"
            and bool(req.predicted_like)
            and has_quality_features
            and quality_pass_final
            and req.confidence >= _current_uncertain_bounds()[1]
        )
        if should_mine_hard_neg and _allow_hard_neg_mining_now():
            sample_type = "hard_neg"
            sample_weight = max(float(sample_weight), DEFAULT_SAMPLE_WEIGHT["hard_neg"])
            hard_neg_mined = True
            _audit(
                "hard_neg_mined",
                {
                    "url": req.url,
                    "event_id": event_id,
                    "frame_ts": frame_ts,
                    "confidence": req.confidence,
                    "source": req.source,
                },
            )

        # 课程状态驱动 edge_pos 权重提升
        sample_weight = _apply_curriculum_weight(
            sample_type=sample_type,
            sample_weight=float(sample_weight),
            edge_tags=edge_tags,
            curriculum=edge_curriculum_state,
            step=edge_weight_promotion_step,
            max_weight=edge_weight_max,
        )
        sample_weight = min(2.0, max(0.0, float(sample_weight)))

        big_level = int(req.big_level)
        exposure_level = int(req.exposure_level)

        target_big = (
            _level_to_target(big_level)
            if big_level >= 0
            else _label_to_target(req.label)
        )
        exposure_label_norm = _norm_label(req.exposure_label)
        if exposure_level >= 0:
            target_exposure = _level_to_target(exposure_level)
            exposure_label_final = _level_to_label(exposure_level)
        elif exposure_label_norm:
            target_exposure = _label_to_target(exposure_label_norm)
            exposure_label_final = exposure_label_norm
        else:
            target_exposure = _clamp01(req.exposure)
            exposure_label_final = _level_to_label(int(round(target_exposure * 4.0)))

        history_rows = deps.learning_store.read_samples()

        # Phase A: 幂等去重（event_id + frame_ts + sample_type）
        dedupe_key = f"{event_id}:{frame_ts}:{sample_type}"
        for row in history_rows:
            row_event_id = str(row.get("event_id", ""))
            row_frame_ts = _int(row.get("frame_ts"), 0)
            row_sample_type = str(row.get("sample_type", ""))
            row_key = f"{row_event_id}:{row_frame_ts}:{row_sample_type}"
            if row_key == dedupe_key:
                return {
                    "ok": True,
                    "stats": deps.learning_store.stats(),
                    "model": None,
                    "model_exposure": None,
                    "trained": False,
                    "train_limited": False,
                    "train_reason": "deduped",
                    "governor_reason": "deduped",
                    "replay_used": 0,
                    "hard_neg_mined": False,
                    "deduped": True,
                }

        # Phase A: 新增字段写入存储
        record = deps.learning_store.add_sample(
            {
                "url": req.url,
                "ts": req.ts,
                "label": req.label,
                "ratio": req.ratio,
                "exposure": req.exposure,
                "breast_exposed": req.breast_exposed,
                "skin_ratio": req.skin_ratio,
                "confidence": req.confidence,
                "roi_w": req.roi_w,
                "roi_h": req.roi_h,
                "blur_score": req.blur_score,
                "roi_completeness": req.roi_completeness,
                "occlusion_score": req.occlusion_score,
                "big_level": big_level,
                "exposure_level": exposure_level,
                "target": target_big,
                "target_exposure": target_exposure,
                "exposure_label": exposure_label_final,
                "embedding": req.embedding,
                # Phase A 新增字段
                "event_id": event_id,
                "frame_ts": frame_ts,
                "sample_type": sample_type,
                "sample_weight": sample_weight,
                "edge_tags": edge_tags,
                "quality_pass": quality_pass_final,
                "event_score": req.event_score,
            }
        )

        model_status = None
        model_exposure_status = None
        trained = False
        train_limited = False
        replay_used = 0
        train_reason = "train_not_requested"
        governor_reason = "not_requested"

        # Phase A: 检查负样本保底比例（仅在扩展字段场景生效）
        # 如果 sample_type 为空（旧客户端），跳过此检查以保持兼容
        sample_types_for_check = [sample_type] if req.sample_type else []

        if req.train and deps.learning_model is not None:
            if bool(drift_state.get("degraded", False)):
                train_limited = True
                train_reason = "drift_degraded"
                governor_reason = "drift_degraded"
                model_status = deps.learning_model.status()
                if deps.learning_model_exposure is not None:
                    model_exposure_status = deps.learning_model_exposure.status()
            elif _allow_training_now():
                train_batch = _build_replay_batch(record, history_rows)

                # Phase A: 仅当负样本比例达标时才训练
                can_train = True
                if (
                    has_quality_features
                    and sample_type in ("clean_pos", "edge_pos")
                    and not quality_pass_final
                ):
                    can_train = False
                    train_reason = "quality_gate_failed"

                if req.sample_type and can_train:
                    sample_types_for_check = [
                        str(row.get("sample_type", ""))
                        for row in train_batch
                        if str(row.get("sample_type", ""))
                    ]
                    if sample_types_for_check:
                        can_train = _validate_negative_sample_ratio(
                            sample_types_for_check
                        )
                        if not can_train:
                            train_reason = "negative_ratio_low"

                if can_train:
                    replay_used = max(0, len(train_batch) - 1)
                    # Phase A: 传入 sample_weight 到训练（需要扩展 LearningModel）
                    model_status = deps.learning_model.train_incremental(train_batch)
                    if deps.learning_model_exposure is not None:
                        exp_batch: JSONRows = []
                        for row in train_batch:
                            exp_label = _norm_label(row.get("exposure_label"))
                            if not exp_label:
                                exp_label = _norm_label(row.get("label"))
                            if not exp_label:
                                continue
                            row_exp = dict(row)
                            row_exp["label"] = exp_label
                            t_exp = _num(row.get("target_exposure"), -1.0)
                            if 0.0 <= t_exp <= 1.0:
                                row_exp["target"] = t_exp
                            exp_batch.append(row_exp)
                        if exp_batch:
                            model_exposure_status = (
                                deps.learning_model_exposure.train_incremental(
                                    exp_batch
                                )
                            )
                        else:
                            model_exposure_status = (
                                deps.learning_model_exposure.status()
                            )
                    trained = True
                    train_reason = "trained"
                    governor_reason = "allowed"
                    _push_strategy_snapshot("train_record")
                else:
                    # 负样本不足，仅入库不训练
                    train_limited = True
                    model_status = deps.learning_model.status()
                    if deps.learning_model_exposure is not None:
                        model_exposure_status = deps.learning_model_exposure.status()
                    governor_reason = train_reason
            else:
                train_limited = True
                train_reason = "budget_limited"
                governor_reason = "budget_limited"
                model_status = deps.learning_model.status()
                if deps.learning_model_exposure is not None:
                    model_exposure_status = deps.learning_model_exposure.status()
        elif req.train:
            governor_reason = "model_unavailable"

        _audit(
            "learning_train_decision",
            {
                "event_id": event_id,
                "frame_ts": frame_ts,
                "requested": bool(req.train),
                "trained": trained,
                "train_limited": train_limited,
                "train_reason": train_reason,
                "governor_reason": governor_reason,
                "replay_used": replay_used,
            },
        )

        if deps.learning_metrics_store is not None:
            deps.learning_metrics_store.add_event(
                {
                    "ts": req.ts,
                    "source": req.source,
                    "label": req.label,
                    "confirm_is_accurate": req.confirm_is_accurate,
                    "predicted_like": req.predicted_like,
                    "predicted_like_base": req.predicted_like_base,
                    "predicted_exposure_like": req.predicted_exposure_like,
                    "predicted_exposure_like_base": req.predicted_exposure_like_base,
                    "big_level": big_level,
                    "exposure_level": exposure_level,
                    "learning_prob": req.learning_prob,
                    "learning_prob_exposure": req.learning_prob_exposure,
                    "learning_v2_mode": req.learning_v2_mode or _learning_v2_mode(),
                    "feedback_hint": req.feedback_hint,
                    "trained": trained,
                    "train_limited": train_limited,
                    "train_reason": train_reason,
                    "governor_reason": governor_reason,
                    "replay_used": replay_used,
                    "hard_neg_mined": hard_neg_mined,
                    # Phase A 新增指标
                    "sample_type": sample_type,
                    "sample_weight": sample_weight,
                    "edge_tags": edge_tags,
                    "quality_pass": quality_pass_final,
                }
            )
            if str(req.source) == "confirm":
                _update_edge_curriculum_from_metrics()
                degraded = _maybe_auto_degrade_from_metrics()
                if not degraded:
                    _maybe_auto_recover_from_metrics()

        if deps.preference_calibrator is not None:
            big_level_for_calibration = (
                big_level if big_level >= 0 else _target_to_level(target_big)
            )
            exposure_level_for_calibration = (
                exposure_level
                if exposure_level >= 0
                else _target_to_level(target_exposure)
            )

            if req.learning_prob is not None:
                deps.preference_calibrator.add_feedback(
                    task="big",
                    prob=float(req.learning_prob),
                    level=big_level_for_calibration,
                    ts=req.ts,
                )

            if req.learning_prob_exposure is not None:
                deps.preference_calibrator.add_feedback(
                    task="exposure",
                    prob=float(req.learning_prob_exposure),
                    level=exposure_level_for_calibration,
                    ts=req.ts,
                )

        return {
            "ok": True,
            "stats": deps.learning_store.stats(),
            "model": model_status,
            "model_exposure": model_exposure_status,
            "trained": trained,
            "train_limited": train_limited,
            "train_reason": train_reason,
            "governor_reason": governor_reason,
            "replay_used": replay_used,
            "hard_neg_mined": hard_neg_mined,
        }

    @app.post("/learning/reset")
    def learning_reset(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_store is not None:
            deps.learning_store.reset()
        if deps.learning_model is not None:
            deps.learning_model.reset()
        if deps.learning_model_exposure is not None:
            deps.learning_model_exposure.reset()
        if deps.learning_metrics_store is not None:
            deps.learning_metrics_store.reset()
        if deps.preference_calibrator is not None:
            deps.preference_calibrator.reset()
        threshold_overrides["big_override_prob"] = None
        threshold_overrides["exposure_override_prob"] = None
        threshold_overrides["uncertain_low"] = uncertain_low_default
        threshold_overrides["uncertain_high"] = uncertain_high_default
        ab_state["enabled"] = ab_enabled_default
        ab_state["override_rate"] = ab_override_rate_default
        strategy_snapshots.clear()
        edge_curriculum_state.clear()
        edge_curriculum_state.update(_empty_curriculum_state())
        _clear_drift_state()
        _save_runtime_state()
        _audit("learning_reset", {"ok": True})
        return {"ok": True}

    @app.post("/learning/rollback")
    def learning_rollback(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        rolled_back = False
        rolled_back_exposure = False
        restored_strategy = False

        if deps.learning_model is not None:
            rolled_back = bool(deps.learning_model.rollback())
        if deps.learning_model_exposure is not None:
            rolled_back_exposure = bool(deps.learning_model_exposure.rollback())

        if rolled_back or rolled_back_exposure:
            _clear_drift_state()
            big_ver, exp_ver = _model_versions()
            restored_strategy = _restore_snapshot_for_versions(big_ver, exp_ver)

        _audit(
            "learning_rollback",
            {
                "rolled_back": rolled_back,
                "rolled_back_exposure": rolled_back_exposure,
                "restored_strategy": restored_strategy,
            },
        )

        return {
            "ok": True,
            "rolled_back": rolled_back,
            "rolled_back_exposure": rolled_back_exposure,
            "restored_strategy": restored_strategy,
            "model": deps.learning_model.status()
            if deps.learning_model is not None
            else None,
            "model_exposure": (
                deps.learning_model_exposure.status()
                if deps.learning_model_exposure is not None
                else None
            ),
            "drift": {
                "degraded": bool(drift_state.get("degraded", False)),
                "reason": str(drift_state.get("reason", "")),
            },
            "ab": _ab_status(),
            "thresholds": _thresholds_status(),
        }

    @app.get("/learning/audit")
    def learning_audit(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_audit_store is None:
            return {
                "stats": {
                    "total_events": 0,
                    "last_event_ts": 0,
                    "by_action": {},
                },
                "recent": [],
            }
        rows = deps.learning_audit_store.read_events()
        return {
            "stats": deps.learning_audit_store.stats(),
            "recent": rows[-50:],
        }

    @app.get("/learning/audit/export")
    def learning_audit_export(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_audit_store is None:
            raise HTTPException(status_code=503, detail="learning audit unavailable")
        payload = deps.learning_audit_store.export_zip_bytes()
        headers = {
            "Content-Disposition": "attachment; filename=learning_audit.zip",
        }
        return Response(content=payload, media_type="application/zip", headers=headers)

    @app.get("/learning/metrics")
    def learning_metrics(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_metrics_store is None:
            return {
                "stats": {
                    "total_events": 0,
                    "confirm_events": 0,
                    "overall_precision": 0.0,
                    "override_precision": 0.0,
                    "uncertain_precision": 0.0,
                    "shadow_diff_confirms": 0,
                    "shadow_v2_win_rate": 0.0,
                    "avg_replay_used": 0.0,
                    "avg_big_level": 0.0,
                    "avg_exposure_level": 0.0,
                    "train_limited_events": 0,
                    "last_event_ts": 0,
                },
                "recent": [],
            }
        rows = deps.learning_metrics_store.read_events()
        return {
            "stats": deps.learning_metrics_store.stats(),
            "recent": rows[-20:],
        }

    @app.get("/learning/metrics/export")
    def learning_metrics_export(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_metrics_store is None:
            raise HTTPException(status_code=503, detail="learning metrics unavailable")
        payload = deps.learning_metrics_store.export_zip_bytes()
        headers = {
            "Content-Disposition": "attachment; filename=learning_metrics.zip",
        }
        return Response(content=payload, media_type="application/zip", headers=headers)

    @app.get("/learning/export")
    def learning_export(x_bigo_token: str = Header(default="")):
        _require_token(x_bigo_token)
        if deps.learning_store is None:
            raise HTTPException(status_code=503, detail="learning store unavailable")
        payload = deps.learning_store.export_zip_bytes()
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
            with zipfile.ZipFile(io.BytesIO(payload), "r") as base_zip:
                for name in base_zip.namelist():
                    zf.writestr(name, base_zip.read(name))

            if deps.learning_metrics_store is not None:
                m_payload = deps.learning_metrics_store.export_zip_bytes()
                with zipfile.ZipFile(io.BytesIO(m_payload), "r") as mz:
                    for name in mz.namelist():
                        zf.writestr(name, mz.read(name))

            if deps.learning_audit_store is not None:
                a_payload = deps.learning_audit_store.export_zip_bytes()
                with zipfile.ZipFile(io.BytesIO(a_payload), "r") as az:
                    for name in az.namelist():
                        zf.writestr(name, az.read(name))

            if deps.learning_model is not None:
                zf.writestr(
                    "model_status_big.json",
                    json.dumps(
                        deps.learning_model.status(), ensure_ascii=False, indent=2
                    ),
                )
            if deps.learning_model_exposure is not None:
                zf.writestr(
                    "model_status_exposure.json",
                    json.dumps(
                        deps.learning_model_exposure.status(),
                        ensure_ascii=False,
                        indent=2,
                    ),
                )

            calibration_stats = (
                deps.preference_calibrator.stats()
                if deps.preference_calibrator is not None
                else {
                    "big": {"count": 0, "avg_level": 0.0},
                    "exposure": {"count": 0, "avg_level": 0.0},
                }
            )
            zf.writestr(
                "preference_calibration_stats.json",
                json.dumps(calibration_stats, ensure_ascii=False, indent=2),
            )

            if deps.preference_calibrator is not None:
                cal_file = getattr(deps.preference_calibrator, "data_file", None)
                if isinstance(cal_file, Path) and cal_file.exists():
                    zf.writestr(
                        "preference_calibration.json",
                        cal_file.read_text(encoding="utf-8"),
                    )

            zf.writestr(
                "learning_status_snapshot.json",
                json.dumps(
                    {
                        "enabled": learning_enabled["value"],
                        "learning_v2_enabled": bool(learning_v2_state["enabled"]),
                        "learning_v2_mode": _learning_v2_mode(),
                        "ab": _ab_status(),
                        "thresholds": _thresholds_status(),
                        "curriculum": edge_curriculum_state,
                        "drift": {
                            "degraded": bool(drift_state.get("degraded", False)),
                            "reason": str(drift_state.get("reason", "")),
                            "last_trigger_ts": _int(
                                drift_state.get("last_trigger_ts", 0), 0
                            ),
                            "trigger_count": _int(
                                drift_state.get("trigger_count", 0), 0
                            ),
                            "last_recover_ts": _int(
                                drift_state.get("last_recover_ts", 0), 0
                            ),
                            "recover_count": _int(
                                drift_state.get("recover_count", 0), 0
                            ),
                        },
                        "strategy_snapshot_count": len(strategy_snapshots),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )

            zf.writestr(
                "learning_runtime_state_snapshot.json",
                json.dumps(_serialize_runtime_state(), ensure_ascii=False, indent=2),
            )

            if runtime_state_file.exists():
                zf.writestr(
                    "learning_runtime_state.json",
                    runtime_state_file.read_text(encoding="utf-8"),
                )

        payload = bundle.getvalue()
        headers = {
            "Content-Disposition": "attachment; filename=learning_dataset.zip",
        }
        return Response(content=payload, media_type="application/zip", headers=headers)

    return app
