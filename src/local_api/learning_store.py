"""学习样本存储（默认仅数值特征）。"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any


def _num(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def _int(value: object, default: int = 0) -> int:
    return int(value) if isinstance(value, (int, float)) else default


def _embedding(value: object, max_dim: int = 64) -> list[float]:
    if not isinstance(value, list):
        return []
    out: list[float] = []
    for item in value:
        if isinstance(item, (int, float)):
            out.append(float(item))
        if len(out) >= max_dim:
            break
    return out


def _label(value: object) -> str:
    s = str(value)
    if s in ("pos", "neg", "weak_neg"):
        return s
    return ""


def _level(value: object) -> int:
    if isinstance(value, (int, float)):
        lv = int(value)
        if -1 <= lv <= 4:
            return lv
    return -1


def _target(value: object) -> float:
    if isinstance(value, (int, float)):
        v = float(value)
        if 0.0 <= v <= 1.0:
            return v
    return -1.0


def _sample_type(value: object) -> str:
    s = str(value)
    if s in ("clean_pos", "edge_pos", "hard_neg", "neg_aux", "unknown"):
        return s
    return ""


def _bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    return default


def _edge_tags(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if isinstance(item, str) and item:
            out.append(item)
    return out


class LearningStore:
    def __init__(self, base_dir: Path, max_samples: int = 5000):
        self.base_dir = base_dir
        self.samples_file = self.base_dir / "learning_samples.jsonl"
        self.max_samples = max(1, int(max_samples))
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.samples_file.exists():
            return []

        rows: list[dict[str, Any]] = []
        with self.samples_file.open("r", encoding="utf-8") as f:
            for line in f:
                text = line.strip()
                if not text:
                    continue
                try:
                    row = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
        return rows

    def _write_rows(self, rows: list[dict[str, Any]]) -> None:
        with self.samples_file.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def add_sample(self, sample: dict[str, Any]) -> dict[str, Any]:
        label = str(sample.get("label", ""))
        if label not in ("pos", "weak_neg", "neg"):
            raise ValueError("label must be pos, weak_neg or neg")

        record: dict[str, Any] = {
            "url": str(sample.get("url", "")),
            "ts": _int(sample.get("ts"), 0),
            "label": label,
            "ratio": _num(sample.get("ratio"), 0.0),
            "exposure": _num(sample.get("exposure"), 0.0),
            "breast_exposed": _num(sample.get("breast_exposed"), 0.0),
            "skin_ratio": _num(sample.get("skin_ratio"), 0.0),
            "confidence": _num(sample.get("confidence"), 0.0),
            "roi_w": _int(sample.get("roi_w"), 0),
            "roi_h": _int(sample.get("roi_h"), 0),
            "blur_score": _num(sample.get("blur_score"), 0.0),
            "roi_completeness": _num(sample.get("roi_completeness"), 0.0),
            "occlusion_score": _num(sample.get("occlusion_score"), 0.0),
            "big_level": _level(sample.get("big_level")),
            "exposure_level": _level(sample.get("exposure_level")),
            "target": _target(sample.get("target")),
            "target_exposure": _target(sample.get("target_exposure")),
            "exposure_label": _label(sample.get("exposure_label")),
            "embedding": _embedding(sample.get("embedding"), 64),
            "event_id": str(sample.get("event_id", "")),
            "frame_ts": _int(sample.get("frame_ts"), 0),
            "sample_type": _sample_type(sample.get("sample_type")),
            "sample_weight": _num(sample.get("sample_weight"), 1.0),
            "edge_tags": _edge_tags(sample.get("edge_tags")),
            "quality_pass": _bool(sample.get("quality_pass"), True),
            "event_score": _num(sample.get("event_score"), 0.0),
        }

        rows = self._read_rows()
        rows.append(record)
        if len(rows) > self.max_samples:
            rows = rows[-self.max_samples :]
        self._write_rows(rows)
        return record

    def read_samples(self) -> list[dict[str, Any]]:
        return self._read_rows()

    def stats(self) -> dict[str, Any]:
        rows = self._read_rows()
        total = len(rows)
        pos = sum(1 for r in rows if r.get("label") == "pos")
        neg = sum(1 for r in rows if r.get("label") == "neg")
        weak_neg = sum(1 for r in rows if r.get("label") == "weak_neg")
        last_ts = max((_int(r.get("ts"), 0) for r in rows), default=0)
        big_levels = [
            _level(r.get("big_level")) for r in rows if _level(r.get("big_level")) >= 0
        ]
        exposure_levels = [
            _level(r.get("exposure_level"))
            for r in rows
            if _level(r.get("exposure_level")) >= 0
        ]
        avg_big_level = float(sum(big_levels) / len(big_levels)) if big_levels else 0.0
        avg_exposure_level = (
            float(sum(exposure_levels) / len(exposure_levels))
            if exposure_levels
            else 0.0
        )
        return {
            "total_samples": total,
            "samples_pos": pos,
            "samples_neg": neg,
            "samples_weak_neg": weak_neg,
            "last_sample_ts": last_ts,
            "avg_big_level": avg_big_level,
            "avg_exposure_level": avg_exposure_level,
        }

    def reset(self) -> None:
        self.samples_file.unlink(missing_ok=True)

    def export_zip_bytes(self) -> bytes:
        rows = self._read_rows()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            if self.samples_file.exists():
                zf.writestr(
                    "learning_samples.jsonl",
                    self.samples_file.read_text(encoding="utf-8"),
                )
            else:
                zf.writestr("learning_samples.jsonl", "")

            csv_buf = io.StringIO()
            writer = csv.DictWriter(
                csv_buf,
                fieldnames=[
                    "url",
                    "ts",
                    "label",
                    "ratio",
                    "exposure",
                    "breast_exposed",
                    "skin_ratio",
                    "confidence",
                    "roi_w",
                    "roi_h",
                    "blur_score",
                    "roi_completeness",
                    "occlusion_score",
                    "big_level",
                    "exposure_level",
                    "target",
                    "target_exposure",
                    "exposure_label",
                    "embedding_len",
                    "event_id",
                    "frame_ts",
                    "sample_type",
                    "sample_weight",
                    "edge_tags",
                    "quality_pass",
                    "event_score",
                ],
            )
            writer.writeheader()
            for row in rows:
                record = {k: row.get(k, "") for k in writer.fieldnames}
                emb = row.get("embedding")
                record["embedding_len"] = len(emb) if isinstance(emb, list) else 0
                writer.writerow(record)
            zf.writestr("learning_samples.csv", csv_buf.getvalue())
        return buffer.getvalue()
