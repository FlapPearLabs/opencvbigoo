"""胸部暴露评分模块。"""

from __future__ import annotations

import importlib
from typing import Any, Mapping, cast

import cv2
import numpy as np
from numpy.typing import NDArray


def _num(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def build_chest_roi(
    detection: Mapping[str, object], image_shape: tuple[int, ...]
) -> tuple[int, int, int, int]:
    if len(image_shape) < 2:
        return (0, 0, 0, 0)

    height = int(image_shape[0])
    width = int(image_shape[1])

    center = detection.get("chest_center")
    chest_width = _num(detection.get("chest_width"), 0.0)
    chest_height = _num(detection.get("chest_height"), 0.0)

    if not isinstance(center, list) or len(center) < 2:
        return (0, 0, width, height)

    cx = _num(center[0], width / 2)
    cy = _num(center[1], height / 2)

    if chest_width <= 0 or chest_height <= 0:
        return (0, 0, width, height)

    x1 = max(0, int(round(cx - chest_width / 2)))
    y1 = max(0, int(round(cy - chest_height / 2)))
    x2 = min(width, int(round(cx + chest_width / 2)))
    y2 = min(height, int(round(cy + chest_height / 2)))

    if x2 <= x1 or y2 <= y1:
        return (0, 0, width, height)

    return (x1, y1, x2, y2)


def compute_exposure_score(
    breast_exposed: float,
    skin_ratio: float,
    breast_weight: float = 0.7,
) -> float:
    w = min(1.0, max(0.0, breast_weight))
    score = w * min(1.0, max(0.0, breast_exposed)) + (1.0 - w) * min(
        1.0, max(0.0, skin_ratio)
    )
    return min(1.0, max(0.0, float(score)))


class ExposureScorer:
    """NudeNet + MediaPipe(可选) + 兜底肤色阈值的暴露评分。"""

    def __init__(self, breast_weight: float = 0.7):
        self.breast_weight = breast_weight
        self._nudenet_detector: Any = None
        self._mediapipe_segmenter: Any = None

        try:
            nudenet = importlib.import_module("nudenet")
            nude_detector_cls = getattr(nudenet, "NudeDetector")
            self._nudenet_detector = nude_detector_cls()
        except Exception:
            self._nudenet_detector = None

        try:
            mp = importlib.import_module("mediapipe")
            self._mediapipe_segmenter = (
                mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0)
            )
        except Exception:
            self._mediapipe_segmenter = None

    def _nudenet_breast_exposed_score(self, roi_bgr: NDArray[np.generic]) -> float:
        detector = self._nudenet_detector
        if detector is None:
            return 0.0

        try:
            detections = detector.detect(roi_bgr)
        except Exception:
            return 0.0

        if not isinstance(detections, list):
            return 0.0

        max_score = 0.0
        for det in detections:
            if not isinstance(det, dict):
                continue
            klass = str(det.get("class", ""))
            if klass != "FEMALE_BREAST_EXPOSED":
                continue
            score = _num(det.get("score"), 0.0)
            if score > max_score:
                max_score = score

        return min(1.0, max(0.0, max_score))

    def _skin_ratio_fallback(self, roi_bgr: NDArray[np.generic]) -> float:
        roi_any = cast(Any, roi_bgr)
        hsv = cv2.cvtColor(roi_any, cv2.COLOR_BGR2HSV)
        lower = np.array([0, 30, 60], dtype=np.uint8)
        upper = np.array([25, 180, 255], dtype=np.uint8)
        skin_mask = cv2.inRange(hsv, lower, upper)

        total = skin_mask.size
        if total <= 0:
            return 0.0
        return float(np.count_nonzero(skin_mask)) / float(total)

    def _skin_ratio(self, roi_bgr: NDArray[np.generic]) -> float:
        segmenter = self._mediapipe_segmenter
        if segmenter is None:
            return self._skin_ratio_fallback(roi_bgr)

        try:
            roi_any = cast(Any, roi_bgr)
            rgb = cv2.cvtColor(roi_any, cv2.COLOR_BGR2RGB)
            result = segmenter.process(rgb)
            seg = getattr(result, "segmentation_mask", None)
            if seg is None:
                return self._skin_ratio_fallback(roi_bgr)

            person_mask = seg > 0.5
            person_count = int(np.count_nonzero(person_mask))
            if person_count <= 0:
                return 0.0

            hsv = cv2.cvtColor(roi_any, cv2.COLOR_BGR2HSV)
            lower = np.array([0, 30, 60], dtype=np.uint8)
            upper = np.array([25, 180, 255], dtype=np.uint8)
            skin_mask = cv2.inRange(hsv, lower, upper) > 0

            skin_person = np.logical_and(person_mask, skin_mask)
            return float(np.count_nonzero(skin_person)) / float(person_count)
        except Exception:
            return self._skin_ratio_fallback(roi_bgr)

    def score(
        self,
        image: NDArray[np.generic],
        detection: Mapping[str, object],
    ) -> dict[str, object]:
        x1, y1, x2, y2 = build_chest_roi(detection, image.shape)
        roi = image[y1:y2, x1:x2]

        if roi.size == 0:
            breast_exposed = 0.0
            skin_ratio = 0.0
        else:
            breast_exposed = self._nudenet_breast_exposed_score(roi)
            skin_ratio = self._skin_ratio(roi)

        exposure = compute_exposure_score(
            breast_exposed=breast_exposed,
            skin_ratio=skin_ratio,
            breast_weight=self.breast_weight,
        )

        return {
            "breast_exposed": float(breast_exposed),
            "skin_ratio": float(skin_ratio),
            "exposure": float(exposure),
            "chest_roi": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
        }
