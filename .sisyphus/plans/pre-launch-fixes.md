# BigO 上线前冲刺修复计划

## TL;DR

> **Quick Summary**: 修复六路审计发现的 P0/P1 问题，> 
> **Deliverables**:
> - 代码边界条件修复
> - 测试覆盖补充
> - 性能优化
> - 文档完善
>
> **Estimated Effort**: Medium
> **Parallel Execution**: YES - 3 waves
> **Critical Path**: P0修复 -> 测试补充 -> 文档完善

---

## Context

### 审计发现

六路并行审计发现以下问题：

**P0 关键问题**:
1. `_feedback_priority` 未处理 None/非字符串输入
2. `governor_reason` 分支可能未初始化
3. `priorityScore` 可能产生 NaN/Infinity
4. 测试覆盖缺口：并发 prompts、drift+edge_unready 组合
5. 性能瓶颈：O(N) 历史去重

**P1 重要问题**:
1. 缺少 `docs/configuration.md`
2. harness/canary 异常处理不完整
3. Infinity 检查缺失

---

## TODOs

### Wave 1: P0 代码修复

- [ ] 1. 修复 `_feedback_priority` 边界条件

  **What to do**:
  - 添加类型检查：`if not isinstance(hint, str): hint = str(hint) if hint is not None else ""`
  - 添加空字符串处理
  - 添加单元测试覆盖 None、数字、空字符串输入

  **Files**: `src/local_api/app.py`, `tests/test_learning_api.py`

  **Acceptance Criteria**:
  - [ ] `_feedback_priority(None)` 返回 0 不抛错
  - [ ] `_feedback_priority(123)` 返回 0 不抛错
  - [ ] `_feedback_priority("")` 返回 0

- [ ] 2. 确保 `governor_reason` 所有分支都有值

  **What to do**:
  - 在 `learning_record` 入口初始化 `governor_reason = "not_requested"`
  - 检查所有分支确保 `governor_reason` 被赋值
  - 添加测试覆盖所有 `governor_reason` 分支

  **Files**: `src/local_api/app.py`, `tests/test_learning_api.py`

  **Acceptance Criteria**:
  - [ ] 所有 `/learning/record` 响应包含 `governor_reason`
  - [ ] `governor_reason` 值在已知集合内

- [ ] 3. 修复 `priorityScore` NaN/Infinity 问题

  **What to do**:
  - 在计算后添加 `Number.isFinite()` 检查
  - 添加 clamp 到合理范围
  - 添加测试覆盖极端输入

  **Files**: `extension/content.js`, `tests/test_extension_runtime.py`

  **Acceptance Criteria**:
  - [ ] `priorityScore` 永远是有限数值
  - [ ] 极端输入不导致 NaN

### Wave 2: 测试覆盖补充

- [ ] 4. 添加并发 prompts 测试

  **What to do**:
  - 使用 `asyncio` 或多线程模拟并发请求
  - 验证预算管理在并发下的正确性

  **Files**: `tests/test_learning_decision.py`

- [ ] 5. 添加 drift + edge_unready 组合测试

  **What to do**:
  - 设置同时触发 drift 和 edge_unready 的场景
  - 验证 `train_reason` 和 `governor_reason` 的优先级

  **Files**: `tests/test_learning_api.py`

- [ ] 6. 添加 harness/canary 错误路径测试

  **What to do**:
  - 测试文件不存在、JSON 解析失败等场景
  - 验证错误码和错误信息

  **Files**: `tests/test_long_run_scripts.py`

### Wave 3: 文档与配置完善

- [ ] 7. 创建 `docs/configuration.md`

  **What to do**:
  - 列出所有 `BIGO_*` 环境变量
  - 说明默认值和取值范围
  - 提供配置示例

  **Files**: `docs/configuration.md`, `docs/README.md`

- [ ] 8. 添加 harness/canary 全局异常处理

  **What to do**:
  - 在 `main()` 入口添加 try/except
  - 记录详细错误日志
  - 返回明确的错误码

  **Files**: `scripts/learning_e2e_harness.py`, `scripts/learning_canary_gate.py`

---

## Success Criteria

### Verification Commands
```bash
pytest -q
pytest -q tests/test_learning_api.py tests/test_learning_decision.py tests/test_long_run_scripts.py
python scripts/learning_e2e_harness.py --sessions 10 --output .sisyphus/evidence/quick-check.json
```

### Final Checklist
- [ ] 所有 P0 问题修复
- [ ] 新增测试全部通过
- [ ] 文档更新完成
- [ ] 全量测试通过
