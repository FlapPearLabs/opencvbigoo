"""胸部暴露评分模块。"""

from __future__ import annotations

import os
from pathlib import Path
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
    """OpenCV 在整帧上执行 NudeNet 3.4.2，只接受匹配区域的结果。"""

    def __init__(self, breast_weight: float = 0.7):
        self.breast_weight = breast_weight
        path = Path(__file__).resolve().parents[2] / "data/models/nudenet-3.4.2/320n.onnx"
        self.net = None
        if os.environ.get("BIGO_AUX") != "0" and path.is_file():
            self.net = cv2.dnn.readNetFromONNX(str(path))
        self.mode = "NudeNet 320n" if self.net is not None else "skin"
        self.maximum = 1.0 if self.net is not None else round(1.0 - breast_weight, 4)

    @staticmethod
    def match_aux(regions, roi):
        left, top, right, bottom = roi
        scores = {3: 0.0, 16: 0.0}
        for x1, y1, x2, y2, confidence, cls in regions:
            area = (x2-x1)*(y2-y1)
            if area <= 0 or not (left <= (x1+x2)/2 <= right and top <= (y1+y2)/2 <= bottom):
                continue
            overlap = max(0, min(right,x2)-max(left,x1)) * max(0, min(bottom,y2)-max(top,y1))
            if overlap >= 0.5 * area:
                scores[cls] = max(scores[cls], float(confidence))
        return scores[3], scores[16]

    def _aux(self, image, roi):
        if self.net is None:
            return 0.0, 0.0
        # 3.4.2 的 ndarray 路径使用右下补边和 BGR 排列。3 / 16 分别对应露出与覆盖。
        height, width = image.shape[:2]
        side = max(width,height)
        padded = cv2.copyMakeBorder(image,0,side-height,0,side-width,cv2.BORDER_CONSTANT)
        self.net.setInput(cv2.dnn.blobFromImage(padded,1/255.,(320,320),swapRB=False))
        pred = self.net.forward()[0].T
        labels = pred[:,4:].argmax(axis=1)
        regions = []
        for row, cls in zip(pred, labels):
            if cls not in (3,16) or row[4+cls] < .25:
                continue
            x,y,w,h = row[:4] * (side/320.)
            regions.append((x-w/2,y-h/2,x+w/2,y+h/2,row[4+cls],int(cls)))
        return self.match_aux(regions, roi)

    def score(self, image: NDArray[np.generic], detection: Mapping[str, object]) -> dict[str, object]:
        roi = build_chest_roi(detection, image.shape)
        x1,y1,x2,y2 = roi
        crop = image[y1:y2,x1:x2]
        exposed = covered = skin = 0.0
        if crop.size:
            hsv = cv2.cvtColor(cast(Any,crop),cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv,(0,30,60),(25,180,255))
            skin = float(np.count_nonzero(mask) / mask.size)
            exposed, covered = self._aux(image,roi)
        # 冲突时以占优类别为准；覆盖结果降低衣物颜色造成的误报。
        evidence = exposed if exposed > covered else 0.0
        return {
            "exposure":compute_exposure_score(evidence,skin*(1-covered),self.breast_weight),
            "breast_exposed":exposed, "breast_covered":covered, "skin_ratio":skin,
            "chest_roi":{"x1":x1,"y1":y1,"x2":x2,"y2":y2},
        }
