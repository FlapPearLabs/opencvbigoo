"""反馈数据存储、阈值建议与导出。"""

from __future__ import annotations

import csv
import io
import json
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import numpy as np


def _num(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


class FeedbackStore:
    def __init__(self, base_dir: Path, max_images: int = 200):
        self.base_dir = base_dir
        self.images_dir = self.base_dir / "images"
        self.meta_file = self.base_dir / "metadata.jsonl"
        self.max_images = max(1, int(max_images))

        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _append_meta(self, record: dict[str, Any]) -> None:
        with self.meta_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _prune_images(self) -> None:
        images = sorted(self.images_dir.glob("*.jpg"), key=lambda p: p.stat().st_mtime)
        overflow = len(images) - self.max_images
        if overflow <= 0:
            return
        for p in images[:overflow]:
            p.unlink(missing_ok=True)

    def _read_records(self) -> list[dict[str, Any]]:
        if not self.meta_file.exists():
            return []

        rows: list[dict[str, Any]] = []
        with self.meta_file.open("r", encoding="utf-8") as f:
            for line in f:
                text = line.strip()
                if not text:
                    continue
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
        return rows

    def add_feedback(
        self,
        url: str,
        label: str,
        ratio: float,
        exposure: float,
        confidence: float,
        save_roi: bool,
        roi_jpeg_bytes: bytes | None,
    ) -> dict[str, Any]:
        record_id = f"{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        roi_path = None

        if save_roi and roi_jpeg_bytes:
            path = self.images_dir / f"{record_id}.jpg"
            path.write_bytes(roi_jpeg_bytes)
            roi_path = str(path.name)
            self._prune_images()

        record: dict[str, Any] = {
            "id": record_id,
            "ts": int(time.time() * 1000),
            "url": url,
            "label": label,
            "ratio": float(ratio),
            "exposure": float(exposure),
            "confidence": float(confidence),
            "roi_path": roi_path,
        }
        self._append_meta(record)
        return record

    def suggest_thresholds(self) -> dict[str, float | int]:
        records = self._read_records()
        if not records:
            return {
                "near_large_threshold": 0.55,
                "exposure_threshold": 0.35,
                "sample_count": 0,
            }

        ratio_pos = [
            _num(r.get("ratio"), 0.0)
            for r in records
            if r.get("label") in ("chest_big", "both")
        ]
        exposure_pos = [
            _num(r.get("exposure"), 0.0)
            for r in records
            if r.get("label") in ("exposed", "both")
        ]

        near_large = (
            float(np.percentile(np.array(ratio_pos, dtype=float), 30))
            if ratio_pos
            else 0.55
        )
        exposure_th = (
            float(np.percentile(np.array(exposure_pos, dtype=float), 30))
            if exposure_pos
            else 0.35
        )

        near_large = min(0.9, max(0.2, near_large))
        exposure_th = min(0.95, max(0.05, exposure_th))

        return {
            "near_large_threshold": near_large,
            "exposure_threshold": exposure_th,
            "sample_count": len(records),
        }

    def export_zip_bytes(self) -> bytes:
        records = self._read_records()
        buffer = io.BytesIO()

        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            if self.meta_file.exists():
                zf.writestr(
                    "metadata.jsonl", self.meta_file.read_text(encoding="utf-8")
                )
            else:
                zf.writestr("metadata.jsonl", "")

            csv_buf = io.StringIO()
            writer = csv.DictWriter(
                csv_buf,
                fieldnames=[
                    "id",
                    "ts",
                    "url",
                    "label",
                    "ratio",
                    "exposure",
                    "confidence",
                    "roi_path",
                ],
            )
            writer.writeheader()
            for row in records:
                writer.writerow(
                    {
                        "id": row.get("id", ""),
                        "ts": row.get("ts", ""),
                        "url": row.get("url", ""),
                        "label": row.get("label", ""),
                        "ratio": row.get("ratio", ""),
                        "exposure": row.get("exposure", ""),
                        "confidence": row.get("confidence", ""),
                        "roi_path": row.get("roi_path", ""),
                    }
                )
            zf.writestr("labels.csv", csv_buf.getvalue())

            for img in self.images_dir.glob("*.jpg"):
                zf.write(img, arcname=f"images/{img.name}")

        return buffer.getvalue()

    def cleanup_runtime(self) -> None:
        """运行时清理（当前仅收敛图片数量）。"""
        self._prune_images()
