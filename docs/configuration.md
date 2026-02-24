# BigO 配置指南

本文档列出所有可配置的环境变量及其默认值。

## 模型引导配置

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_V2_ENABLED` | `false` | 启用学习 V2 模式 |
| `BIGO_LEARN_EMBEDDING_DIM` | `16` | 嵌入向量维度 (4-128) |
| `BIGO_LEARN_MIN_POS` | `20` | 最小正样本数 |
| `BIGO_LEARN_OVERRIDE_PROB` | `0.9` | 覆盖概率 (0.0-1.0) |
| `BIGO_LEARN_WEAK_NEG_WEIGHT` | `0.1` | 弱负样本权重 (0.0-1.0) |
| `BIGO_LEARN_EXPOSURE_MIN_POS` | `20` | 曝光最小正样本数 |
| `BIGO_LEARN_EXPOSURE_OVERRIDE_PROB` | `0.9` | 曝光覆盖概率 |
| `BIGO_LEARN_EXPOSURE_WEAK_NEG_WEIGHT` | `0.1` | 曝光弱负样本权重 |
| `BIGO_IDLE_SECONDS` | `600` | 空闲超时秒数 |

## 学习运行时配置

### 不确定区间

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_UNCERTAIN_LOW` | `0.4` | 不确定区间下限 |
| `BIGO_LEARN_UNCERTAIN_HIGH` | `0.6` | 不确定区间上限 |

### 提示预算

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_PROMPT_BUDGET_PER_HOUR` | `12` | 每小时提示预算 |
| `BIGO_LEARN_PROMPT_COOLDOWN_SECONDS` | `30` | 提示冷却时间（秒） |

### 训练预算

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_TRAIN_BUDGET_PER_HOUR` | `120` | 每小时训练预算 |

### 回放配置

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_REPLAY_ENABLED` | `true` | 启用回放 |
| `BIGO_LEARN_REPLAY_BATCH_SIZE` | `8` | 回放批次大小 |
| `BIGO_LEARN_REPLAY_MIN_TOTAL_SAMPLES` | `20` | 最小回放样本数 |

### 漂移检测

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_DRIFT_MIN_CONFIRMS` | `8` | 触发漂移的最小确认数 |
| `BIGO_LEARN_DRIFT_OVERRIDE_PRECISION_MIN` | `0.45` | 漂移覆盖精度下限 |
| `BIGO_LEARN_DRIFT_SHADOW_WIN_RATE_MIN` | `0.45` | 漂移影子胜率下限 |
| `BIGO_LEARN_DRIFT_COOLDOWN_SECONDS` | `120` | 漂移冷却时间（秒） |

### 恢复配置

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_RECOVERY_MIN_CONFIRMS` | `12` | 恢复最小确认数 |
| `BIGO_LEARN_RECOVERY_OVERRIDE_PRECISION_MIN` | `0.7` | 恢复覆盖精度下限 |
| `BIGO_LEARN_RECOVERY_SHADOW_WIN_RATE_MIN` | `0.55` | 恢复影子胜率下限 |
| `BIGO_LEARN_RECOVERY_COOLDOWN_SECONDS` | `180` | 恢复冷却时间（秒） |

### A/B 测试

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_AB_ENABLED` | `false` | 启用 A/B 测试 |
| `BIGO_LEARN_AB_OVERRIDE_RATE` | `0.5` | A/B 覆盖率 |

### 策略快照

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_STRATEGY_SNAPSHOT_LIMIT` | `100` | 策略快照限制 |

### 边缘课程

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_EDGE_PROMOTION_MIN_SAMPLES` | `5` | 边缘晋升最小样本数 |
| `BIGO_LEARN_EDGE_PROMOTION_MIN_PRECISION` | `0.75` | 边缘晋升最小精度 |
| `BIGO_LEARN_EDGE_PROMOTION_COOLDOWN_SECONDS` | `1800` | 边缘晋升冷却时间 |
| `BIGO_LEARN_EDGE_DEMOTION_PRECISION_MIN` | `0.45` | 边缘降级精度下限 |
| `BIGO_LEARN_EDGE_DEMOTION_COOLDOWN_SECONDS` | `1200` | 边缘降级冷却时间 |
| `BIGO_LEARN_EDGE_REQUIRED_LEVEL_FOR_OVERRIDE` | `1` | 覆盖所需边缘等级 (0-4) |
| `BIGO_LEARN_EDGE_WEIGHT_PROMOTION_STEP` | `0.15` | 边缘权重晋升步长 |
| `BIGO_LEARN_EDGE_WEIGHT_MAX` | `1.0` | 边缘权重上限 |

### 硬负样本挖掘

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_LEARN_HARD_NEG_MINING_ENABLED` | `true` | 启用硬负样本挖掘 |
| `BIGO_LEARN_HARD_NEG_MINING_MAX_PER_HOUR` | `60` | 每小时最大硬负样本数 |

## 安全配置

| 环境变量 | 默认值 | 说明 |
|---------|-------|------|
| `BIGO_CONTROL_TOKEN` | 随机生成 | 控制令牌 |

## 使用示例

```bash
# 启用学习 V2 模式
export BIGO_LEARN_V2_ENABLED=true

# 调整提示预算
export BIGO_LEARN_PROMPT_BUDGET_PER_HOUR=20

# 启用 A/B 测试
export BIGO_LEARN_AB_ENABLED=true
export BIGO_LEARN_AB_OVERRIDE_RATE=0.3
```

## 配置验证

启动 API 后，访问 `/health` 端点可以查看当前配置状态：

```bash
curl -s http://127.0.0.1:17860/health
```
