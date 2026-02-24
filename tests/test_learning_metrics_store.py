"""学习指标存储测试。"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from src.local_api.learning_metrics_store import LearningMetricsStore


def test_add_event_and_stats(tmp_path: Path):
    store = LearningMetricsStore(base_dir=tmp_path, max_events=10)
    store.add_event(
        {
            "ts": 1,
            "source": "confirm",
            "label": "neg",
            "confirm_is_accurate": False,
            "predicted_like": True,
            "predicted_like_base": False,
            "learning_prob": 0.55,
            "learning_v2_mode": "shadow",
            "feedback_hint": "uncertain",
            "trained": True,
            "train_limited": False,
            "replay_used": 2,
            "big_level": 1,
            "exposure_level": 3,
        }
    )

    stats = store.stats()
    assert stats["total_events"] == 1
    assert stats["confirm_events"] == 1
    assert stats["overall_precision"] == 0.0
    assert stats["shadow_diff_confirms"] == 1
    assert stats["shadow_v2_win_rate"] == 0.0
    assert stats["avg_replay_used"] == 2.0
    assert stats["avg_big_level"] == 1.0
    assert stats["avg_exposure_level"] == 3.0


def test_prune_overflow(tmp_path: Path):
    store = LearningMetricsStore(base_dir=tmp_path, max_events=2)
    store.add_event({"ts": 1, "source": "confirm", "confirm_is_accurate": True})
    store.add_event({"ts": 2, "source": "confirm", "confirm_is_accurate": False})
    store.add_event({"ts": 3, "source": "confirm", "confirm_is_accurate": True})

    rows = store.read_events()
    assert len(rows) == 2
    assert rows[0]["ts"] == 2
    assert rows[1]["ts"] == 3


def test_export_zip(tmp_path: Path):
    store = LearningMetricsStore(base_dir=tmp_path, max_events=10)
    store.add_event({"ts": 1, "source": "confirm", "confirm_is_accurate": True})

    payload = store.export_zip_bytes()
    zf = zipfile.ZipFile(io.BytesIO(payload), "r")
    names = set(zf.namelist())
    assert "learning_metrics.jsonl" in names
    assert "learning_metrics_summary.json" in names
