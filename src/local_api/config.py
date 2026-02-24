"""本地 API 配置加载。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from collections.abc import Mapping


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(
    raw: str | None,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    try:
        value = int(raw) if raw is not None else int(default)
    except (TypeError, ValueError):
        value = int(default)
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _parse_float(
    raw: str | None,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    try:
        value = float(raw) if raw is not None else float(default)
    except (TypeError, ValueError):
        value = float(default)
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


@dataclass(frozen=True)
class ModelBootstrapConfig:
    learning_v2_enabled: bool
    embedding_dim: int
    min_pos_samples: int
    override_prob: float
    weak_neg_weight: float
    exposure_min_pos_samples: int
    exposure_override_prob: float
    exposure_weak_neg_weight: float
    idle_seconds: int


@dataclass(frozen=True)
class LearningRuntimeConfig:
    uncertain_low_default: float
    uncertain_high_default: float
    prompt_budget_per_hour: int
    prompt_cooldown_seconds: int
    train_budget_per_hour: int
    replay_enabled: bool
    replay_batch_size: int
    replay_min_total_samples: int
    drift_min_confirms: int
    drift_override_precision_min: float
    drift_shadow_win_rate_min: float
    drift_cooldown_seconds: int
    recovery_min_confirms: int
    recovery_override_precision_min: float
    recovery_shadow_win_rate_min: float
    recovery_cooldown_seconds: int
    ab_enabled_default: bool
    ab_override_rate_default: float
    strategy_snapshot_limit: int
    edge_promotion_min_samples: int
    edge_promotion_min_precision: float
    edge_promotion_cooldown_seconds: int
    edge_demotion_precision_min: float
    edge_demotion_cooldown_seconds: int
    edge_required_level_for_override: int
    edge_weight_promotion_step: float
    edge_weight_max: float
    hard_neg_mining_enabled: bool
    hard_neg_mining_max_per_hour: int


def load_model_bootstrap_config(
    environ: Mapping[str, str] | None = None,
) -> ModelBootstrapConfig:
    env = os.environ if environ is None else environ

    learning_v2_enabled = _parse_bool(env.get("BIGO_LEARN_V2_ENABLED"), False)
    embedding_dim = _parse_int(
        env.get("BIGO_LEARN_EMBEDDING_DIM"), 16, minimum=4, maximum=128
    )
    override_prob = _parse_float(
        env.get("BIGO_LEARN_OVERRIDE_PROB"), 0.9, minimum=0.0, maximum=1.0
    )
    weak_neg_weight = _parse_float(
        env.get("BIGO_LEARN_WEAK_NEG_WEIGHT"), 0.1, minimum=0.0, maximum=1.0
    )

    return ModelBootstrapConfig(
        learning_v2_enabled=learning_v2_enabled,
        embedding_dim=embedding_dim,
        min_pos_samples=_parse_int(env.get("BIGO_LEARN_MIN_POS"), 20, minimum=1),
        override_prob=override_prob,
        weak_neg_weight=weak_neg_weight,
        exposure_min_pos_samples=_parse_int(
            env.get("BIGO_LEARN_EXPOSURE_MIN_POS"), 20, minimum=1
        ),
        exposure_override_prob=_parse_float(
            env.get("BIGO_LEARN_EXPOSURE_OVERRIDE_PROB"),
            override_prob,
            minimum=0.0,
            maximum=1.0,
        ),
        exposure_weak_neg_weight=_parse_float(
            env.get("BIGO_LEARN_EXPOSURE_WEAK_NEG_WEIGHT"),
            weak_neg_weight,
            minimum=0.0,
            maximum=1.0,
        ),
        idle_seconds=_parse_int(env.get("BIGO_IDLE_SECONDS"), 600, minimum=10),
    )


def load_learning_runtime_config(
    environ: Mapping[str, str] | None = None,
) -> LearningRuntimeConfig:
    env = os.environ if environ is None else environ

    low = _parse_float(
        env.get("BIGO_LEARN_UNCERTAIN_LOW"), 0.4, minimum=0.0, maximum=1.0
    )
    high = _parse_float(
        env.get("BIGO_LEARN_UNCERTAIN_HIGH"), 0.6, minimum=0.0, maximum=1.0
    )
    if low > high:
        low, high = high, low

    return LearningRuntimeConfig(
        uncertain_low_default=low,
        uncertain_high_default=high,
        prompt_budget_per_hour=_parse_int(
            env.get("BIGO_LEARN_PROMPT_BUDGET_PER_HOUR"), 12, minimum=1
        ),
        prompt_cooldown_seconds=_parse_int(
            env.get("BIGO_LEARN_PROMPT_COOLDOWN_SECONDS"), 30, minimum=1
        ),
        train_budget_per_hour=_parse_int(
            env.get("BIGO_LEARN_TRAIN_BUDGET_PER_HOUR"), 120, minimum=1
        ),
        replay_enabled=_parse_bool(env.get("BIGO_LEARN_REPLAY_ENABLED"), True),
        replay_batch_size=_parse_int(
            env.get("BIGO_LEARN_REPLAY_BATCH_SIZE"), 8, minimum=0
        ),
        replay_min_total_samples=_parse_int(
            env.get("BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES"), 20, minimum=0
        ),
        drift_min_confirms=_parse_int(
            env.get("BIGO_LEARN_DRIFT_MIN_CONFIRMS"), 8, minimum=1
        ),
        drift_override_precision_min=_parse_float(
            env.get("BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN"),
            0.45,
            minimum=0.0,
            maximum=1.0,
        ),
        drift_shadow_win_rate_min=_parse_float(
            env.get("BIGO_LEARN_DRIFT_SHADOW_WIN_RATE_MIN"),
            0.45,
            minimum=0.0,
            maximum=1.0,
        ),
        drift_cooldown_seconds=_parse_int(
            env.get("BIGO_LEARN_DRIFT_COOLDOWN_SECONDS"), 120, minimum=10
        ),
        recovery_min_confirms=_parse_int(
            env.get("BIGO_LEARN_RECOVERY_MIN_CONFIRMS"), 12, minimum=1
        ),
        recovery_override_precision_min=_parse_float(
            env.get("BIGO_LEARN_RECOVERY_OVERRIDE_PRECISION_MIN"),
            0.7,
            minimum=0.0,
            maximum=1.0,
        ),
        recovery_shadow_win_rate_min=_parse_float(
            env.get("BIGO_LEARN_RECOVERY_SHADOW_WIN_RATE_MIN"),
            0.55,
            minimum=0.0,
            maximum=1.0,
        ),
        recovery_cooldown_seconds=_parse_int(
            env.get("BIGO_LEARN_RECOVERY_COOLDOWN_SECONDS"), 180, minimum=10
        ),
        ab_enabled_default=_parse_bool(env.get("BIGO_LEARN_AB_ENABLED"), False),
        ab_override_rate_default=_parse_float(
            env.get("BIGO_LEARN_AB_OVERRIDE_RATE"), 0.5, minimum=0.0, maximum=1.0
        ),
        strategy_snapshot_limit=_parse_int(
            env.get("BIGO_LEARN_STRATEGY_SNAPSHOT_LIMIT"), 100, minimum=1
        ),
        edge_promotion_min_samples=_parse_int(
            env.get("BIGO_LEARN_EDGE_PROMOTION_MIN_SAMPLES"), 5, minimum=1
        ),
        edge_promotion_min_precision=_parse_float(
            env.get("BIGO_LEARN_EDGE_PROMOTION_MIN_PRECISION"),
            0.75,
            minimum=0.0,
            maximum=1.0,
        ),
        edge_promotion_cooldown_seconds=_parse_int(
            env.get("BIGO_LEARN_EDGE_PROMOTION_COOLDOWN_SECONDS"),
            1800,
            minimum=10,
        ),
        edge_demotion_precision_min=_parse_float(
            env.get("BIGO_LEARN_EDGE_DEMOTION_PRECISION_MIN"),
            0.45,
            minimum=0.0,
            maximum=1.0,
        ),
        edge_demotion_cooldown_seconds=_parse_int(
            env.get("BIGO_LEARN_EDGE_DEMOTION_COOLDOWN_SECONDS"),
            1200,
            minimum=10,
        ),
        edge_required_level_for_override=_parse_int(
            env.get("BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE"),
            1,
            minimum=0,
            maximum=4,
        ),
        edge_weight_promotion_step=_parse_float(
            env.get("BIGO_LEARN_EDGE_WEIGHT_PROMOTION_STEP"),
            0.15,
            minimum=0.0,
            maximum=1.0,
        ),
        edge_weight_max=_parse_float(
            env.get("BIGO_LEARN_EDGE_WEIGHT_MAX"),
            1.0,
            minimum=0.0,
            maximum=2.0,
        ),
        hard_neg_mining_enabled=_parse_bool(
            env.get("BIGO_LEARN_HARD_NEG_MINING_ENABLED"), True
        ),
        hard_neg_mining_max_per_hour=_parse_int(
            env.get("BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR"),
            60,
            minimum=0,
        ),
    )
