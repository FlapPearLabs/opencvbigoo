"""轻量 ROI embedding 提取（GPU 优先，CPU 回退）。"""

from __future__ import annotations

import math
from typing import Any, cast

import cv2
import numpy as np
from numpy.typing import NDArray


def _int(v: object, default: int = 0) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    return default


class ROIEmbeddingExtractor:
    def __init__(self, device: str, embedding_dim: int = 16):
        self.device = str(device)
        self.embedding_dim = max(4, min(256, int(embedding_dim)))
        self._torch = None
        self._f = None
        self._torch_device = None

        try:
            import torch  # type: ignore
            import torch.nn.functional as f  # type: ignore

            self._torch = torch
            self._f = f
            if self.device.startswith("cuda") and bool(torch.cuda.is_available()):
                self._torch_device = torch.device(self.device)
            else:
                self._torch_device = torch.device("cpu")
        except Exception:
            self._torch = None
            self._f = None
            self._torch_device = None

    def _crop_roi(
        self,
        image: NDArray[np.generic],
        chest_roi: dict[str, int] | None,
    ) -> NDArray[np.generic] | None:
        if chest_roi is None:
            return None
        h, w = image.shape[:2]
        x1 = max(0, min(_int(chest_roi.get("x1"), 0), w))
        y1 = max(0, min(_int(chest_roi.get("y1"), 0), h))
        x2 = max(0, min(_int(chest_roi.get("x2"), 0), w))
        y2 = max(0, min(_int(chest_roi.get("y2"), 0), h))
        if x2 <= x1 or y2 <= y1:
            return None

        roi = image[y1:y2, x1:x2]
        if roi.size <= 0:
            return None
        return roi

    def _extract_numpy(self, roi: NDArray[np.generic]) -> list[float]:
        roi_any = cast(Any, roi)
        gray = cv2.cvtColor(roi_any, cv2.COLOR_BGR2GRAY)
        gray_f = gray.astype(np.float32) / 255.0

        side = int(math.ceil(math.sqrt(self.embedding_dim)))
        resized = cv2.resize(gray_f, (side, side), interpolation=cv2.INTER_LINEAR)
        vec = resized.reshape(-1).tolist()

        if len(vec) >= self.embedding_dim:
            return [float(x) for x in vec[: self.embedding_dim]]
        padded = vec + [0.0 for _ in range(self.embedding_dim - len(vec))]
        return [float(x) for x in padded]

    def _extract_torch(self, roi: NDArray[np.generic]) -> list[float]:
        torch = self._torch
        f = self._f
        device = self._torch_device
        if torch is None or f is None or device is None:
            return self._extract_numpy(roi)

        roi_any = cast(Any, roi)
        gray = cv2.cvtColor(roi_any, cv2.COLOR_BGR2GRAY)
        gray_f = gray.astype(np.float32) / 255.0
        side = int(math.ceil(math.sqrt(self.embedding_dim)))

        t = torch.from_numpy(gray_f).to(device=device, dtype=torch.float32)
        t = t.unsqueeze(0).unsqueeze(0)
        t2 = f.interpolate(t, size=(side, side), mode="bilinear", align_corners=False)
        vec = t2.reshape(-1).detach().cpu().numpy().astype(np.float32).tolist()

        if len(vec) >= self.embedding_dim:
            return [float(x) for x in vec[: self.embedding_dim]]
        padded = vec + [0.0 for _ in range(self.embedding_dim - len(vec))]
        return [float(x) for x in padded]

    def extract(
        self,
        image: NDArray[np.generic],
        chest_roi: dict[str, int] | None,
    ) -> list[float]:
        roi = self._crop_roi(image, chest_roi)
        if roi is None:
            return [0.0 for _ in range(self.embedding_dim)]

        if self._torch is not None:
            return self._extract_torch(roi)
        return self._extract_numpy(roi)

    def info(self) -> dict[str, Any]:
        backend = "torch" if self._torch is not None else "numpy"
        return {
            "embedding_dim": self.embedding_dim,
            "backend": backend,
            "device": str(self._torch_device)
            if self._torch_device is not None
            else "cpu",
        }
