"""学习模型（阶段1：数值特征在线学习，无额外三方依赖）。"""

from __future__ import annotations

import json
import math
import pickle
import time
from pathlib import Path
from typing import Any


def _num(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


class LearningModel:
    FEATURE_NAMES = [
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
    ]

    def __init__(
        self,
        base_dir: Path,
        min_pos_samples: int = 20,
        override_prob: float = 0.9,
        weak_neg_weight: float = 0.1,
        max_snapshots: int = 5,
        lr: float = 0.1,
        embedding_dim: int = 0,
    ):
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.model_file = self.base_dir / "model.pkl"
        self.meta_file = self.base_dir / "model_meta.json"
        self.snapshots_dir = self.base_dir / "snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

        self.min_pos_samples = max(1, int(min_pos_samples))
        self.override_prob = min(0.99, max(0.5, float(override_prob)))
        self.weak_neg_weight = min(1.0, max(0.01, float(weak_neg_weight)))
        self.max_snapshots = max(1, int(max_snapshots))
        self.lr = min(1.0, max(0.001, float(lr)))
        self.embedding_dim = max(0, min(128, int(embedding_dim)))

        self.weights = [
            0.0 for _ in range(len(self.FEATURE_NAMES) + self.embedding_dim)
        ]
        self.bias = 0.0
        self.trained = False
        self.meta: dict[str, Any] = {
            "model_version": "",
            "pos_samples": 0,
            "neg_samples": 0,
            "weak_neg_samples": 0,
            "total_samples": 0,
            "override_prob": self.override_prob,
            "min_pos_samples": self.min_pos_samples,
            "embedding_dim": self.embedding_dim,
        }
        self._load()

    def _load(self) -> None:
        if self.meta_file.exists():
            try:
                self.meta.update(json.loads(self.meta_file.read_text(encoding="utf-8")))
            except Exception:
                pass
        if self.model_file.exists():
            try:
                with self.model_file.open("rb") as f:
                    payload = pickle.load(f)
                if isinstance(payload, dict):
                    ws = payload.get("weights")
                    b = payload.get("bias")
                    t = payload.get("trained")
                    if isinstance(ws, list) and len(ws) == len(self.weights):
                        self.weights = [float(_num(v, 0.0)) for v in ws]
                        self.bias = float(_num(b, 0.0))
                        self.trained = bool(t)
            except Exception:
                pass

    def _save(self) -> None:
        with self.model_file.open("wb") as f:
            pickle.dump(
                {
                    "weights": self.weights,
                    "bias": self.bias,
                    "trained": self.trained,
                },
                f,
            )
        self.meta_file.write_text(
            json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _snapshot(self) -> None:
        ver = str(self.meta.get("model_version", ""))
        if not ver:
            return

        snap_model = self.snapshots_dir / f"{ver}.pkl"
        snap_meta = self.snapshots_dir / f"{ver}.json"
        with snap_model.open("wb") as f:
            pickle.dump(
                {
                    "weights": self.weights,
                    "bias": self.bias,
                    "trained": self.trained,
                },
                f,
            )
        snap_meta.write_text(
            json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        all_pkls = sorted(
            self.snapshots_dir.glob("*.pkl"), key=lambda p: int(p.stem) if p.stem.isdecimal() else 0
        )
        while len(all_pkls) > self.max_snapshots:
            old = all_pkls.pop(0)
            old_meta = old.with_suffix(".json")
            old.unlink(missing_ok=True)
            old_meta.unlink(missing_ok=True)

    def _to_x(self, row: dict[str, Any]) -> list[float]:
        x = [float(_num(row.get(name), 0.0)) for name in self.FEATURE_NAMES]
        # 轻量归一化，避免 roi 尺寸压制其他特征
        x[self.FEATURE_NAMES.index("roi_w")] = (
            x[self.FEATURE_NAMES.index("roi_w")] / 300.0
        )
        x[self.FEATURE_NAMES.index("roi_h")] = (
            x[self.FEATURE_NAMES.index("roi_h")] / 300.0
        )

        if self.embedding_dim > 0:
            emb: list[float] = []
            raw = row.get("embedding")
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, (int, float)):
                        emb.append(float(item))
                    if len(emb) >= self.embedding_dim:
                        break
            if len(emb) < self.embedding_dim:
                emb.extend([0.0 for _ in range(self.embedding_dim - len(emb))])
            x.extend(emb)

        return x

    def _predict_from_x(self, x: list[float]) -> float:
        z = self.bias
        for i, v in enumerate(x):
            z += self.weights[i] * v
        return _sigmoid(z)

    def train_incremental(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        if not samples:
            return self.status()

        pos_inc = 0
        neg_inc = 0
        weak_inc = 0
        used = 0

        for s in samples:
            label = str(s.get("label", ""))
            target = _num(s.get("target"), -1.0)
            has_target = 0.0 <= target <= 1.0
            if label not in ("pos", "weak_neg", "neg") and not has_target:
                continue
            x = self._to_x(s)
            y = target if has_target else (1.0 if label == "pos" else 0.0)

            # Phase A: 支持 sample_weight 权重
            # 优先使用样本自带的 sample_weight，其次使用弱负样本权重
            sample_weight = _num(s.get("sample_weight"), 1.0)
            if has_target:
                weight = sample_weight
            elif label == "weak_neg":
                weight = max(self.weak_neg_weight, sample_weight)
            else:
                weight = sample_weight

            pred = self._predict_from_x(x)
            err = (y - pred) * weight

            for i, xi in enumerate(x):
                self.weights[i] += self.lr * err * xi
            self.bias += self.lr * err

            if has_target:
                if y >= 0.67:
                    pos_inc += 1
                elif y <= 0.33:
                    neg_inc += 1
                else:
                    weak_inc += 1
            else:
                if label == "pos":
                    pos_inc += 1
                elif label == "neg":
                    neg_inc += 1
                else:
                    weak_inc += 1
            used += 1

        if used == 0:
            return self.status()

        self.trained = True
        self.meta["pos_samples"] = int(self.meta.get("pos_samples", 0)) + pos_inc
        self.meta["neg_samples"] = int(self.meta.get("neg_samples", 0)) + neg_inc
        self.meta["weak_neg_samples"] = (
            int(self.meta.get("weak_neg_samples", 0)) + weak_inc
        )
        self.meta["total_samples"] = int(self.meta.get("total_samples", 0)) + used
        # 版本在磁盘上是十进制字符串。回滚后保留的快照也不能覆盖。
        last = max((int(p.stem) for p in self.snapshots_dir.glob("*.pkl") if p.stem.isdecimal()), default=0)
        current = str(self.meta.get("model_version", ""))
        if current.isdecimal():
            last = max(last, int(current))
        self.meta["model_version"] = str(max(int(time.time() * 1000), last + 1))
        self.meta["override_prob"] = self.override_prob
        self.meta["min_pos_samples"] = self.min_pos_samples
        self.meta["embedding_dim"] = self.embedding_dim

        self._save()
        self._snapshot()
        return self.status()

    def predict_proba(self, features: dict[str, Any]) -> float:
        if not self.trained:
            return 0.0
        x = self._to_x(features)
        return float(self._predict_from_x(x))

    def status(self) -> dict[str, Any]:
        pos = int(self.meta.get("pos_samples", 0))
        return {
            "active": self.trained and pos >= self.min_pos_samples,
            "model_version": str(self.meta.get("model_version", "")),
            "pos_samples": pos,
            "neg_samples": int(self.meta.get("neg_samples", 0)),
            "weak_neg_samples": int(self.meta.get("weak_neg_samples", 0)),
            "total_samples": int(self.meta.get("total_samples", 0)),
            "override_prob": self.override_prob,
            "min_pos_samples": self.min_pos_samples,
            "embedding_dim": self.embedding_dim,
        }

    def rollback(self) -> bool:
        cur = str(self.meta.get("model_version", ""))
        pkls = sorted(self.snapshots_dir.glob("*.pkl"), key=lambda p: int(p.stem) if p.stem.isdecimal() else 0)
        if len(pkls) < 2:
            return False

        versions = [p.stem for p in pkls]
        if cur in versions:
            idx = versions.index(cur)
            if idx == 0:
                return False
            target = pkls[idx - 1]
        else:
            target = pkls[-1]

        try:
            with target.open("rb") as f:
                payload = pickle.load(f)
            ws = payload.get("weights") if isinstance(payload, dict) else None
            if not isinstance(ws, list) or len(ws) != len(self.weights):
                return False
            self.weights = [float(_num(v, 0.0)) for v in ws]
            self.bias = float(_num(payload.get("bias"), 0.0))
            self.trained = bool(payload.get("trained", True))
        except Exception:
            return False

        meta_file = target.with_suffix(".json")
        if meta_file.exists():
            try:
                self.meta.update(json.loads(meta_file.read_text(encoding="utf-8")))
            except Exception:
                self.meta["model_version"] = target.stem
        else:
            self.meta["model_version"] = target.stem
        self._save()
        return True

    def reset(self) -> None:
        self.weights = [
            0.0 for _ in range(len(self.FEATURE_NAMES) + self.embedding_dim)
        ]
        self.bias = 0.0
        self.trained = False
        self.meta = {
            "model_version": "",
            "pos_samples": 0,
            "neg_samples": 0,
            "weak_neg_samples": 0,
            "total_samples": 0,
            "override_prob": self.override_prob,
            "min_pos_samples": self.min_pos_samples,
            "embedding_dim": self.embedding_dim,
        }
        self.model_file.unlink(missing_ok=True)
        self.meta_file.write_text(
            json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
