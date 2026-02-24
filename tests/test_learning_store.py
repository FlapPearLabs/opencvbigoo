"""学习样本存储测试"""

from __future__ import annotations

from pathlib import Path

from src.local_api.learning_store import LearningStore


def _sample(url: str, label: str, ts: int) -> dict[str, object]:
    return {
        "url": url,
        "ts": ts,
        "label": label,
        "ratio": 0.7 if label == "pos" else 0.2,
        "exposure": 0.6 if label == "pos" else 0.1,
        "breast_exposed": 0.8 if label == "pos" else 0.05,
        "skin_ratio": 0.4 if label == "pos" else 0.1,
        "confidence": 0.9 if label == "pos" else 0.4,
        "roi_w": 120,
        "roi_h": 80,
    }


def test_add_and_read(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)

    store.add_sample(_sample("u1", "pos", 1))
    rows = store.read_samples()

    assert len(rows) == 1
    assert rows[0]["url"] == "u1"
    stats = store.stats()
    assert stats["total_samples"] == 1
    assert stats["samples_pos"] == 1


def test_prune_overflow(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=2)

    store.add_sample(_sample("u1", "pos", 1))
    store.add_sample(_sample("u2", "pos", 2))
    store.add_sample(_sample("u3", "weak_neg", 3))

    rows = store.read_samples()
    assert len(rows) == 2
    assert rows[0]["url"] == "u2"
    assert rows[1]["url"] == "u3"


def test_weak_neg_count(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)

    store.add_sample(_sample("u1", "pos", 1))
    store.add_sample(_sample("u2", "weak_neg", 2))

    stats = store.stats()
    assert stats["samples_pos"] == 1
    assert stats["samples_neg"] == 0
    assert stats["samples_weak_neg"] == 1


def test_neg_count(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)

    store.add_sample(_sample("u1", "neg", 1))
    stats = store.stats()

    assert stats["samples_neg"] == 1
    assert stats["samples_pos"] == 0


def test_embedding_is_persisted(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)
    row = _sample("u-emb", "pos", 1)
    row["embedding"] = [0.1, 0.2, 0.3]
    store.add_sample(row)

    rows = store.read_samples()
    assert isinstance(rows[0].get("embedding"), list)
    assert len(rows[0]["embedding"]) == 3


def test_levels_and_targets_are_persisted(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)
    row = _sample("u-level", "pos", 1)
    row["big_level"] = 4
    row["exposure_level"] = 2
    row["target"] = 1.0
    row["target_exposure"] = 0.5
    store.add_sample(row)

    rows = store.read_samples()
    assert rows[0]["big_level"] == 4
    assert rows[0]["exposure_level"] == 2
    assert rows[0]["target"] == 1.0
    assert rows[0]["target_exposure"] == 0.5

    stats = store.stats()
    assert stats["avg_big_level"] == 4.0
    assert stats["avg_exposure_level"] == 2.0


def test_phase_a_fields_are_persisted(tmp_path: Path):
    store = LearningStore(base_dir=tmp_path, max_samples=10)
    row = _sample("u-phase-a", "pos", 9)
    row.update(
        {
            "event_id": "evt-1",
            "frame_ts": 123456,
            "sample_type": "edge_pos",
            "sample_weight": 0.3,
            "edge_tags": ["blur", "partial"],
            "quality_pass": False,
            "event_score": 0.61,
        }
    )
    store.add_sample(row)

    rows = store.read_samples()
    saved = rows[0]
    assert saved["event_id"] == "evt-1"
    assert saved["frame_ts"] == 123456
    assert saved["sample_type"] == "edge_pos"
    assert saved["sample_weight"] == 0.3
    assert saved["edge_tags"] == ["blur", "partial"]
    assert saved["quality_pass"] is False
    assert saved["event_score"] == 0.61
