"""学习运行时配置解析测试。"""

from __future__ import annotations

from src.local_api.config import load_learning_runtime_config


def test_runtime_config_edge_defaults():
    cfg = load_learning_runtime_config(environ={})
    assert cfg.edge_promotion_min_samples == 5
    assert cfg.edge_promotion_min_precision == 0.75
    assert cfg.edge_promotion_cooldown_seconds == 1800
    assert cfg.edge_required_level_for_override == 1
    assert cfg.edge_weight_promotion_step == 0.15
    assert cfg.edge_weight_max == 1.0
    assert cfg.hard_neg_mining_enabled is True
    assert cfg.hard_neg_mining_max_per_hour == 60


def test_runtime_config_edge_env_clamp():
    cfg = load_learning_runtime_config(
        environ={
            "BIGO_LEARN_EDGE_PROMOTION_MIN_SAMPLES": "-2",
            "BIGO_LEARN_EDGE_PROMOTION_MIN_PRECISION": "9",
            "BIGO_LEARN_EDGE_PROMOTION_COOLDOWN_SECONDS": "0",
            "BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE": "7",
            "BIGO_LEARN_EDGE_WEIGHT_PROMOTION_STEP": "-1",
            "BIGO_LEARN_EDGE_WEIGHT_MAX": "9",
            "BIGO_LEARN_HARD_NEG_MINING_ENABLED": "false",
            "BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR": "-5",
        }
    )
    assert cfg.edge_promotion_min_samples == 1
    assert cfg.edge_promotion_min_precision == 1.0
    assert cfg.edge_promotion_cooldown_seconds == 10
    assert cfg.edge_required_level_for_override == 4
    assert cfg.edge_weight_promotion_step == 0.0
    assert cfg.edge_weight_max == 2.0
    assert cfg.hard_neg_mining_enabled is False
    assert cfg.hard_neg_mining_max_per_hour == 0
