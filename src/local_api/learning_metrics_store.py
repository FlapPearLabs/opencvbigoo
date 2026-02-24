"""学习闭环指标存储。"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any


def _bool_or_none(v: object) -> bool | None:
    if isinstance(v, bool):
        return v
    return None


def _float_or_none(v: object) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _int(v: object, default: int = 0) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    return default


def _level(v: object) -> int:
    if isinstance(v, (int, float)):
        lv = int(v)
        if 0 <= lv <= 4:
            return lv
    return -1


class LearningMetricsStore:
    def __init__(self, base_dir: Path, max_events: int = 10000):
        self.base_dir = base_dir
        self.events_file = self.base_dir / "learning_metrics.jsonl"
        self.max_events = max(1, int(max_events))
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.events_file.exists():
            return []
        rows: list[dict[str, Any]] = []
        with self.events_file.open("r", encoding="utf-8") as f:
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
        with self.events_file.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def add_event(self, event: dict[str, Any]) -> dict[str, Any]:
        row = {
            "ts": _int(event.get("ts"), 0),
            "source": str(event.get("source", "")),
            "label": str(event.get("label", "")),
            "confirm_is_accurate": _bool_or_none(event.get("confirm_is_accurate")),
            "predicted_like": _bool_or_none(event.get("predicted_like")),
            "predicted_like_base": _bool_or_none(event.get("predicted_like_base")),
            "predicted_exposure_like": _bool_or_none(
                event.get("predicted_exposure_like")
            ),
            "predicted_exposure_like_base": _bool_or_none(
                event.get("predicted_exposure_like_base")
            ),
            "big_level": _level(event.get("big_level")),
            "exposure_level": _level(event.get("exposure_level")),
            "learning_prob": _float_or_none(event.get("learning_prob")),
            "learning_prob_exposure": _float_or_none(
                event.get("learning_prob_exposure")
            ),
            "learning_v2_mode": str(event.get("learning_v2_mode", "")),
            "feedback_hint": str(event.get("feedback_hint", "")),
            "trained": bool(event.get("trained", False)),
            "train_limited": bool(event.get("train_limited", False)),
            "train_reason": str(event.get("train_reason", "")),
            "replay_used": _int(event.get("replay_used"), 0),
            # Phase C: 边缘掌握+1 评分器 - 新增字段
            "sample_type": str(event.get("sample_type", "")),
            "sample_weight": _float_or_none(event.get("sample_weight")),
            "edge_tags": event.get("edge_tags", [])
            if isinstance(event.get("edge_tags"), list)
            else [],
        }
        rows = self._read_rows()
        rows.append(row)
        if len(rows) > self.max_events:
            rows = rows[-self.max_events :]
        self._write_rows(rows)
        return row

    def read_events(self) -> list[dict[str, Any]]:
        return self._read_rows()

    def stats(self) -> dict[str, Any]:
        rows = self._read_rows()
        total = len(rows)
        confirm_rows = [r for r in rows if r.get("source") == "confirm"]

        def _precision(items: list[dict[str, Any]]) -> float:
            valid = [x for x in items if isinstance(x.get("confirm_is_accurate"), bool)]
            if not valid:
                return 0.0
            correct = sum(1 for x in valid if x.get("confirm_is_accurate") is True)
            return float(correct / len(valid))

        override_rows = [
            r for r in confirm_rows if r.get("feedback_hint") == "override"
        ]
        uncertain_rows = [
            r for r in confirm_rows if r.get("feedback_hint") == "uncertain"
        ]
        shadow_diff_rows = [
            r
            for r in confirm_rows
            if isinstance(r.get("predicted_like"), bool)
            and isinstance(r.get("predicted_like_base"), bool)
            and r.get("predicted_like") != r.get("predicted_like_base")
        ]
        replay_values = [
            _int(r.get("replay_used"), 0)
            for r in rows
            if _int(r.get("replay_used"), 0) > 0
        ]
        avg_replay = (
            float(sum(replay_values) / len(replay_values)) if replay_values else 0.0
        )

        big_levels = [_level(r.get("big_level")) for r in confirm_rows]
        big_levels = [x for x in big_levels if x >= 0]
        avg_big_level = float(sum(big_levels) / len(big_levels)) if big_levels else 0.0

        exposure_levels = [_level(r.get("exposure_level")) for r in confirm_rows]
        exposure_levels = [x for x in exposure_levels if x >= 0]
        avg_exposure_level = (
            float(sum(exposure_levels) / len(exposure_levels))
            if exposure_levels
            else 0.0
        )

        # Phase C: 边缘掌握+1 评分器
        # 计算每类边缘样本的数量和精度
        edge_types = ["blur", "occlusion", "partial", "low_exposure"]
        edge_min_samples = 5
        edge_promote_precision = 0.75
        edge_mastery = {}

        for edge_type in edge_types:
            # 统计该边缘类型的样本
            edge_rows = [
                r for r in confirm_rows if edge_type in (r.get("edge_tags") or [])
            ]
            edge_count = len(edge_rows)

            # 计算该边缘类型的精度
            edge_precision = _precision(edge_rows) if edge_rows else 0.0

            # 计算 mastery level (0-4)
            ready = edge_count >= edge_min_samples
            promotable = ready and edge_precision >= edge_promote_precision
            confidence = min(1.0, float(edge_count) / float(edge_min_samples * 4))
            if ready:
                mastery = edge_precision * 4.0
            else:
                mastery = -1.0

            edge_mastery[edge_type] = {
                "count": edge_count,
                "precision": edge_precision,
                "mastery": mastery,
                "ready": ready,
                "promotable": promotable,
                "confidence": confidence,
            }

        # 统计样本类型分布
        sample_type_counts = {
            "clean_pos": 0,
            "edge_pos": 0,
            "hard_neg": 0,
            "neg_aux": 0,
            "unknown": 0,
        }
        for r in rows:
            st = str(r.get("sample_type", ""))
            if st in sample_type_counts:
                sample_type_counts[st] += 1

        return {
            "total_events": total,
            "confirm_events": len(confirm_rows),
            "overall_precision": _precision(confirm_rows),
            "override_precision": _precision(override_rows),
            "uncertain_precision": _precision(uncertain_rows),
            "shadow_diff_confirms": len(shadow_diff_rows),
            "shadow_v2_win_rate": _precision(shadow_diff_rows),
            "avg_replay_used": avg_replay,
            "avg_big_level": avg_big_level,
            "avg_exposure_level": avg_exposure_level,
            "train_limited_events": sum(
                1 for r in rows if r.get("train_limited") is True
            ),
            "last_event_ts": max((_int(r.get("ts"), 0) for r in rows), default=0),
            # Phase C: 边缘掌握+1
            "edge_mastery": edge_mastery,
            "sample_type_counts": sample_type_counts,
        }

    def reset(self) -> None:
        self.events_file.unlink(missing_ok=True)

    def export_zip_bytes(self) -> bytes:
        rows = self._read_rows()
        summary = self.stats()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            if self.events_file.exists():
                zf.writestr(
                    "learning_metrics.jsonl",
                    self.events_file.read_text(encoding="utf-8"),
                )
            else:
                zf.writestr("learning_metrics.jsonl", "")
            zf.writestr(
                "learning_metrics_summary.json",
                json.dumps(summary, ensure_ascii=False, indent=2),
            )
            zf.writestr(
                "learning_metrics_recent.json",
                json.dumps(rows[-200:], ensure_ascii=False, indent=2),
            )
        return buf.getvalue()


class LearningAuditStore:
    def __init__(self, base_dir: Path, max_events: int = 5000):
        self.base_dir = base_dir
        self.events_file = self.base_dir / "learning_audit.jsonl"
        self.max_events = max(1, int(max_events))
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _read_rows(self) -> list[dict[str, Any]]:
        if not self.events_file.exists():
            return []
        rows: list[dict[str, Any]] = []
        with self.events_file.open("r", encoding="utf-8") as f:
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
        with self.events_file.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def add_event(self, event: dict[str, Any]) -> dict[str, Any]:
        row = {
            "ts": _int(event.get("ts"), 0),
            "action": str(event.get("action", "")),
            "source": str(event.get("source", "api")),
            "detail": event.get("detail", {}),
        }
        rows = self._read_rows()
        rows.append(row)
        if len(rows) > self.max_events:
            rows = rows[-self.max_events :]
        self._write_rows(rows)
        return row

    def read_events(self) -> list[dict[str, Any]]:
        return self._read_rows()

    def stats(self) -> dict[str, Any]:
        rows = self._read_rows()
        by_action: dict[str, int] = {}
        for row in rows:
            action = str(row.get("action", ""))
            if not action:
                continue
            by_action[action] = by_action.get(action, 0) + 1
        return {
            "total_events": len(rows),
            "last_event_ts": max((_int(r.get("ts"), 0) for r in rows), default=0),
            "by_action": by_action,
        }

    def reset(self) -> None:
        self.events_file.unlink(missing_ok=True)

    def export_zip_bytes(self) -> bytes:
        rows = self._read_rows()
        summary = self.stats()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            if self.events_file.exists():
                zf.writestr(
                    "learning_audit.jsonl",
                    self.events_file.read_text(encoding="utf-8"),
                )
            else:
                zf.writestr("learning_audit.jsonl", "")
            zf.writestr(
                "learning_audit_summary.json",
                json.dumps(summary, ensure_ascii=False, indent=2),
            )
            zf.writestr(
                "learning_audit_recent.json",
                json.dumps(rows[-200:], ensure_ascii=False, indent=2),
            )
        return buf.getvalue()
