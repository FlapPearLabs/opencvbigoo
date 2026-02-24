"""个人偏好标尺校准（胸大/露出）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _clamp01(v: float) -> float:
    return min(1.0, max(0.0, float(v)))


def _float(v: object, default: float = 0.0) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    return default


def _int(v: object, default: int = 0) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    return default


def _target_from_level(level: int) -> float:
    lv = min(4, max(0, int(level)))
    return float(lv) / 4.0


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    if not xs:
        return _clamp01(x)
    if len(xs) == 1:
        return _clamp01(ys[0])

    if x <= xs[0]:
        return _clamp01(ys[0])
    if x >= xs[-1]:
        return _clamp01(ys[-1])

    for i in range(1, len(xs)):
        if x > xs[i]:
            continue
        x0, x1 = xs[i - 1], xs[i]
        y0, y1 = ys[i - 1], ys[i]
        if x1 <= x0:
            return _clamp01(y1)
        t = (x - x0) / (x1 - x0)
        return _clamp01(y0 + (y1 - y0) * t)
    return _clamp01(ys[-1])


def _quantile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return _clamp01(sorted_values[0])
    qq = _clamp01(q)
    pos = qq * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(len(sorted_values) - 1, lo + 1)
    if hi == lo:
        return _clamp01(sorted_values[lo])
    t = pos - lo
    return _clamp01(
        sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * float(t)
    )


class PreferenceCalibrator:
    def __init__(self, base_dir: Path, max_points_per_task: int = 5000):
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.data_file = self.base_dir / "preference_calibration.json"
        self.max_points_per_task = max(10, int(max_points_per_task))
        self.data: dict[str, list[dict[str, float | int]]] = {
            "big": [],
            "exposure": [],
        }
        self._cache: dict[str, tuple[list[float], list[float]]] = {}
        self._load()

    def _load(self) -> None:
        if not self.data_file.exists():
            return
        try:
            payload = json.loads(self.data_file.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        for task in ("big", "exposure"):
            rows = payload.get(task)
            if not isinstance(rows, list):
                continue
            clean: list[dict[str, float | int]] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                prob = _clamp01(_float(row.get("prob"), -1.0))
                level = _int(row.get("level"), -1)
                ts = _int(row.get("ts"), 0)
                if level < 0 or level > 4:
                    continue
                clean.append({"prob": prob, "level": level, "ts": ts})
            self.data[task] = clean[-self.max_points_per_task :]
        self._cache.clear()

    def _save(self) -> None:
        self.data_file.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _build_curve(self, task: str) -> tuple[list[float], list[float]]:
        rows = self.data.get(task, [])
        if not rows:
            return ([], [])

        pairs: list[tuple[float, float]] = []
        for r in rows:
            prob = _clamp01(_float(r.get("prob"), 0.0))
            level = _int(r.get("level"), 2)
            target = _target_from_level(level)
            pairs.append((prob, target))

        pairs.sort(key=lambda x: x[0])
        n = len(pairs)
        means = [p[1] for p in pairs]
        weights = [1.0 for _ in range(n)]
        starts = [i for i in range(n)]
        ends = [i for i in range(n)]

        i = 0
        while i < len(means) - 1:
            if means[i] <= means[i + 1]:
                i += 1
                continue
            w = weights[i] + weights[i + 1]
            m = (means[i] * weights[i] + means[i + 1] * weights[i + 1]) / w
            means[i] = m
            weights[i] = w
            ends[i] = ends[i + 1]
            del means[i + 1]
            del weights[i + 1]
            del starts[i + 1]
            del ends[i + 1]
            if i > 0:
                i -= 1

        fitted = [0.0 for _ in range(n)]
        for bi, m in enumerate(means):
            s = starts[bi]
            e = ends[bi]
            for j in range(s, e + 1):
                fitted[j] = m

        xs = [p[0] for p in pairs]
        ys = [_clamp01(y) for y in fitted]
        return (xs, ys)

    def _curve(self, task: str) -> tuple[list[float], list[float]]:
        if task not in self._cache:
            self._cache[task] = self._build_curve(task)
        return self._cache[task]

    def add_feedback(self, task: str, prob: float, level: int, ts: int) -> None:
        if task not in ("big", "exposure"):
            return
        if level < 0 or level > 4:
            return
        row = {
            "prob": _clamp01(prob),
            "level": int(level),
            "ts": max(0, int(ts)),
        }
        rows = self.data.get(task, [])
        rows.append(row)
        if len(rows) > self.max_points_per_task:
            rows = rows[-self.max_points_per_task :]
        self.data[task] = rows
        self._cache.pop(task, None)
        self._save()

    def calibrate(self, task: str, raw_prob: float) -> float:
        p = _clamp01(raw_prob)
        if task not in ("big", "exposure"):
            return p
        xs, ys = self._curve(task)
        if not xs:
            return p
        return _interp(xs, ys, p)

    def stats(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for task in ("big", "exposure"):
            rows = self.data.get(task, [])
            count = len(rows)
            if count == 0:
                out[task] = {
                    "count": 0,
                    "avg_level": 0.0,
                }
                continue
            levels = [_int(r.get("level"), 0) for r in rows]
            out[task] = {
                "count": count,
                "avg_level": float(sum(levels) / len(levels)),
            }
        return out

    def suggest_thresholds(self) -> dict[str, Any]:
        def _task_suggestion(
            task: str, default_override: float = 0.9
        ) -> dict[str, Any]:
            rows = self.data.get(task, [])
            count = len(rows)
            if count == 0:
                return {
                    "ready": False,
                    "count": 0,
                    "pos_points": 0,
                    "neg_points": 0,
                    "recommended_override_prob": default_override,
                    "recommended_uncertain_low": 0.4,
                    "recommended_uncertain_high": 0.6,
                }

            pos_probs: list[float] = []
            neg_probs: list[float] = []
            for row in rows:
                prob = _clamp01(_float(row.get("prob"), 0.0))
                level = _int(row.get("level"), -1)
                if level >= 3:
                    pos_probs.append(prob)
                elif level <= 1:
                    neg_probs.append(prob)

            pos_probs.sort()
            neg_probs.sort()

            pos_anchor = _quantile(pos_probs, 0.25) if pos_probs else default_override
            neg_anchor = _quantile(neg_probs, 0.75) if neg_probs else default_override

            if pos_probs and neg_probs:
                override = (pos_anchor + neg_anchor) * 0.5
            elif pos_probs:
                override = pos_anchor
            elif neg_probs:
                override = max(0.5, neg_anchor)
            else:
                override = default_override

            override = max(0.5, min(0.99, _clamp01(override)))

            if count < 40:
                half_band = 0.12
            elif count < 120:
                half_band = 0.1
            else:
                half_band = 0.08

            low = _clamp01(override - half_band)
            high = _clamp01(override + half_band)
            if low > high:
                low, high = high, low

            ready = count >= 12 and len(pos_probs) >= 3 and len(neg_probs) >= 3
            return {
                "ready": ready,
                "count": count,
                "pos_points": len(pos_probs),
                "neg_points": len(neg_probs),
                "recommended_override_prob": override,
                "recommended_uncertain_low": low,
                "recommended_uncertain_high": high,
            }

        return {
            "big": _task_suggestion("big"),
            "exposure": _task_suggestion("exposure"),
        }

    def reset(self) -> None:
        self.data = {"big": [], "exposure": []}
        self._cache.clear()
        self._save()
