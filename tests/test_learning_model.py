"""学习模型测试（阶段1：数值特征在线学习）。"""

from __future__ import annotations

from pathlib import Path

from src.local_api.learning_model import LearningModel


def _sample(
    label: str, ratio: float, exposure: float, conf: float = 0.8
) -> dict[str, object]:
    return {
        "url": "u",
        "ts": 1,
        "label": label,
        "ratio": ratio,
        "exposure": exposure,
        "breast_exposed": exposure,
        "skin_ratio": max(0.0, exposure - 0.1),
        "confidence": conf,
        "roi_w": 120,
        "roi_h": 80,
    }


def test_insufficient_samples_is_inactive(tmp_path: Path):
    model = LearningModel(base_dir=tmp_path, min_pos_samples=3, override_prob=0.9)

    model.train_incremental(
        [
            _sample("pos", 0.75, 0.7),
            _sample("weak_neg", 0.2, 0.1),
        ]
    )

    status = model.status()
    assert status["active"] is False
    assert status["pos_samples"] == 1


def test_train_predict(tmp_path: Path):
    model = LearningModel(base_dir=tmp_path, min_pos_samples=2, override_prob=0.9)
    samples = [
        _sample("pos", 0.80, 0.75),
        _sample("pos", 0.78, 0.72),
        _sample("weak_neg", 0.22, 0.1),
        _sample("weak_neg", 0.28, 0.2),
    ]
    model.train_incremental(samples)

    p_like = model.predict_proba(
        {
            "ratio": 0.82,
            "exposure": 0.8,
            "breast_exposed": 0.8,
            "skin_ratio": 0.6,
            "confidence": 0.9,
            "roi_w": 130,
            "roi_h": 85,
        }
    )
    p_not = model.predict_proba(
        {
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.05,
            "skin_ratio": 0.08,
            "confidence": 0.4,
            "roi_w": 70,
            "roi_h": 60,
        }
    )

    assert p_like > p_not
    assert model.status()["active"] is True


def test_rollback(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("src.local_api.learning_model.time.time", lambda: 1700000000.0)
    model = LearningModel(base_dir=tmp_path, min_pos_samples=1, override_prob=0.9)
    model.train_incremental([_sample("pos", 0.8, 0.7), _sample("weak_neg", 0.2, 0.1)])
    v1 = model.status()["model_version"]

    model.train_incremental([_sample("pos", 0.9, 0.8), _sample("weak_neg", 0.1, 0.05)])
    v2 = model.status()["model_version"]

    assert v1 != v2
    assert model.rollback() is True
    assert model.status()["model_version"] == v1
    model.train_incremental([_sample("pos", 0.9, 0.8)])
    assert int(model.status()["model_version"]) > int(v2)


def test_neg_samples_are_tracked(tmp_path: Path):
    model = LearningModel(base_dir=tmp_path, min_pos_samples=1, override_prob=0.9)
    model.train_incremental([_sample("neg", 0.2, 0.1)])

    status = model.status()
    assert status["neg_samples"] == 1
    assert status["pos_samples"] == 0


def test_embedding_feature_training(tmp_path: Path):
    model = LearningModel(
        base_dir=tmp_path,
        min_pos_samples=1,
        override_prob=0.9,
        embedding_dim=4,
    )
    model.train_incremental(
        [
            {
                **_sample("pos", 0.85, 0.8),
                "embedding": [0.9, 0.8, 0.7, 0.6],
            },
            {
                **_sample("neg", 0.2, 0.1),
                "embedding": [0.1, 0.1, 0.2, 0.2],
            },
        ]
    )

    p_like = model.predict_proba(
        {
            "ratio": 0.83,
            "exposure": 0.78,
            "breast_exposed": 0.75,
            "skin_ratio": 0.55,
            "confidence": 0.9,
            "roi_w": 120,
            "roi_h": 80,
            "embedding": [0.95, 0.85, 0.75, 0.65],
        }
    )
    p_not = model.predict_proba(
        {
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.05,
            "skin_ratio": 0.08,
            "confidence": 0.3,
            "roi_w": 80,
            "roi_h": 60,
            "embedding": [0.1, 0.1, 0.1, 0.1],
        }
    )

    assert p_like > p_not
    assert model.status()["embedding_dim"] == 4


def test_continuous_target_training(tmp_path: Path):
    model = LearningModel(
        base_dir=tmp_path,
        min_pos_samples=1,
        override_prob=0.9,
        embedding_dim=0,
    )
    model.train_incremental(
        [
            {
                **_sample("weak_neg", 0.7, 0.6),
                "target": 0.75,
                "blur_score": 0.8,
                "roi_completeness": 0.9,
                "occlusion_score": 0.1,
            },
            {
                **_sample("weak_neg", 0.2, 0.1),
                "target": 0.25,
                "blur_score": 0.8,
                "roi_completeness": 0.9,
                "occlusion_score": 0.1,
            },
        ]
    )

    high = model.predict_proba(
        {
            "ratio": 0.75,
            "exposure": 0.65,
            "breast_exposed": 0.7,
            "skin_ratio": 0.45,
            "confidence": 0.85,
            "roi_w": 120,
            "roi_h": 80,
            "blur_score": 0.8,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
        }
    )
    low = model.predict_proba(
        {
            "ratio": 0.2,
            "exposure": 0.1,
            "breast_exposed": 0.1,
            "skin_ratio": 0.1,
            "confidence": 0.4,
            "roi_w": 80,
            "roi_h": 60,
            "blur_score": 0.8,
            "roi_completeness": 0.9,
            "occlusion_score": 0.1,
        }
    )
    assert high > low
