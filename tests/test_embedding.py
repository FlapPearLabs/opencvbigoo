"""ROI embedding 提取测试。"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from src.local_api.embedding import ROIEmbeddingExtractor


def _dummy_image() -> NDArray[np.uint8]:
    img = np.zeros((64, 64, 3), dtype=np.uint8)
    img[16:48, 16:48, :] = 255
    return img


def test_embedding_dim_and_range_cpu():
    ext = ROIEmbeddingExtractor(device="cpu", embedding_dim=16)
    emb = ext.extract(_dummy_image(), {"x1": 16, "y1": 16, "x2": 48, "y2": 48})

    assert len(emb) == 16
    assert all(isinstance(x, float) for x in emb)
    assert all(0.0 <= x <= 1.0 for x in emb)


def test_embedding_invalid_roi_returns_zero_vector():
    ext = ROIEmbeddingExtractor(device="cpu", embedding_dim=12)
    emb = ext.extract(_dummy_image(), {"x1": 10, "y1": 10, "x2": 10, "y2": 10})

    assert len(emb) == 12
    assert sum(emb) == 0.0
