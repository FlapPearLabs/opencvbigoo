"""反馈存储与导出测试"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from src.local_api.feedback_store import FeedbackStore


def test_feedback_store_image_cap(tmp_path: Path):
    store = FeedbackStore(base_dir=tmp_path, max_images=2)

    for i in range(3):
        store.add_feedback(
            url=f"https://www.douyin.com/video/{i}",
            label="both",
            ratio=0.6,
            exposure=0.7,
            confidence=0.8,
            save_roi=True,
            roi_jpeg_bytes=b"\xff\xd8\xff\xd9",
        )

    images = sorted((tmp_path / "images").glob("*.jpg"))
    assert len(images) == 2


def test_feedback_threshold_suggestion(tmp_path: Path):
    store = FeedbackStore(base_dir=tmp_path, max_images=5)

    store.add_feedback(
        url="u1",
        label="exposed",
        ratio=0.50,
        exposure=0.75,
        confidence=0.90,
        save_roi=False,
        roi_jpeg_bytes=None,
    )
    store.add_feedback(
        url="u2",
        label="both",
        ratio=0.64,
        exposure=0.82,
        confidence=0.88,
        save_roi=False,
        roi_jpeg_bytes=None,
    )
    store.add_feedback(
        url="u3",
        label="neither",
        ratio=0.38,
        exposure=0.12,
        confidence=0.70,
        save_roi=False,
        roi_jpeg_bytes=None,
    )

    suggestion = store.suggest_thresholds()
    assert 0.2 < suggestion["exposure_threshold"] < 0.9
    assert 0.3 < suggestion["near_large_threshold"] < 0.8


def test_feedback_export_zip_contains_metadata(tmp_path: Path):
    store = FeedbackStore(base_dir=tmp_path, max_images=5)
    store.add_feedback(
        url="u1",
        label="chest_big",
        ratio=0.66,
        exposure=0.20,
        confidence=0.91,
        save_roi=True,
        roi_jpeg_bytes=b"\xff\xd8\xff\xd9",
    )

    zip_bytes = store.export_zip_bytes()
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    names = set(zf.namelist())
    assert "metadata.jsonl" in names
    assert any(name.startswith("images/") for name in names)
