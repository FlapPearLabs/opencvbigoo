# 学习模式边缘情况持续进化技术方案（审阅版）

## 1. 文档信息

- 版本: v1.0
- 状态: Draft for Review
- 目标: 在不破坏现有稳定功能前提下，让模型持续学习并逐步掌握边缘情况（遮挡、模糊、侧面、转场短时有效帧）

---

## 2. 背景与核心结论

### 2.1 当前系统状态

现有系统已经具备基础闭环能力：

- 浏览器端固定频率采样并调用本地推理
- 用户点赞可触发学习记录
- 本地增量训练 + replay
- 漂移检测、自动降级、自动恢复、回滚

关键代码位置：

- `extension/content.js`
- `src/local_api/app.py`
- `src/local_api/learning_model.py`
- `src/local_api/learning_store.py`

### 2.2 关键问题

当前方案是「单帧驱动」+「固定频率采样」，存在三个核心风险：

1. 有效帧可能只出现 1 秒，固定采样会漏掉
2. 点赞时学习样本容易被转场/遮挡/模糊帧污染
3. 不点赞不一定是负样本（很多是不确定），若处理不当会误导训练

### 2.3 本方案结论

采用「事件驱动 + PU（Positive-Unlabeled）+ 课程学习」：

- 点赞是强正信号
- 未点赞默认为 unknown，不直接当负样本
- 重点学习点赞前后窗口帧，而不是最后一帧
- 先稳住干净样本主能力，再逐步放开边缘样本权重

---

## 3. 目标与非目标

### 3.1 目标

- 在现有架构上实现持续学习，识别成功率稳步提升
- 降低边缘情况对学习质量的污染
- 通过明确指标实现「边缘掌握 +1」的可量化进化

### 3.2 非目标

- 不引入大规模端到端视频模型训练
- 不一次性重构全部推理与训练流水线
- 不牺牲当前可用性和稳定性

---

## 4. 新版学习闭环（总览）

`点赞 -> 模型检验 -> 高置信事件采样 -> Top-K候选帧 -> 用户确认(必要时) -> 增量学习 -> 边缘掌握+1`

重点变化：

- 从「单帧」升级为「事件窗口帧集合」
- 从「全量同权训练」升级为「分层样本 + 权重训练」

---

## 5. 数据与标注策略（PU）

### 5.1 样本语义

- `clean_pos`: 用户点赞事件内、通过质量闸门的高质量正样本
- `edge_pos`: 用户点赞事件内、存在遮挡/模糊/侧面等边缘标签的正样本
- `hard_neg`: 模型高置信但用户否定（高价值反例）
- `unknown`: 未点赞或无法确认，不参与主训练
- `neg_aux`: 辅助负样本（例如严格条件下的 weak_neg），仅用于负样本保底

### 5.2 关键规则

- 不点赞 != 负样本
- 负样本主要来自明确否定（confirm no）或 hard negative 机制
- 周期性 weak_neg 仅保留为辅助手段，且需质量门槛限制
- 每个训练批次必须满足负样本保底比例，避免正样本单边漂移

推荐负样本保底规则：

- `hard_neg + neg_aux` 占训练批次样本数比例 `>= 20%`
- 若低于 20%，本轮仅入库不训练（或只更新校准器，不更新主模型）

### 5.3 样本类型与训练标签映射（统一口径）

为避免 `pos` 与 `clean_pos` 语义混淆，统一定义：

| sample_type | 训练标签 label | 训练权重默认 | 说明 |
|---|---|---:|---|
| clean_pos | pos | 1.0 | 主训练正样本 |
| edge_pos | pos | 0.3 | 边缘正样本，低权重起步 |
| hard_neg | neg | 1.2 | 高价值边界负样本 |
| neg_aux | weak_neg/neg | 0.4 | 辅助负样本，防单边漂移 |
| unknown | - | 0.0 | 仅统计，不进主训练 |

---

## 6. 事件中心采样策略（解决短时有效帧）

### 6.1 采样模式

- 常态采样：`1 fps`
- 事件突发采样：`5 fps` 持续 `2 s`
- 事件窗口：`[-2 s, +2 s]`

### 6.2 触发条件

任一满足即触发 burst：

- 用户点赞行为被检测到
- `needs_user_feedback = true`
- 分数快速上升（`ratio`/`learning_prob_big` 在短窗内连续上升）

### 6.3 必要缓存

浏览器端新增环形缓冲：

- 保存最近 2-3 秒帧及元数据
- 元数据含：`ts`, `ratio`, `exposure`, `blur_score`, `roi_completeness`, `occlusion_score`, `learning_prob_big`, `frame_b64(optional)`

### 6.4 Burst 节流与性能护栏（必须）

为防止突发采样造成性能抖动，增加节流参数：

- `BURST_COOLDOWN_SEC = 3`（两次 burst 之间最小间隔）
- `BURST_MAX_PER_VIDEO = 2`（单视频最多触发次数）
- `BURST_MAX_FRAMES = 12`（单次 burst 最大帧数）

降级规则：

- 若最近 10 次推理平均耗时 `> 350ms`，burst 自动降为 `3fps`
- 若 CPU/GPU 负载超过阈值，直接回退常态采样

---

## 7. Top-K 候选帧挖掘

### 7.1 打分函数（可配置）

建议默认：

`base_score = 0.30*p_big + 0.30*ratio + 0.20*roi_completeness + 0.20*(1-occlusion_score)`

说明：

- 降低 `p_big` 占比，防止模型自我强化偏差
- 提高模型无关特征（`ratio/quality`）占比，增强稳健性

最终选择分数：

`final_score = base_score + diversity_bonus`

### 7.2 选择规则

- 从事件窗口内选 `Top-K=3`
- 时间去重：相邻候选帧最小间隔 `>= 300 ms`
- 多样性约束：候选帧 embedding 余弦相似度不高于阈值（默认 `<= 0.92`）
- 质量闸门不过则不进入主训练
- 若 `Top-K` 不足（全低质量），本事件只入统计不训练

### 7.3 质量闸门（默认）

- `blur_score >= 0.15`
- `roi_completeness >= 0.45`
- `occlusion_score <= 0.55`

---

## 8. 双轨课程学习（Stable-then-Edge）

### 8.1 轨道A：主轨（稳定能力）

- 训练集主体: `clean_pos + hard_neg`
- 目标: 先稳住主能力与线上 precision

### 8.2 轨道B：边缘轨（鲁棒性）

- 训练集主体: `edge_pos`（初期低权重）
- 目标: 对遮挡/模糊/侧面逐类提升

### 8.3 初始权重建议

- `w(clean_pos)=1.0`
- `w(edge_pos)=0.3`
- `w(hard_neg)=1.2`
- `w(unknown)=0.0`

### 8.4 动态放权

当某边缘类 precision 达标后：

- `edge_pos` 该类权重从 `0.3 -> 0.5 -> 0.7`

---

## 9. 边缘掌握 +1 机制

### 9.1 边缘类型

- `occlusion`
- `blur`
- `side_pose`
- `transition_or_overlay`（转场/贴纸/文字特效）

### 9.2 计分与掌握条件

每类维护：

- `attempts`
- `confirmed_pos`
- `precision_recent_50`
- `mastery_level`

掌握 +1 条件建议：

- 最近 50 个该类样本，precision >= 0.75

### 9.3 掌握 +1 后动作

- 上调该类训练权重
- 放宽该类触发确认阈值（减少打扰）

---

## 10. 训练与回放策略更新

### 10.1 训练批构建

现有 `_build_replay_batch` 保留，新增样本分层采样：

- 当前事件 Top-K 作为主输入
- 历史 replay 按类别平衡采样
- 强化 hard_neg
- 执行负样本保底（`hard_neg + neg_aux >= 20%`）

建议批次配比（初始）：

- `clean_pos : edge_pos : hard_neg : neg_aux = 5 : 2 : 2 : 1`
- 若某类不足，优先补 `hard_neg`，其次 `neg_aux`

### 10.2 训练节流

继续沿用现有 train budget 控制，避免抖动：

- 每小时训练上限保留
- 超限后仅入库不训练

---

## 11. API 与数据结构变更建议（最小改动）

### 11.1 `POST /learning/record` 扩展字段

建议新增可选字段：

- `event_id: str`
- `frame_ts: int`
- `sample_type: clean_pos | edge_pos | hard_neg | unknown`
- `sample_weight: float`
- `edge_tags: list[str]`
- `quality_pass: bool`
- `event_score: float`

### 11.2 可选批量接口（后续）

- `POST /learning/record_batch`
- 用于一次提交点赞事件 Top-K

### 11.3 兼容迁移策略（必须）

旧客户端继续走 `POST /learning/record` 时，服务端默认值规则：

- `event_id` 缺失: 使用 `hash(url + ts)` 生成
- `frame_ts` 缺失: 回退为 `ts`
- `sample_type` 缺失:
  - `label=pos` 且 `quality_pass=true` -> `clean_pos`
  - `label=pos` 且 `quality_pass=false` -> `edge_pos`
  - 其他 -> `unknown`
- `sample_weight` 缺失: 按 `sample_type` 默认权重
- `edge_tags` 缺失: `[]`
- `quality_pass` 缺失: `true`
- `event_score` 缺失: `0.0`

灰度顺序：

1. 服务端先兼容新字段
2. 前端再逐步上报新字段
3. 指标验证稳定后再启用严格校验

### 11.4 幂等去重与隐私策略

幂等去重键：

- `dedupe_key = event_id + frame_ts + sample_type`
- 同一 `dedupe_key` 重复提交仅首次入库

隐私与存储：

- 默认不持久化原始 `frame_b64`
- 仅持久化结构化特征与必要 ROI 派生信息
- 调试模式若保留帧图，最长保留 24 小时并自动清理

---

## 12. 实施阶段计划

### Phase A（低风险，先稳）

- 新增事件窗口缓存
- 点赞触发 burst 采样
- Top-K + 质量闸门
- 保持原有模型结构

验收：

- 点赞事件命中有效帧率 >= 90%
- 正样本低质量占比下降 >= 40%

### Phase B（边缘接入）

- 引入 `edge_pos` 与 `hard_neg`
- 训练加权
- replay 分类采样

验收：

- 主能力不下降
- 边缘类 precision 周趋势上升

### Phase C（自动进化）

- 掌握+1评分器
- 动态放权
- 线上阈值自适应微调

验收：

- 每类边缘 mastery_level 可见并持续增长

---

## 13. 指标体系

### 13.1 在线核心指标

- `event_capture_recall`（点赞事件是否抓到有效帧）
- `clean_pos_precision`
- `edge_pos_precision_by_tag`
- `hard_neg_correction_rate`
- `false_positive_rate`

指标定义：

- `event_capture_recall = (点赞事件中命中>=1有效Top-K帧数) / (总点赞事件数)`
- `hard_neg_correction_rate = (hard_neg 复训后被纠正样本数) / (hard_neg 总样本数)`

### 13.2 学习质量指标

- `samples_clean_pos / edge_pos / hard_neg / unknown`
- `low_quality_pos_ratio`
- `replay_used_avg`
- `drift_trigger_count` / `recovery_count`

指标定义：

- `low_quality_pos_ratio = (quality_pass=false 且 label=pos 的样本数) / (label=pos 总样本数)`
- `edge_pos_precision_by_tag[tag] = (该tag确认正确的edge_pos数) / (该tag预测为edge_pos总数)`

### 13.3 评估协议（避免口径漂移）

- 周评估最小样本门槛：`N >= 200` 个点赞事件
- 仅统计完成确认闭环（yes/no）的事件
- 指标按「整体 + 各边缘tag」双维度汇报
- 达标判定使用 7 天滚动窗口，不看单日波动

---

## 14. 风险与降级策略

### 14.1 主要风险

- burst 采样导致性能开销增加
- 边缘样本过早高权重导致模型漂移
- 指标口径不统一导致错误决策
- 原始帧保留不当带来隐私风险

### 14.2 降级开关

- `EDGE_LEARNING_ENABLED=0` 时仅保留 clean_pos 主训
- `BURST_ENABLED=0` 时退回固定采样
- `TOPK_ENABLED=0` 时退回单帧（仅应急）

---

## 15. 保守模式（复杂度受限时）

如果短期内不希望引入所有边缘逻辑，采用保守模式：

- 学习模式下仅对「完整正面/完整侧面、低遮挡、低模糊」点赞学习
- 边缘样本只收集不训练
- 待主能力稳定后再放开边缘学习

这是当前业务阶段最稳妥、成本最低的兜底策略。

---

## 16. 对应代码改造点清单

- 前端采样与事件缓存：`extension/content.js`
- 学习接口与训练批构建：`src/local_api/app.py`
- 样本结构与持久化：`src/local_api/learning_store.py`
- 增量学习权重机制：`src/local_api/learning_model.py`
- 指标扩展：`src/local_api/learning_metrics_store.py`

---

## 17. 审阅决策项（请确认）

请先确认以下默认参数：

1. 事件窗口: `[-2s, +2s]`
2. 突发采样: `5fps, 2秒`
3. Top-K: `3帧`
4. 质量闸门: `blur>=0.15`, `completeness>=0.45`, `occlusion<=0.55`
5. 初始权重: `clean=1.0`, `edge=0.3`, `hard_neg=1.2`
6. 负样本保底比例: `>=20%`
7. Burst 节流: `cooldown=3s`, `max_per_video=2`, `max_frames=12`

确认后进入实现拆解。
