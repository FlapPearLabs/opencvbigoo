# Long-Run Learning Runbook

## 1) 启动与健康检查

```bash
start_api.bat
curl -s http://127.0.0.1:17860/health
```

检查项：
- `ok=true`
- `control_token` 可用
- `learning_v2_mode` 与预期一致

## 2) 核心运行态检查

```bash
curl -s http://127.0.0.1:17860/learning/status -H "x-bigo-token:%TOKEN%"
curl -s http://127.0.0.1:17860/learning/metrics -H "x-bigo-token:%TOKEN%"
curl -s http://127.0.0.1:17860/learning/audit -H "x-bigo-token:%TOKEN%"
```

重点字段：
- `status.drift.degraded`：漂移降级状态
- `status.model.train_used_last_hour`：每小时训练预算占用
- `metrics.override_precision`：自动覆盖准确率
- `metrics.edge_mastery.*`：边缘场景掌握度

## 3) 漂移告警阈值

- P0：`drift.degraded=true` 持续超过 30 分钟
- P1：`override_precision < 0.45` 且 `confirm_events >= drift_min_confirms`
- P1：`train_limited_events` 快速上升且 `budget` 未耗尽（疑似策略冲突）
- P2：`edge_mastery` 长时间无提升

## 4) 紧急回滚演练

```bash
curl -s -X POST http://127.0.0.1:17860/learning/rollback -H "x-bigo-token:%TOKEN%"
curl -s http://127.0.0.1:17860/learning/status -H "x-bigo-token:%TOKEN%"
```

验收：
- `rolled_back=true`
- `status.learning_v2_mode` 回到保守态（必要时 shadow）
- `strategy_snapshot_count` 维持可追溯

## 5) 发布门禁（90%+）

先执行：

```bash
python scripts/learning_e2e_harness.py --sessions 48 --output .sisyphus/evidence/task-13-e2e-trend.json
python scripts/learning_canary_gate.py --input .sisyphus/evidence/task-13-e2e-trend.json --output .sisyphus/evidence/task-14-release-gate.json --threshold 0.90
pytest -q
```

放行条件：
- 全量测试通过
- `learning_canary_gate.py` 返回 0
- 证据文件齐全并归档到 `.sisyphus/evidence/`

## 6) 故障止损

若出现误点赞上升：
1. `POST /learning/mode` 切到 `shadow_only=true`
2. 导出 `metrics/audit` 保留现场
3. 执行 `POST /learning/rollback`
4. 复核 `override_precision` 与 `drift` 后再恢复
