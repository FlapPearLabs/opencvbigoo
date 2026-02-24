# BigO Long-Run Learning 90%+ Plan

## TL;DR

> **Quick Summary**: Keep current stable core, close the remaining intelligence and reliability gaps, and ship a controlled long-run loop that gets better over time with strict safety gates.
>
> **Deliverables**:
> - End-to-end auto detect -> safe auto like -> feedback -> training -> promotion closed loop
> - Edge-mastery-driven curriculum and dynamic weight promotion
> - Long-run reliability package (drift guard, rollback, soak tests, runbook)
>
> **Estimated Effort**: Large
> **Parallel Execution**: YES - 3 implementation waves + final verification wave
> **Critical Path**: 1 -> 4 -> 6 -> 8 -> 11 -> 13 -> F1-F4

---

## Context

### Original Request
Give a practical plan that can run long term safely, become smarter with usage, and reach >90% completion toward auto recognition, auto like, full learning loop, and robust edge handling.

### Interview Summary
**Key Discussions**:
- Existing Phase A baseline is already implemented and tested.
- User now wants a long-run trustworthy strategy, not just feature completion.

**Research Findings**:
- Implemented: event-window sampling, Top-K-like frame selection logic, quality gates, sample typing/weighting, replay, metrics/audit, rollback hooks.
- Major gap: edge mastery metrics exist, but policy promotion/curriculum wiring is not fully closed for autonomous improvement.

### Metis Review
**Identified Gaps** (addressed in this plan):
- Missing explicit long-run guardrails (anti-drift, rate safety, promotion safety)
- Missing concrete 90% readiness acceptance formulas
- Potential scope creep into unrelated platform/infra features
- Need stronger E2E closed-loop evidence (not module-only green tests)

---

## Work Objectives

### Core Objective
Deliver a production-safe learning loop that continuously improves detection and like quality under normal and edge conditions, with measurable progression and automatic safety fallback.

### Concrete Deliverables
- Curriculum engine with edge mastery levels (L0-L4) and promotion rules
- Dynamic sample weighting tied to mastery and negative balance
- Closed-loop action gating (quality + mastery + drift guard)
- 72h soak validation + release checklist + operational runbook

### Definition of Done
- [ ] `pytest -q` passes in default profile
- [ ] Closed-loop E2E scenarios pass with evidence artifacts in `.sisyphus/evidence/`
- [ ] Composite readiness score >= 0.90 (definition in Success Criteria)
- [ ] Drift auto-degrade and rollback scenarios pass in scripted verification

### Must Have
- Keep backward compatibility for legacy learning payloads
- Keep current stable baseline behavior for normal videos
- Make edge handling measurable and promotion-driven

### Must NOT Have (Guardrails)
- No multi-platform expansion in this plan
- No cloud migration or infra re-architecture
- No human-only acceptance criteria
- No uncontrolled auto-like in low-quality/uncertain/drift-degraded states

---

## Verification Strategy (MANDATORY)

> **ZERO HUMAN INTERVENTION** — all checks are tool/command executable.

### Test Decision
- **Infrastructure exists**: YES
- **Automated tests**: YES (TDD)
- **Framework**: `pytest`
- **If TDD**: Each task follows RED -> GREEN -> REFACTOR

### QA Policy
Evidence files are mandatory for every task in `.sisyphus/evidence/task-{N}-{scenario}.{ext}`.

- **Frontend/UI**: Playwright-based flows for extension-side interaction checks
- **CLI/TUI**: Bash/tmux for operational command verification
- **API/Backend**: `curl` + `pytest` assertions for endpoint behaviors and metrics
- **Module/Library**: direct `pytest` unit/integration coverage

---

## Execution Strategy

### Parallel Execution Waves

```
Wave 1 (foundation hardening, parallel start):
├── Task 1: Long-run config + guardrail matrix [quick]
├── Task 2: Schema compatibility + persistence normalization [quick]
├── Task 3: Extension event-window/burst/top-k hardening [visual-engineering]
├── Task 4: API ingestion authority + idempotency safety [deep]
└── Task 5: Replay stratification + negative-floor enforcement [deep]

Wave 2 (intelligence wiring):
├── Task 6: Edge mastery scorer normalization + confidence bounds [deep]
├── Task 7: Curriculum state machine (L0-L4 per edge) [deep]
├── Task 8: Dynamic weight promotion (mastery+1) [deep]
├── Task 9: Hard-negative mining pipeline [unspecified-high]
└── Task 10: Training governor (budget/windows/retrain trigger) [unspecified-high]

Wave 3 (closed-loop reliability):
├── Task 11: Safe auto-like gating policy integration [deep]
├── Task 12: Feedback prioritization and prompt policy optimizer [quick]
├── Task 13: E2E loop harness + 72h soak/canary checks [unspecified-high]
└── Task 14: Ops runbook + alerts + release gates [writing]

Wave FINAL (parallel independent review):
├── Task F1: Plan compliance audit (oracle)
├── Task F2: Code quality review (unspecified-high)
├── Task F3: Real QA execution replay (unspecified-high)
└── Task F4: Scope fidelity check (deep)

Critical Path: 1 -> 4 -> 6 -> 8 -> 11 -> 13 -> F1-F4
Parallel Speedup: ~60% vs strict sequential
Max Concurrent: 5
```

### Dependency Matrix

- **1**: Blocked By: None | Blocks: 3,4,5,10
- **2**: Blocked By: None | Blocks: 4,5,6,8
- **3**: Blocked By: 1 | Blocks: 11,12,13
- **4**: Blocked By: 1,2 | Blocks: 6,9,10,11
- **5**: Blocked By: 1,2 | Blocks: 8,9,10
- **6**: Blocked By: 2,4 | Blocks: 7,8,11
- **7**: Blocked By: 6 | Blocks: 8,11,12
- **8**: Blocked By: 2,5,6,7 | Blocks: 10,11,13
- **9**: Blocked By: 4,5 | Blocks: 10,13
- **10**: Blocked By: 1,4,5,8,9 | Blocks: 11,13
- **11**: Blocked By: 3,4,6,7,8,10 | Blocks: 13,14
- **12**: Blocked By: 3,7 | Blocks: 13,14
- **13**: Blocked By: 3,8,9,10,11,12 | Blocks: 14,F1-F4
- **14**: Blocked By: 11,12,13 | Blocks: F1-F4

### Agent Dispatch Summary

- **Wave 1**: T1 quick, T2 quick, T3 visual-engineering, T4 deep, T5 deep
- **Wave 2**: T6 deep, T7 deep, T8 deep, T9 unspecified-high, T10 unspecified-high
- **Wave 3**: T11 deep, T12 quick, T13 unspecified-high, T14 writing
- **FINAL**: F1 oracle, F2 unspecified-high, F3 unspecified-high, F4 deep

---

## TODOs

- [ ] 1. Long-run config and guardrail matrix

  **What to do**:
  - Add explicit runtime knobs for promotion gates, burst/rate safety, and long-run fail-safe defaults.
  - Add tests for config parse boundaries and default fallback behavior.

  **Must NOT do**:
  - Do not change existing default behavior for users who do not enable new strategy switches.

  **Recommended Agent Profile**:
  - **Category**: `quick` (config-focused, bounded changes)
  - **Skills**: `native-data-fetching`, `supabase-postgres-best-practices`
    - `native-data-fetching`: robust request/retry config semantics
    - `supabase-postgres-best-practices`: structured threshold/state config discipline
  - **Skills Evaluated but Omitted**:
    - `frontend-ui-ux`: not needed for config internals

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 1 (with 2,3,4,5)
  - **Blocks**: 3,4,5,10
  - **Blocked By**: None

  **References**:
  - `src/local_api/config.py` - runtime/env knob definitions pattern
  - `src/local_api/app.py` - current runtime_cfg consumption sites
  - `tests/test_learning_api.py` - config-driven behavior assertion pattern

  **Acceptance Criteria**:
  - [ ] Config keys for new long-run gates exist with sane defaults and bounds.
  - [ ] Invalid values are clamped or rejected deterministically.
  - [ ] `pytest -q tests/test_learning_api.py -k config` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Runtime defaults are applied safely
    Tool: Bash (pytest)
    Preconditions: clean env without override vars
    Steps:
      1. Run: pytest -q tests/test_learning_api.py -k "config or runtime"
      2. Assert status code 200 on /learning/status with defaults
      3. Assert returned thresholds are within documented bounds
    Expected Result: tests pass and bounds match defaults
    Failure Indicators: out-of-range values or failing config tests
    Evidence: .sisyphus/evidence/task-1-config-defaults.txt

  Scenario: Invalid env overrides are handled
    Tool: Bash (pytest)
    Preconditions: set malformed env values for learning knobs
    Steps:
      1. Run targeted config tests with malformed env
      2. Assert clamped/fallback values in API response
    Expected Result: no crash, deterministic fallback behavior
    Evidence: .sisyphus/evidence/task-1-config-invalid.txt
  ```

  **Commit**: YES
  - Message: `feat(config): add long-run learning guardrail knobs`
  - Files: `src/local_api/config.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k config`

- [ ] 2. Schema compatibility and persistence normalization

  **What to do**:
  - Normalize persistence for `event_id/frame_ts/sample_type/sample_weight/edge_tags/quality_pass/event_score` across store and exports.
  - Ensure legacy rows without new fields are ingested and exported safely.

  **Must NOT do**:
  - Do not break existing JSONL/CSV export consumers.

  **Recommended Agent Profile**:
  - **Category**: `quick`
  - **Skills**: `native-data-fetching`, `vercel-react-best-practices`
    - `native-data-fetching`: schema compatibility discipline
    - `vercel-react-best-practices`: safe evolution patterns for typed interfaces
  - **Skills Evaluated but Omitted**:
    - `frontend-design`: not relevant to storage contracts

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 1
  - **Blocks**: 4,5,6,8
  - **Blocked By**: None

  **References**:
  - `src/local_api/learning_store.py` - source-of-truth storage fields and export list
  - `src/local_api/app.py` - request-to-store mapping
  - `tests/test_learning_store.py` - storage persistence assertions
  - `tests/test_learning_api.py` - API persistence and export assertions

  **Acceptance Criteria**:
  - [ ] New fields persist and export for new payloads.
  - [ ] Legacy payload path still works without missing-key failures.
  - [ ] `pytest -q tests/test_learning_store.py tests/test_learning_api.py -k "phase_a or export"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: New schema fields survive round-trip
    Tool: Bash (pytest)
    Preconditions: API running under test client
    Steps:
      1. Submit /learning/record with explicit phase-a fields
      2. Export /learning/export and parse learning_samples.jsonl
      3. Assert all fields match submitted values exactly
    Expected Result: exact round-trip fidelity
    Failure Indicators: key missing or value coercion mismatch
    Evidence: .sisyphus/evidence/task-2-schema-roundtrip.txt

  Scenario: Legacy payload remains compatible
    Tool: Bash (pytest)
    Preconditions: submit record without new fields
    Steps:
      1. Post legacy-shaped payload
      2. Assert inferred sample_type/weight and successful persistence
    Expected Result: 200 response and no compatibility regression
    Evidence: .sisyphus/evidence/task-2-schema-legacy.txt
  ```

  **Commit**: YES
  - Message: `fix(learning-store): normalize phase-a schema compatibility`
  - Files: `src/local_api/learning_store.py`, `tests/test_learning_store.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_store.py tests/test_learning_api.py`

- [ ] 3. Extension event-window, burst, and Top-K hardening

  **What to do**:
  - Harden ring-buffer ordering, burst cooldown/max-per-video, and Top-K submission dedupe behavior.
  - Add runtime tests for duplicate prevention and burst stop conditions.

  **Must NOT do**:
  - Do not increase capture frequency beyond configured burst limits.

  **Recommended Agent Profile**:
  - **Category**: `visual-engineering`
  - **Skills**: `playwright`, `webapp-testing`
    - `playwright`: deterministic browser interaction verification
    - `webapp-testing`: extension runtime behavior checks
  - **Skills Evaluated but Omitted**:
    - `copywriting`: no copy/content work

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 1
  - **Blocks**: 11,12,13
  - **Blocked By**: 1

  **References**:
  - `extension/content.js` - frame window, burst, top-k, enqueue path
  - `extension/content_api.js` - learning payload submit route
  - `tests/test_extension_runtime.py` - extension runtime assertions and mocking style

  **Acceptance Criteria**:
  - [ ] Burst mode respects cooldown and per-video max cap.
  - [ ] Top-K submissions use shared event grouping and avoid duplicates.
  - [ ] `pytest -q tests/test_extension_runtime.py` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Burst throttling works under rapid like events
    Tool: Bash (pytest)
    Preconditions: mocked rapid click events in extension runtime tests
    Steps:
      1. Trigger multiple likes within cooldown window
      2. Assert burstCount does not exceed configured maxPerVideo
      3. Assert queue length growth matches expected cap
    Expected Result: capped burst behavior, no runaway queue
    Failure Indicators: unbounded burstCount or repeated duplicate payloads
    Evidence: .sisyphus/evidence/task-3-burst-throttle.txt

  Scenario: Top-K dedupe under repeated frame windows
    Tool: Bash (pytest)
    Preconditions: repeated frame window with overlapping timestamps
    Steps:
      1. Generate overlapping frame windows
      2. Submit Top-K twice for same event
      3. Assert dedupe prevents repeated downstream records
    Expected Result: unique effective submissions per event window
    Evidence: .sisyphus/evidence/task-3-topk-dedupe.txt
  ```

  **Commit**: YES
  - Message: `feat(extension): harden event-window burst and top-k behavior`
  - Files: `extension/content.js`, `tests/test_extension_runtime.py`
  - Pre-commit: `pytest -q tests/test_extension_runtime.py`

- [ ] 4. API ingestion authority and idempotency hardening

  **What to do**:
  - Make server-side quality gate authoritative for training eligibility.
  - Strengthen idempotency for replay/duplicate submissions and keep legacy compatibility.

  **Must NOT do**:
  - Do not reject legacy clients solely due to missing Phase A fields.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `native-data-fetching`, `supabase-postgres-best-practices`
    - `native-data-fetching`: robust request normalization and idempotent handling
    - `supabase-postgres-best-practices`: safe consistency rules for ingest pipelines
  - **Skills Evaluated but Omitted**:
    - `frontend-ui-ux`: backend-only task

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 1
  - **Blocks**: 6,9,10,11
  - **Blocked By**: 1,2

  **References**:
  - `src/local_api/app.py` - `learning_record`, dedupe key, train gate logic
  - `src/local_api/learning_store.py` - persisted keys used for idempotency checks
  - `tests/test_learning_api.py` - dedupe and compatibility test patterns

  **Acceptance Criteria**:
  - [ ] Duplicate submissions of same `(event_id, frame_ts, sample_type)` do not retrain twice.
  - [ ] Server recalculates/validates quality gate before enabling train path.
  - [ ] `pytest -q tests/test_learning_api.py -k "dedupe or phase_a"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Duplicate event does not double-train
    Tool: Bash (pytest)
    Preconditions: same event payload posted twice
    Steps:
      1. POST /learning/record with fixed event_id/frame_ts/sample_type
      2. POST exact duplicate again
      3. Assert second response has deduped=true and no training increment
    Expected Result: idempotent behavior
    Failure Indicators: repeated train increment or duplicate persisted rows
    Evidence: .sisyphus/evidence/task-4-idempotency.txt

  Scenario: Low-quality sample blocked from train path
    Tool: Bash (pytest)
    Preconditions: quality indicators below threshold
    Steps:
      1. Submit sample with low blur/completeness or high occlusion
      2. Assert train_limited=true (or training skipped by policy)
    Expected Result: low-quality sample does not contaminate active training
    Evidence: .sisyphus/evidence/task-4-quality-gate.txt
  ```

  **Commit**: YES
  - Message: `fix(api): enforce server-side quality and idempotent learning ingest`
  - Files: `src/local_api/app.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k "dedupe or phase_a"`

- [ ] 5. Replay stratification and negative-floor enforcement stabilization

  **What to do**:
  - Make replay batch construction deterministic enough for tests and robust under sparse-history edge cases.
  - Enforce minimum negative ratio with documented fallback when history is insufficient.

  **Must NOT do**:
  - Do not disable negative-floor checks silently.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `native-data-fetching`, `supabase-postgres-best-practices`
    - `native-data-fetching`: deterministic batch policy design
    - `supabase-postgres-best-practices`: balancing/ratio constraints reasoning
  - **Skills Evaluated but Omitted**:
    - `frontend-design`: not relevant

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 1
  - **Blocks**: 8,9,10
  - **Blocked By**: 1,2

  **References**:
  - `src/local_api/app.py` - `_build_replay_batch`, `_build_stratified_replay_batch`, `_validate_negative_sample_ratio`
  - `tests/test_learning_api.py` - replay and train gate validations

  **Acceptance Criteria**:
  - [ ] Replay batch keeps target negative proportion under normal history.
  - [ ] Sparse-history path follows explicit fallback policy and is tested.
  - [ ] `pytest -q tests/test_learning_api.py -k "replay or train_limited"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Normal history preserves negative floor
    Tool: Bash (pytest)
    Preconditions: mixed history with clean_pos/edge_pos/hard_neg/neg_aux
    Steps:
      1. Trigger training with replay enabled
      2. Inspect batch composition from test hook or response metrics
      3. Assert negative ratio >= configured minimum
    Expected Result: floor satisfied for trainable batches
    Failure Indicators: ratio below threshold without fallback reason
    Evidence: .sisyphus/evidence/task-5-neg-floor.txt

  Scenario: Sparse history follows fallback and signals limitation
    Tool: Bash (pytest)
    Preconditions: history lacking negative classes
    Steps:
      1. Trigger training attempt
      2. Assert train_limited or fallback path invoked as designed
    Expected Result: graceful handling, no hidden unsafe training
    Evidence: .sisyphus/evidence/task-5-sparse-fallback.txt
  ```

  **Commit**: YES
  - Message: `fix(learning): stabilize replay stratification and negative floor`
  - Files: `src/local_api/app.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k replay`

- [ ] 6. Edge mastery scorer normalization and confidence bounds

  **What to do**:
  - Normalize edge mastery computation to avoid noisy promotion with low sample counts.
  - Add confidence bounds and minimum evidence gates per edge tag.

  **Must NOT do**:
  - Do not treat low-sample edge mastery as promotion-ready.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `nlp-engineer`, `supabase-postgres-best-practices`
    - `nlp-engineer`: scoring/metric robustness patterns
    - `supabase-postgres-best-practices`: statistical threshold hygiene
  - **Skills Evaluated but Omitted**:
    - `playwright`: metric logic task, not UI

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 2 (with 7,8,9,10)
  - **Blocks**: 7,8,11
  - **Blocked By**: 2,4

  **References**:
  - `src/local_api/learning_metrics_store.py` - `edge_mastery` computation
  - `src/local_api/app.py` - metrics exposure and decision consumption points
  - `tests/test_learning_api.py` - metrics endpoint assertions

  **Acceptance Criteria**:
  - [ ] Edge mastery reports include count, precision, mastery, and confidence readiness flag.
  - [ ] Low sample edges remain non-promotable.
  - [ ] `pytest -q tests/test_learning_api.py -k "metrics"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Sufficient evidence edge reaches promotable state
    Tool: Bash (pytest)
    Preconditions: inject >= minimum confirm samples for an edge tag
    Steps:
      1. Feed confirm events tagged with one edge type
      2. Fetch /learning/metrics
      3. Assert edge mastery indicates promotable=true only when evidence and precision gates pass
    Expected Result: promotion readiness is evidence-driven
    Failure Indicators: promotable true with insufficient samples
    Evidence: .sisyphus/evidence/task-6-edge-mastery-ready.txt

  Scenario: Noisy/insufficient edge stays non-promotable
    Tool: Bash (pytest)
    Preconditions: < minimum samples or poor precision for an edge
    Steps:
      1. Feed low-volume/low-accuracy confirms
      2. Fetch /learning/metrics
      3. Assert promotable=false and mastery flagged insufficient
    Expected Result: noisy edge does not trigger progression
    Evidence: .sisyphus/evidence/task-6-edge-mastery-noisy.txt
  ```

  **Commit**: YES
  - Message: `feat(metrics): normalize edge mastery with confidence gates`
  - Files: `src/local_api/learning_metrics_store.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k metrics`

- [ ] 7. Curriculum state machine (L0-L4 per edge)

  **What to do**:
  - Implement explicit curriculum states per edge (`blur`, `occlusion`, `partial`, `low_exposure`).
  - Define promotion/demotion hysteresis rules and cooldown windows.

  **Must NOT do**:
  - Do not allow state oscillation on single short-window metric spikes.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `native-data-fetching`, `nlp-engineer`
    - `native-data-fetching`: robust state-transition policy implementation
    - `nlp-engineer`: confidence-based progression logic design
  - **Skills Evaluated but Omitted**:
    - `frontend-ui-ux`: not required for state engine

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 2
  - **Blocks**: 8,11,12
  - **Blocked By**: 6

  **References**:
  - `src/local_api/learning_metrics_store.py` - edge mastery source metrics
  - `src/local_api/app.py` - runtime state pattern (`drift_state`, thresholds, snapshot restore)
  - `docs/edge-learning-evolution-plan.md` - phase progression intent

  **Acceptance Criteria**:
  - [ ] Curriculum state per edge is persisted and exposed in status/metrics output.
  - [ ] Promotion requires sustained evidence; demotion respects cooldown.
  - [ ] `pytest -q tests/test_learning_api.py -k "curriculum or drift"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Promotion requires sustained metrics
    Tool: Bash (pytest)
    Preconditions: metrics stream with stable high precision over promotion window
    Steps:
      1. Feed confirm events satisfying promotion criteria over window N
      2. Query /learning/status or /learning/metrics
      3. Assert edge curriculum state increments by exactly 1
    Expected Result: controlled promotion (no jumps)
    Failure Indicators: multi-level jump or promotion on insufficient window
    Evidence: .sisyphus/evidence/task-7-curriculum-promote.txt

  Scenario: Spike noise does not cause oscillation
    Tool: Bash (pytest)
    Preconditions: short noisy metric burst followed by normal baseline
    Steps:
      1. Feed noisy short burst
      2. Query state repeatedly across cooldown period
      3. Assert no immediate promote-demote oscillation
    Expected Result: hysteresis prevents thrashing
    Evidence: .sisyphus/evidence/task-7-curriculum-hysteresis.txt
  ```

  **Commit**: YES
  - Message: `feat(learning): add edge curriculum state machine with hysteresis`
  - Files: `src/local_api/app.py`, `src/local_api/learning_metrics_store.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k curriculum`

- [ ] 8. Dynamic weight promotion using mastery+1 policy

  **What to do**:
  - Bind sample weights to curriculum levels (safe ceilings/floors).
  - Apply promotion policy gradually and log each weight transition in audit.

  **Must NOT do**:
  - Do not apply abrupt weight jumps that destabilize incremental training.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `nlp-engineer`, `supabase-postgres-best-practices`
    - `nlp-engineer`: weighting policy strategy
    - `supabase-postgres-best-practices`: conservative rollout for stateful systems
  - **Skills Evaluated but Omitted**:
    - `playwright`: no browser focus here

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 2
  - **Blocks**: 10,11,13
  - **Blocked By**: 2,5,6,7

  **References**:
  - `src/local_api/learning_model.py` - `sample_weight` in incremental update path
  - `src/local_api/app.py` - sample_type/weight mapping and training call flow
  - `src/local_api/learning_metrics_store.py` - audit event schema and append pattern

  **Acceptance Criteria**:
  - [ ] Weight policy table is explicit and level-dependent.
  - [ ] Weight transitions are auditable and reversible.
  - [ ] `pytest -q tests/test_learning_model.py tests/test_learning_api.py -k "sample_weight or train"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Mastery promotion increases weight within safe cap
    Tool: Bash (pytest)
    Preconditions: edge reaches promotable curriculum state
    Steps:
      1. Trigger promotion for one edge type
      2. Submit edge_pos records for that edge
      3. Assert applied sample_weight increases but <= configured cap
    Expected Result: gradual uplift within bounds
    Failure Indicators: unchanged or over-cap weight
    Evidence: .sisyphus/evidence/task-8-weight-promote.txt

  Scenario: Demotion/rollback restores conservative weights
    Tool: Bash (pytest)
    Preconditions: force drift-degrade or demotion condition
    Steps:
      1. Trigger degrade path
      2. Submit same edge samples
      3. Assert sample_weight returns to conservative baseline
    Expected Result: safe rollback of promoted weights
    Evidence: .sisyphus/evidence/task-8-weight-rollback.txt
  ```

  **Commit**: YES
  - Message: `feat(learning): wire mastery-driven dynamic sample weighting`
  - Files: `src/local_api/app.py`, `src/local_api/learning_model.py`, `tests/test_learning_model.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_model.py tests/test_learning_api.py -k sample_weight`

- [ ] 9. Hard-negative mining pipeline for non-like uncertain segments

  **What to do**:
  - Mine hard negatives from event windows where model confidence is high but like action is absent and quality is passable.
  - Route mined negatives into replay with controlled quota.

  **Must NOT do**:
  - Do not mine negatives from low-quality frames.

  **Recommended Agent Profile**:
  - **Category**: `unspecified-high`
  - **Skills**: `native-data-fetching`, `webapp-testing`
    - `native-data-fetching`: robust pipeline and quota controls
    - `webapp-testing`: event sequence validation
  - **Skills Evaluated but Omitted**:
    - `copywriting`: irrelevant

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 2
  - **Blocks**: 10,13
  - **Blocked By**: 4,5

  **References**:
  - `extension/content.js` - event window and non-like context
  - `src/local_api/app.py` - sample_type assignment and training/replay paths
  - `tests/test_learning_api.py` - sample type and replay assertions

  **Acceptance Criteria**:
  - [ ] Hard negative mining adds `hard_neg` samples only under policy conditions.
  - [ ] Mining quota and cooldown are enforced.
  - [ ] `pytest -q tests/test_learning_api.py -k "hard_neg or replay"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Valid hard negatives are mined and replayed
    Tool: Bash (pytest)
    Preconditions: event windows with high confidence no-like outcomes and quality pass
    Steps:
      1. Feed synthetic session events
      2. Inspect stored samples and replay stats
      3. Assert hard_neg count increases within quota
    Expected Result: controlled hard-neg population growth
    Failure Indicators: no hard_neg creation or quota breach
    Evidence: .sisyphus/evidence/task-9-hard-neg-mining.txt

  Scenario: Low-quality windows are excluded from mining
    Tool: Bash (pytest)
    Preconditions: same event profile but quality below threshold
    Steps:
      1. Feed low-quality events
      2. Assert no hard_neg mined
    Expected Result: quality guard blocks mining
    Evidence: .sisyphus/evidence/task-9-hard-neg-quality.txt
  ```

  **Commit**: YES
  - Message: `feat(learning): add hard-negative mining with quota and quality guard`
  - Files: `extension/content.js`, `src/local_api/app.py`, `tests/test_learning_api.py`, `tests/test_extension_runtime.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py tests/test_extension_runtime.py -k hard_neg`

- [ ] 10. Training governor with budget windows and trigger gating

  **What to do**:
  - Finalize retrain trigger policy combining replay sufficiency, curriculum state, drift status, and hourly budget.
  - Emit explicit train/no-train reasons for observability.

  **Must NOT do**:
  - Do not allow hidden train skips without reason codes.

  **Recommended Agent Profile**:
  - **Category**: `unspecified-high`
  - **Skills**: `native-data-fetching`, `supabase-postgres-best-practices`
    - `native-data-fetching`: trigger orchestration and retry/budget logic
    - `supabase-postgres-best-practices`: deterministic policy evaluation
  - **Skills Evaluated but Omitted**:
    - `frontend-ui-ux`: backend policy task

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 2
  - **Blocks**: 11,13
  - **Blocked By**: 1,4,5,8,9

  **References**:
  - `src/local_api/app.py` - train budget and replay gates (`_allow_training_now`, replay vars)
  - `src/local_api/learning_metrics_store.py` - `train_limited` and replay metrics
  - `tests/test_learning_api.py` - drift, replay, and train gating tests

  **Acceptance Criteria**:
  - [ ] Train decision includes explicit reason code in metrics/audit.
  - [ ] Governor blocks unsafe retraining and allows safe retraining deterministically.
  - [ ] `pytest -q tests/test_learning_api.py -k "train_limited or drift"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Governor allows train when all gates pass
    Tool: Bash (pytest)
    Preconditions: sufficient replay mix, within budget, non-degraded drift state
    Steps:
      1. Trigger train attempt with valid conditions
      2. Assert trained=true and reason_code=allowed
    Expected Result: deterministic allowed training
    Failure Indicators: unjustified block
    Evidence: .sisyphus/evidence/task-10-governor-allow.txt

  Scenario: Governor blocks with explicit reason
    Tool: Bash (pytest)
    Preconditions: exhaust hourly budget or degrade drift state
    Steps:
      1. Trigger train attempt under blocked condition
      2. Assert train_limited=true and reason_code matches condition
    Expected Result: explicit safe denial
    Evidence: .sisyphus/evidence/task-10-governor-block.txt
  ```

  **Commit**: YES
  - Message: `feat(learning): add deterministic training governor and reason codes`
  - Files: `src/local_api/app.py`, `src/local_api/learning_metrics_store.py`, `tests/test_learning_api.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py -k train_limited`

- [ ] 11. Safe auto-like gating policy integration

  **What to do**:
  - Integrate final auto-like decision with combined gates: quality pass, mastery readiness, drift state, A/B policy, and confidence thresholds.
  - Ensure conservative fallback path always exists.

  **Must NOT do**:
  - Do not auto-like when drift degraded or quality low unless explicit override policy allows.

  **Recommended Agent Profile**:
  - **Category**: `deep`
  - **Skills**: `webapp-testing`, `playwright`
    - `webapp-testing`: decision-to-action loop verification
    - `playwright`: deterministic UI action assertions
  - **Skills Evaluated but Omitted**:
    - `copywriting`: not required

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 3 (with 12,13,14)
  - **Blocks**: 13,14
  - **Blocked By**: 3,4,6,7,8,10

  **References**:
  - `src/local_api/app.py` - `/infer` decision and override logic
  - `extension/content.js` - click/like trigger path and runtime controls
  - `tests/test_learning_decision.py` - treatment/control and override behavior tests

  **Acceptance Criteria**:
  - [ ] Auto-like action only occurs when all gates pass.
  - [ ] Conservative fallback remains active under degraded states.
  - [ ] `pytest -q tests/test_learning_decision.py` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Eligible sample triggers safe auto-like
    Tool: Bash (pytest)
    Preconditions: quality pass, mastery ready, non-degraded, treatment bucket
    Steps:
      1. Call /infer with synthetic eligible payload
      2. Assert should_like=true and learning_override_applied as expected
      3. In extension runtime, assert like action is triggered once
    Expected Result: one safe auto-like action
    Failure Indicators: no action or repeated actions
    Evidence: .sisyphus/evidence/task-11-autolike-allow.txt

  Scenario: Degraded/low-quality sample is blocked
    Tool: Bash (pytest)
    Preconditions: drift degraded or low-quality conditions
    Steps:
      1. Call /infer with blocked-condition payload
      2. Assert should_like=false and feedback_hint indicates block reason
    Expected Result: blocked action with explicit reason
    Evidence: .sisyphus/evidence/task-11-autolike-block.txt
  ```

  **Commit**: YES
  - Message: `feat(decision): enforce safe auto-like gating with fallback`
  - Files: `src/local_api/app.py`, `extension/content.js`, `tests/test_learning_decision.py`, `tests/test_extension_runtime.py`
  - Pre-commit: `pytest -q tests/test_learning_decision.py tests/test_extension_runtime.py`

- [ ] 12. Feedback prioritization and prompt policy optimizer

  **What to do**:
  - Prioritize user prompts for highest-information uncertain edge cases.
  - Optimize budget usage by suppressing low-value prompts.

  **Must NOT do**:
  - Do not exceed configured prompt budgets/cooldowns.

  **Recommended Agent Profile**:
  - **Category**: `quick`
  - **Skills**: `webapp-testing`, `native-data-fetching`
    - `webapp-testing`: UI/runtime prompt behavior validation
    - `native-data-fetching`: queue prioritization policy robustness
  - **Skills Evaluated but Omitted**:
    - `frontend-design`: no visual redesign scope

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 3
  - **Blocks**: 13,14
  - **Blocked By**: 3,7

  **References**:
  - `src/local_api/app.py` - prompt budget/cooldown logic (`_allow_feedback_prompt`)
  - `extension/content.js` - `maybeSetPendingConfirm` and confirm flow
  - `tests/test_learning_api.py`, `tests/test_extension_runtime.py` - prompt-related assertions

  **Acceptance Criteria**:
  - [ ] Prompt queue prioritizes uncertain edge cases over redundant confirms.
  - [ ] Budget and cooldown are always respected.
  - [ ] `pytest -q tests/test_learning_api.py tests/test_extension_runtime.py -k "prompt or confirm"` passes.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: High-information prompt is prioritized
    Tool: Bash (pytest)
    Preconditions: mixed pending confirms with varying uncertainty and edge value
    Steps:
      1. Feed mixed confirm candidates
      2. Assert top prompt belongs to highest information candidate
    Expected Result: prioritized prompt ordering
    Failure Indicators: random or low-value prompt first
    Evidence: .sisyphus/evidence/task-12-prompt-priority.txt

  Scenario: Prompt budget cap is enforced
    Tool: Bash (pytest)
    Preconditions: rapid repeated prompt opportunities
    Steps:
      1. Trigger more than budget prompts within one hour window
      2. Assert extra prompts are suppressed
    Expected Result: no cap breach
    Evidence: .sisyphus/evidence/task-12-prompt-budget.txt
  ```

  **Commit**: YES
  - Message: `feat(feedback): prioritize high-value prompts under strict budgets`
  - Files: `src/local_api/app.py`, `extension/content.js`, `tests/test_learning_api.py`, `tests/test_extension_runtime.py`
  - Pre-commit: `pytest -q tests/test_learning_api.py tests/test_extension_runtime.py -k prompt`

- [ ] 13. Closed-loop E2E harness and 72h soak/canary checks

  **What to do**:
  - Build reproducible E2E harness simulating long sessions with staged edge distributions.
  - Add soak/canary pass criteria and artifact bundle generation.

  **Must NOT do**:
  - Do not ship without soak evidence artifacts.

  **Recommended Agent Profile**:
  - **Category**: `unspecified-high`
  - **Skills**: `playwright`, `webapp-testing`
    - `playwright`: browser-e2e automation
    - `webapp-testing`: long-session interaction verification
  - **Skills Evaluated but Omitted**:
    - `copywriting`: not required

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 3
  - **Blocks**: 14, F1-F4
  - **Blocked By**: 3,8,9,10,11,12

  **References**:
  - `tests/test_learning_decision.py` - decision loop assertion baseline
  - `tests/test_extension_runtime.py` - extension runtime simulation patterns
  - `src/local_api/learning_metrics_store.py` - metrics evidence outputs

  **Acceptance Criteria**:
  - [ ] E2E harness reproduces detect->like->learn progression with deterministic seeds.
  - [ ] 72h soak criteria computed and reported automatically.
  - [ ] `pytest -q tests/test_learning_decision.py tests/test_extension_runtime.py` passes plus soak script exit code 0.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: End-to-end loop improves edge metrics over simulated sessions
    Tool: Bash (pytest + script)
    Preconditions: seeded synthetic stream with known edge distribution
    Steps:
      1. Run E2E harness for N simulated sessions
      2. Export /learning/metrics snapshots at intervals
      3. Assert edge mastery weighted score trend is non-decreasing over final window
    Expected Result: measurable learning improvement trend
    Failure Indicators: flat/negative trend without drift-safe reason
    Evidence: .sisyphus/evidence/task-13-e2e-trend.json

  Scenario: Canary detects regression and blocks promotion
    Tool: Bash (script + assertions)
    Preconditions: inject known regressive config in canary run
    Steps:
      1. Run canary gate script
      2. Assert gate returns non-zero and marks release blocked
    Expected Result: regression blocked before release
    Evidence: .sisyphus/evidence/task-13-canary-block.txt
  ```

  **Commit**: YES
  - Message: `test(e2e): add closed-loop harness with soak and canary gates`
  - Files: `tests/test_learning_decision.py`, `tests/test_extension_runtime.py`, `scripts/` test harness files
  - Pre-commit: `pytest -q tests/test_learning_decision.py tests/test_extension_runtime.py`

- [ ] 14. Ops runbook, alerts, and release gates

  **What to do**:
  - Publish operational commands for start/stop/check/rollback/report.
  - Define alert thresholds and release gate checklist aligned to 90% composite score.

  **Must NOT do**:
  - Do not rely on implicit tribal knowledge for recovery actions.

  **Recommended Agent Profile**:
  - **Category**: `writing`
  - **Skills**: `doc-coauthoring`, `internal-comms`
    - `doc-coauthoring`: clear operator-focused technical docs
    - `internal-comms`: concise action-oriented runbook language
  - **Skills Evaluated but Omitted**:
    - `frontend-ui-ux`: no UI development

  **Parallelization**:
  - **Can Run In Parallel**: YES
  - **Parallel Group**: Wave 3
  - **Blocks**: F1-F4
  - **Blocked By**: 11,12,13

  **References**:
  - `docs/edge-learning-evolution-plan.md` - strategy baseline
  - `src/local_api/app.py` - operational endpoints and rollback/degrade behavior
  - `README.md` and `docs/README.md` - existing doc style and navigation

  **Acceptance Criteria**:
  - [ ] Runbook includes emergency rollback and drift triage commands.
  - [ ] Alert thresholds map directly to metrics endpoint fields.
  - [ ] Release gate checklist includes composite readiness formula and evidence locations.

  **QA Scenarios (MANDATORY)**:
  ```
  Scenario: Operator can execute full rollback drill from runbook
    Tool: Bash
    Preconditions: local API running with control token
    Steps:
      1. Follow runbook commands to trigger rollback path in staging/local
      2. Assert /learning/status reflects rollback/degraded state transition
    Expected Result: rollback drill succeeds end-to-end
    Failure Indicators: missing command, ambiguous step, wrong endpoint usage
    Evidence: .sisyphus/evidence/task-14-rollback-drill.txt

  Scenario: Release gate blocks when composite score < 0.90
    Tool: Bash
    Preconditions: synthetic metrics below threshold
    Steps:
      1. Run release gate checker
      2. Assert non-zero exit and explicit failed dimensions
    Expected Result: release blocked with clear reasons
    Evidence: .sisyphus/evidence/task-14-release-gate.txt
  ```

  **Commit**: YES
  - Message: `docs(ops): add long-run learning runbook and release gates`
  - Files: `docs/`, `README.md`, script files for checks
  - Pre-commit: docs lint/check command if configured

---

## Final Verification Wave (MANDATORY — after ALL implementation tasks)

- [ ] F1. **Plan Compliance Audit** — `oracle`
  Verify each Must Have/Must NOT Have against implementation and evidence artifacts.

- [ ] F2. **Code Quality Review** — `unspecified-high`
  Run typing/lint/test checks and reject unsafe shortcuts.

- [ ] F3. **Real QA Execution Replay** — `unspecified-high`
  Execute all task QA scenarios and capture artifacts in `.sisyphus/evidence/final-qa/`.

- [ ] F4. **Scope Fidelity Check** — `deep`
  Verify no scope creep and no missing promised behavior.

---

## Commit Strategy

- Wave 1: `feat(learning): harden ingest and replay foundations`
- Wave 2: `feat(learning): add mastery curriculum and dynamic promotion`
- Wave 3: `feat(learning): close auto-action loop and long-run reliability`

---

## Success Criteria

### Verification Commands
```bash
pytest -q
pytest -q tests/test_learning_api.py tests/test_learning_decision.py tests/test_extension_runtime.py
curl -s http://127.0.0.1:17860/learning/status -H "x-bigo-token:$TOKEN"
curl -s http://127.0.0.1:17860/learning/metrics -H "x-bigo-token:$TOKEN"
```

### 90%+ Composite Readiness Formula

`score = 0.25*A + 0.20*B + 0.20*C + 0.20*D + 0.15*E`

- `A` Auto-like precision in treatment bucket (target >= 0.88)
- `B` Edge mastery weighted score across {blur, occlusion, partial, low_exposure} (target >= 0.80)
- `C` Drift resilience score (auto-degrade+recover+rollback scenarios, target >= 0.90)
- `D` Closed-loop reliability (72h soak pass ratio, target >= 0.90)
- `E` Backward compatibility and no-regression score (target >= 0.95)

Pass condition: `score >= 0.90`

### Final Checklist
- [ ] All Must Have present
- [ ] All Must NOT Have absent
- [ ] Tests and scripted QA pass
- [ ] Composite readiness >= 0.90
