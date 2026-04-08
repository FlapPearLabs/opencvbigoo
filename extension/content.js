(() => {
  const API_BASE = "http://127.0.0.1:17860";

  const DEFAULTS = {
    windowSeconds: 8,
    captureIntervalSeconds: 1.0,
    cacheTtlSeconds: 30,
    confThreshold: 0.5,
    nearLargeThreshold: 0.55,
    exposureThreshold: 0.35,
    autoActionEnabled: false,
    collectFeedbackRoi: false,
    calibrationEnabled: true,
    calibrationSampleCount: 50,
    minLikeStreak: 2,
    learningModeEnabled: false,
    askLearningConfirm: true,
    feedbackBudgetPerHour: 12,
    feedbackCooldownSeconds: 30,
    learningV2Enabled: false,
    learningV2ShadowOnly: true,
    learningABEnabled: false,
    learningABOverrideRate: 0.5,
    // Phase A: 事件窗口缓存参数
    frameWindowSize: 12,      // 环形缓冲区大小 (约2-3秒 @5fps)
    burstFps: 5,              // 点赞触发 burst 采样帧率
    burstDurationSec: 2,      // burst 持续秒数
    topKFrames: 3,            // Top-K 选帧数量
  };

  const STORAGE_KEYS = {
    settings: "bigo_settings",
    likes: "bigo_like_records",
    leaderboard: "bigo_leaderboard",
    learningQueue: "bigo_learning_queue",
  };

  const runtime = {
    running: false,
    abort: null,
    board: "chest",
    calibExposure: [],
    calibRatio: [],
    apiToken: "",
    minimized: false,
    learningStatus: null,
    learningQueueProcessing: false,
    learningFlushTimer: null,
    pendingConfirm: null,
    promptEvents: [],
    learningMetricsRecent: [],
    learningAuditRecent: [],
    learningThresholdSuggestions: null,
    panel: null,
    flash: null,
  };

  let settings = { ...DEFAULTS };
  let likes = [];
  let leaderboard = [];
  let learningQueue = [];
  const perVideoCache = Object.create(null);
  const videoHistory = [];

  // Phase A: 帧事件窗口辅助函数
  function _updateFrameWindow(entry, infer, frameB64) {
    const windowSize = settings.frameWindowSize || 12;
    if (!entry.frameWindow) {
      entry.frameWindow = [];
      entry.frameWindowIndex = 0;
    }
    const ts = now();
    // 环形缓冲区写入
    if (entry.frameWindow.length < windowSize) {
      entry.frameWindow.push({ ts, infer, frameB64 });
    } else {
      entry.frameWindow[entry.frameWindowIndex] = { ts, infer, frameB64 };
      entry.frameWindowIndex = (entry.frameWindowIndex + 1) % windowSize;
    }
  }

  function _getFrameWindowFrames(entry) {
    if (!entry.frameWindow || entry.frameWindow.length === 0) {
      return [];
    }
    // 按时间顺序返回 (最早的在前)
    const windowSize = settings.frameWindowSize || 12;
    const len = entry.frameWindow.length;
    const result = [];
    for (let i = 0; i < len; i++) {
      const idx = (entry.frameWindowIndex + i) % windowSize;
      if (entry.frameWindow[idx]) {
        result.push(entry.frameWindow[idx]);
      }
    }
    return result;
  }

  function _computeFrameScore(infer) {
    // 计算帧综合得分: p_big(30%) + ratio(30%) + completeness(20%) + not_occluded(20%)
    const pBig = Number(infer.learning_prob_big ?? infer.learning_prob ?? infer.ratio ?? 0);
    const ratio = Number(infer.ratio ?? 0);
    const completeness = Number(infer.roi_completeness ?? 0.5);
    const notOccluded = 1.0 - Number(infer.occlusion_score ?? 0);
    return 0.3 * pBig + 0.3 * ratio + 0.2 * completeness + 0.2 * notOccluded;
  }

  function _selectTopKFrames(entry, k = 3) {
    const frames = _getFrameWindowFrames(entry);
    if (frames.length <= k) {
      return frames;
    }
    // 按得分排序并选择 Top-K，同时保持时间多样性
    const scored = frames.map((f, idx) => ({
      frame: f,
      score: _computeFrameScore(f.infer),
      ts: f.ts,
      originalIndex: idx,
    }));
    // 排序: 得分高的优先
    scored.sort((a, b) => b.score - a.score);
    // 选择 Top-K 但尽量分散时间
    const selected = [];
    const minIntervalMs = 300; // 最小间隔 300ms
    for (const item of scored) {
      if (selected.length >= k) break;
      // 检查与已选帧的时间间隔
      const tooClose = selected.some((s) => Math.abs(s.ts - item.ts) < minIntervalMs);
      if (!tooClose || selected.length < k - 1) {
        selected.push(item);
      }
    }
    // 如果不够k个，放宽约束
    if (selected.length < k) {
      for (const item of scored) {
        if (selected.length >= k) break;
        if (!selected.includes(item)) {
          selected.push(item);
        }
      }
    }
    // 再次按时间排序返回
    selected.sort((a, b) => a.ts - b.ts);
    return selected.map((s) => s.frame);
  }

  function _triggerBurstSampling(entry) {
    // 触发 burst 采样: 带节流护栏
    const cooldownMs = 3000;
    const maxPerVideo = 2;
    const ts = now();
    const lastBurstTs = Number(entry.lastBurstTs || 0);
    const burstCount = Number(entry.burstCount || 0);
    if (burstCount >= maxPerVideo) return false;
    if (ts - lastBurstTs < cooldownMs) return false;

    entry.burstMode = true;
    entry.burstStartTs = ts;
    entry.lastBurstTs = ts;
    entry.burstCount = burstCount + 1;
    return true;
  }

  function _checkQualityGate(infer) {
    // 质量闸门: blur >= 0.15, completeness >= 0.45, occlusion <= 0.55
    const blur = Number(infer.blur_score ?? 0);
    const completeness = Number(infer.roi_completeness ?? 0);
    const occlusion = Number(infer.occlusion_score ?? 0);
    return blur >= 0.15 && completeness >= 0.45 && occlusion <= 0.55;
  }

  function _detectEdgeTags(infer) {
    const tags = [];
    const blur = Number(infer.blur_score ?? 0);
    const completeness = Number(infer.roi_completeness ?? 0);
    const occlusion = Number(infer.occlusion_score ?? 0);
    const exposure = Number(infer.exposure ?? 0);
    if (blur < 0.15) tags.push("blur");
    if (occlusion > 0.55) tags.push("occlusion");
    if (completeness < 0.45) tags.push("partial");
    if (exposure < 0.15) tags.push("low_exposure");
    return tags;
  }

  function now() {
    return Date.now();
  }

  function toErrorMessage(err) {
    if (err instanceof Error && err.message) return err.message;
    return String(err || "未知错误");
  }

  function setFlashMessage(message, level = "info") {
    runtime.flash = {
      text: String(message || ""),
      level: String(level || "info"),
      ts: now(),
    };
    if (runtime.panel) {
      render(runtime.panel);
      return;
    }
    if (level === "error") {
      alert(String(message || "操作失败"));
    }
  }

  function clampNumber(v, min, max) {
    if (typeof v !== "number" || Number.isNaN(v)) return min;
    return Math.min(max, Math.max(min, v));
  }

  function sleep(ms, signal) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(resolve, ms);
      if (signal) {
        signal.addEventListener(
          "abort",
          () => {
            clearTimeout(t);
            reject(new Error("aborted"));
          },
          { once: true }
        );
      }
    });
  }

  function percentile(arr, p) {
    if (!arr.length) return 0;
    const s = [...arr].sort((a, b) => a - b);
    const idx = Math.min(s.length - 1, Math.max(0, Math.floor((p / 100) * s.length)));
    return s[idx];
  }

  function b64FromDataUrl(dataUrl) {
    const idx = dataUrl.indexOf(",");
    return idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl;
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function getVideoEl() {
    return document.querySelector("video");
  }

  function captureFrameBase64() {
    const video = getVideoEl();
    if (!video) return null;
    if (!video.videoWidth || !video.videoHeight) return null;
    if (video.readyState < 2) return null;

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.75);
    return b64FromDataUrl(dataUrl);
  }

  const createBigoApi = window.__BIGO_CREATE_API__;
  if (typeof createBigoApi !== "function") {
    throw new Error("缺少 content_api.js：__BIGO_CREATE_API__ 未定义");
  }

  const {
    apiHealth,
    apiHeartbeat,
    apiCleanup,
    apiShutdown,
    apiInfer,
    apiFeedback,
    apiSuggest,
    apiExportBlob,
    apiLearningEnable,
    apiLearningMode,
    apiLearningStatus,
    apiLearningRecord,
    apiLearningReset,
    apiLearningRollback,
    apiLearningSuggestThresholds,
    apiLearningThresholds,
    apiLearningAB,
    apiLearningExportBlob,
    apiLearningMetrics,
    apiLearningMetricsExportBlob,
    apiLearningAudit,
    apiLearningAuditExportBlob,
  } = createBigoApi({
    apiBase: API_BASE,
    runtime,
    settings,
  });

  function currentUrl() {
    return location.href;
  }

  function findLikeButton() {
    const selectors = [
      'div[data-e2e="like-icon"]',
      'button[data-e2e="like-icon"]',
      '[aria-label*="赞"]',
    ];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el) return el;
    }
    return null;
  }

  function clickLike() {
    const el = findLikeButton();
    if (!el) return false;
    el.click();
    return true;
  }

  function isLikeActive(el) {
    if (!el) return false;
    const ariaPressed = String(el.getAttribute("aria-pressed") || "").toLowerCase();
    if (ariaPressed === "true") return true;

    const cls = String(el.className || "").toLowerCase();
    return cls.includes("active") || cls.includes("liked") || cls.includes("is-active");
  }

  function buildLearningPayload(url, entry, label = "pos", frame = null, sharedEventId = "") {
    const infer = frame?.infer || entry?.lastInfer;
    const chest = infer?.chest_roi || {};
    const roiW = Math.max(0, Number(chest.x2 || 0) - Number(chest.x1 || 0));
    const roiH = Math.max(0, Number(chest.y2 || 0) - Number(chest.y1 || 0));
    const exposureValue = Number(infer?.exposure || 0);
    let exposureLabel = "weak_neg";
    if (label === "weak_neg") {
      exposureLabel = "weak_neg";
    } else if (label === "pos") {
      exposureLabel = exposureValue >= Number(settings.exposureThreshold || 0.35) ? "pos" : "weak_neg";
    } else if (label === "neg") {
      exposureLabel = "weak_neg";
    }

    const inferredBigLevel = Math.max(
      0,
      Math.min(
        4,
        Math.round(Number((infer?.learning_prob_big ?? infer?.learning_prob ?? infer?.ratio) || 0) * 4)
      )
    );
    const inferredExposureLevel = Math.max(
      0,
      Math.min(4, Math.round(Number((infer?.learning_prob_exposure ?? infer?.exposure) || 0) * 4))
    );

    // Phase A: 样本分类与质量闸门
    const qualityPass = _checkQualityGate(infer);
    const edgeTags = _detectEdgeTags(infer);
    const frameScore = _computeFrameScore(infer);
    const sampleType = _classifySampleType(label, qualityPass, edgeTags);
    const sampleWeight = _getSampleWeight(sampleType);
    const eventId = sharedEventId || `evt_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

    return {
      url,
      ts: now(),
      label,
      ratio: Number(infer?.ratio || 0),
      exposure: Number(infer?.exposure || 0),
      breast_exposed: Number(infer?.breast_exposed || 0),
      skin_ratio: Number(infer?.skin_ratio || 0),
      confidence: Number(infer?.confidence || 0),
      roi_w: Number(roiW || 0),
      roi_h: Number(roiH || 0),
      blur_score: Number(infer?.blur_score || 0),
      roi_completeness: Number(infer?.roi_completeness || 0),
      occlusion_score: Number(infer?.occlusion_score || 0),
      big_level: inferredBigLevel,
      exposure_level: inferredExposureLevel,
      exposure_label: exposureLabel,
      embedding: Array.isArray(infer?.embedding)
        ? infer.embedding
            .filter((x) => typeof x === "number" && Number.isFinite(x))
            .slice(0, 128)
        : [],
      train: true,
      // Phase A 新增字段
      event_id: eventId,
      frame_ts: Number(frame?.ts || infer?.frame_ts || now()),
      sample_type: sampleType,
      sample_weight: sampleWeight,
      edge_tags: edgeTags,
      quality_pass: qualityPass,
      event_score: frameScore,
    };
  }

  function _canEnqueueLearningPayload(entry, payload) {
    if (!entry || !payload) return true;
    if (!entry.sentLearningKeys || typeof entry.sentLearningKeys !== "object") {
      entry.sentLearningKeys = {};
    }

    const key = `${Number(payload.frame_ts || 0)}:${String(payload.sample_type || "")}:${String(payload.label || "")}`;
    const ts = now();
    const prevTs = Number(entry.sentLearningKeys[key] || 0);
    if (ts - prevTs < 60000) {
      return false;
    }
    entry.sentLearningKeys[key] = ts;

    for (const [k, v] of Object.entries(entry.sentLearningKeys)) {
      if (ts - Number(v || 0) > 10 * 60 * 1000) {
        delete entry.sentLearningKeys[k];
      }
    }
    return true;
  }

  function enqueueLearningTopK(url, entry, label = "pos") {
    if (!entry || !entry.lastInfer) return;
    const eventId = `evt_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const frames = _selectTopKFrames(entry, Number(settings.topKFrames || 3)).slice(0, 12);
    if (!frames.length) {
      const payload = buildLearningPayload(url, entry, label, null, eventId);
      if (_canEnqueueLearningPayload(entry, payload)) {
        enqueueLearningRecord(payload).catch(() => undefined);
      }
      return;
    }
    for (const frame of frames) {
      const payload = buildLearningPayload(url, entry, label, frame, eventId);
      if (_canEnqueueLearningPayload(entry, payload)) {
        enqueueLearningRecord(payload).catch(() => undefined);
      }
    }
  }

  // Phase A: 样本类型分类映射
  function _classifySampleType(label, qualityPass, edgeTags) {
    if (label === "pos") {
      return qualityPass && edgeTags.length === 0 ? "clean_pos" : "edge_pos";
    }
    if (label === "neg") return "hard_neg";
    if (label === "weak_neg") return "neg_aux";
    return "unknown";
  }

  // Phase A: 样本权重映射
  function _getSampleWeight(sampleType) {
    const weights = {
      clean_pos: 1.0,
      edge_pos: 0.3,
      hard_neg: 1.2,
      neg_aux: 0.4,
      unknown: 0.0,
    };
    return weights[sampleType] ?? 1.0;
  }

  function labelFromLevel(level) {
    const lv = Math.max(0, Math.min(4, Number(level || 0)));
    if (lv >= 3) return "pos";
    if (lv <= 1) return "neg";
    return "weak_neg";
  }

  function maybeSetPendingConfirm(url, entry) {
    if (!settings.learningModeEnabled || !settings.askLearningConfirm) return;
    if (!entry?.lastInfer) return;
    if (!Boolean(entry.lastInfer.learning_active)) return;
    if (!Boolean(entry.lastInfer.needs_user_feedback)) return;

    const nowTs = now();
    runtime.promptEvents = runtime.promptEvents.filter((x) => nowTs - Number(x || 0) < 3600 * 1000);
    if (runtime.promptEvents.length >= settings.feedbackBudgetPerHour) return;

    const lastPromptTs = Number(entry.lastConfirmPromptTs || 0);
    if (nowTs - lastPromptTs < settings.feedbackCooldownSeconds * 1000) return;

    const infer = entry.lastInfer || {};
    const hint = String(infer.feedback_hint || "");
    const edgeTags = Array.isArray(infer.edge_tags) ? infer.edge_tags.length : 0;
    const uncertainGap = Math.abs(
      Number(infer.learning_prob_big_calibrated ?? infer.learning_prob_big ?? infer.learning_prob ?? 0) - 0.5
    );
    const hintBase = hint === "override" || hint === "edge_unready" || hint === "drift_degraded"
      ? 3
      : hint === "quality_low"
      ? 2
      : hint === "uncertain"
      ? 1
      : 0;
    let priorityScore = hintBase * 10 + edgeTags * 2 + (1 - Math.min(1, uncertainGap));
    // 边界条件：确保 priorityScore 是有限数值
    if (!Number.isFinite(priorityScore)) {
      priorityScore = 0;
    }
    // clamp 到合理范围
    priorityScore = Math.max(0, Math.min(100, priorityScore));

    if (runtime.pendingConfirm && runtime.pendingConfirm.url === url) return;
    if (
      runtime.pendingConfirm &&
      Number(runtime.pendingConfirm.priorityScore || 0) >= priorityScore
    ) {
      return;
    }

    entry.lastConfirmPromptTs = nowTs;
    runtime.promptEvents.push(nowTs);

    runtime.pendingConfirm = {
      url,
      ts: nowTs,
      prob: Number(entry.lastInfer.learning_prob || 0),
      probExposure: Number(entry.lastInfer.learning_prob_exposure || 0),
      hint: String(entry.lastInfer.feedback_hint || ""),
      shouldLike:
        String(entry.lastInfer.learning_v2_mode || "off") === "shadow"
          ? Boolean(entry.lastInfer.shadow_should_like_v2)
          : Boolean(entry.lastInfer.should_like),
      baseShouldLike: Boolean(entry.lastInfer.base_should_like),
      shadowShouldLikeV2: Boolean(entry.lastInfer.shadow_should_like_v2),
      exposureLikeV2: Number(entry.lastInfer.learning_prob_exposure || 0) >= Number(settings.exposureThreshold || 0.35),
      exposureLikeBase: Number(entry.lastInfer.exposure || 0) >= Number(settings.exposureThreshold || 0.35),
      bigLevel: Math.max(
        0,
        Math.min(
          4,
          Math.round(
            Number(
              entry.lastInfer.learning_prob_big ??
                entry.lastInfer.learning_prob ??
                entry.lastInfer.ratio ??
                0
            ) * 4
          )
        )
      ),
      exposureLevel: Math.max(
        0,
        Math.min(
          4,
          Math.round(
            Number(
              entry.lastInfer.learning_prob_exposure ??
                entry.lastInfer.exposure ??
                0
            ) * 4
          )
        )
      ),
      learningV2Mode: String(entry.lastInfer.learning_v2_mode || "off"),
      priorityScore,
    };
  }

  async function submitLearningConfirm(isAccurate, panel) {
    const pending = runtime.pendingConfirm;
    if (!pending) return;

    const url = String(pending.url || "");
    const entry = perVideoCache[url];
    if (!entry || !entry.lastInfer) {
      runtime.pendingConfirm = null;
      render(panel);
      return;
    }

    const bigSelect = panel.querySelector("[data-bigo=confirmBigLevel]");
    const exposureSelect = panel.querySelector("[data-bigo=confirmExposureLevel]");
    const defaultBigLevel = Math.max(0, Math.min(4, Number(pending.bigLevel ?? 2)));
    const defaultExposureLevel = Math.max(
      0,
      Math.min(4, Number(pending.exposureLevel ?? 2))
    );

    let bigLevel = Number(bigSelect?.value);
    if (!Number.isFinite(bigLevel)) bigLevel = defaultBigLevel;
    bigLevel = Math.max(0, Math.min(4, Math.round(bigLevel)));

    let exposureLevel = Number(exposureSelect?.value);
    if (!Number.isFinite(exposureLevel)) exposureLevel = defaultExposureLevel;
    exposureLevel = Math.max(0, Math.min(4, Math.round(exposureLevel)));

    if (!isAccurate && bigLevel === defaultBigLevel) {
      bigLevel = 4 - defaultBigLevel;
    }
    if (!isAccurate && exposureLevel === defaultExposureLevel) {
      exposureLevel = 4 - defaultExposureLevel;
    }

    const label = labelFromLevel(bigLevel);
    const exposureLabel = labelFromLevel(exposureLevel);

    if (label === "pos") {
      entry.manualLiked = true;
    }

    const payload = buildLearningPayload(url, entry, label);
    payload.source = "confirm";
    payload.confirm_is_accurate = Boolean(isAccurate);
    payload.predicted_like = Boolean(pending.shouldLike);
    payload.predicted_like_base = Boolean(pending.baseShouldLike);
    payload.predicted_exposure_like = Boolean(pending.exposureLikeV2);
    payload.predicted_exposure_like_base = Boolean(pending.exposureLikeBase);
    payload.learning_prob = Number(pending.prob || 0);
    payload.learning_prob_exposure = Number(pending.probExposure || 0);
    payload.big_level = bigLevel;
    payload.exposure_level = exposureLevel;
    payload.exposure_label = exposureLabel;
    payload.learning_v2_mode = String(pending.learningV2Mode || "");
    payload.feedback_hint = String(pending.hint || "");
    await enqueueLearningRecord(payload);
    entry.lastConfirmFeedbackTs = now();
    entry.lastConfirmLabel = label;
    runtime.pendingConfirm = null;
    await persistState();
    await refreshLearningView(panel);
  }

  async function refreshLearningView(panel) {
    try {
      runtime.learningStatus = await apiLearningStatus();
      const mode = String(
        runtime.learningStatus?.learning_v2_mode ||
          runtime.learningStatus?.model?.learning_v2_mode ||
          "off"
      );
      settings.learningV2Enabled = mode !== "off";
      settings.learningV2ShadowOnly = mode === "shadow";
    } catch (_) {
      // ignore
    }

    try {
      const metrics = await apiLearningMetrics();
      runtime.learningMetricsRecent = Array.isArray(metrics?.recent) ? metrics.recent : [];
      if (runtime.learningStatus && metrics?.stats) {
        runtime.learningStatus = {
          ...runtime.learningStatus,
          metrics: metrics.stats,
        };
      }
    } catch (_) {
      // ignore
    }

    try {
      const suggested = await apiLearningSuggestThresholds();
      runtime.learningThresholdSuggestions = suggested?.suggestions || null;
      if (runtime.learningStatus && suggested?.thresholds) {
        runtime.learningStatus = {
          ...runtime.learningStatus,
          thresholds: suggested.thresholds,
        };
      }
    } catch (_) {
      // ignore
    }

    try {
      const audit = await apiLearningAudit();
      runtime.learningAuditRecent = Array.isArray(audit?.recent) ? audit.recent : [];
      if (runtime.learningStatus && audit?.stats) {
        runtime.learningStatus = {
          ...runtime.learningStatus,
          audit: audit.stats,
        };
      }
    } catch (_) {
      // ignore
    }

    render(panel);
  }

  async function applyLearningModeFromSettings(panel) {
    try {
      await apiLearningMode(settings.learningV2Enabled, settings.learningV2ShadowOnly);
      await refreshLearningView(panel);
    } catch (e) {
      setFlashMessage(toErrorMessage(e), "error");
    }
  }

  async function applyLearningABFromSettings(panel) {
    try {
      await apiLearningAB({
        enabled: Boolean(settings.learningABEnabled),
        override_rate: clampNumber(Number(settings.learningABOverrideRate), 0, 1),
      });
      await refreshLearningView(panel);
    } catch (e) {
      setFlashMessage(toErrorMessage(e), "error");
    }
  }

  async function flushLearningQueue() {
    if (runtime.learningQueueProcessing) return;
    runtime.learningQueueProcessing = true;
    try {
      while (learningQueue.length) {
        const first = learningQueue[0];
        try {
          await apiLearningRecord(first);
          learningQueue.shift();
          await persistState();
        } catch (_) {
          break;
        }
      }
    } finally {
      runtime.learningQueueProcessing = false;
    }
  }

  async function enqueueLearningRecord(payload) {
    if (!settings.learningModeEnabled) return;
    learningQueue.push(payload);
    if (learningQueue.length > 100) {
      learningQueue = learningQueue.slice(-100);
    }
    await persistState();
    flushLearningQueue().catch(() => undefined);
  }

  function scheduleLearningFlush() {
    if (runtime.learningFlushTimer) return;
    runtime.learningFlushTimer = setInterval(() => {
      if (!settings.learningModeEnabled) return;
      flushLearningQueue().catch(() => undefined);
    }, 10000);
  }

  function bindManualLikeLearning(panel) {
    const handler = (ev) => {
      if (!settings.learningModeEnabled) return;
      const target = ev.target;
      if (!(target instanceof Element)) return;
      const likeEl = target.closest(
        'div[data-e2e="like-icon"],button[data-e2e="like-icon"],[aria-label*="赞"]'
      );
      if (!likeEl) return;

      const before = isLikeActive(likeEl);
      setTimeout(() => {
        const after = isLikeActive(likeEl);
        if (before || !after) return;

        const url = currentUrl();
        const entry = perVideoCache[url];
        if (!entry || !entry.lastInfer) return;

        const lastTs = Number(entry.lastManualLikeTs || 0);
        const ts = now();
        if (ts - lastTs < 30000) return;
        entry.lastManualLikeTs = ts;
        entry.manualLiked = true;

        _triggerBurstSampling(entry);
        enqueueLearningTopK(url, entry, "pos");
        render(panel);
      }, 160);
    };
    document.addEventListener("click", handler, true);

    const observer = new MutationObserver(() => {
      if (!settings.learningModeEnabled) return;
      const likeEl = findLikeButton();
      if (!likeEl || !isLikeActive(likeEl)) return;

      const url = currentUrl();
      const entry = perVideoCache[url];
      if (!entry || !entry.lastInfer) return;
      const ts = now();
      const lastTs = Number(entry.lastManualLikeTs || 0);
      if (ts - lastTs < 30000) return;
      entry.lastManualLikeTs = ts;
      entry.manualLiked = true;

      _triggerBurstSampling(entry);
      enqueueLearningTopK(url, entry, "pos");
      render(panel);
    });
    observer.observe(document.documentElement, {
      subtree: true,
      attributes: true,
      attributeFilter: ["class", "aria-pressed"],
    });
  }

  function goNext() {
    const video = getVideoEl();
    if (video) video.click();

    try {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", code: "ArrowDown" }));
      window.dispatchEvent(new KeyboardEvent("keyup", { key: "ArrowDown", code: "ArrowDown" }));
    } catch (_) {
      // ignore
    }

    try {
      window.dispatchEvent(new WheelEvent("wheel", { deltaY: 900 }));
    } catch (_) {
      // ignore
    }

    window.scrollBy(0, window.innerHeight);
  }

  function cacheCleanupByHistory(url) {
    if (!videoHistory.length || videoHistory[videoHistory.length - 1] !== url) {
      videoHistory.push(url);
    }
    while (videoHistory.length > 2) {
      const old = videoHistory.shift();
      if (old && perVideoCache[old]) delete perVideoCache[old];
    }
  }

  function cacheCleanupByTtl() {
    const ttlMs = clampNumber(settings.cacheTtlSeconds, 10, 600) * 1000;
    const cutoff = now() - ttlMs;
    for (const [url, entry] of Object.entries(perVideoCache)) {
      if (entry.ts < cutoff) delete perVideoCache[url];
    }
  }

  async function loadState() {
    const data = await chrome.storage.local.get([
      STORAGE_KEYS.settings,
      STORAGE_KEYS.likes,
      STORAGE_KEYS.leaderboard,
      STORAGE_KEYS.learningQueue,
    ]);

    const s = data[STORAGE_KEYS.settings];
    if (s && typeof s === "object") {
      settings = {
        windowSeconds: clampNumber(Number(s.windowSeconds), 2, 20),
        captureIntervalSeconds: clampNumber(Number(s.captureIntervalSeconds), 0.2, 5),
        cacheTtlSeconds: clampNumber(Number(s.cacheTtlSeconds), 10, 600),
        confThreshold: clampNumber(Number(s.confThreshold), 0.0, 1.0),
        nearLargeThreshold: clampNumber(Number(s.nearLargeThreshold), 0.0, 1.0),
        exposureThreshold: clampNumber(Number(s.exposureThreshold), 0.0, 1.0),
        autoActionEnabled: Boolean(s.autoActionEnabled),
        collectFeedbackRoi: Boolean(s.collectFeedbackRoi),
        calibrationEnabled: s.calibrationEnabled !== false,
        calibrationSampleCount: clampNumber(Number(s.calibrationSampleCount), 10, 200),
        minLikeStreak: clampNumber(Number(s.minLikeStreak), 1, 5),
        learningModeEnabled: Boolean(s.learningModeEnabled),
        askLearningConfirm: s.askLearningConfirm !== false,
        feedbackBudgetPerHour: clampNumber(Number(s.feedbackBudgetPerHour), 1, 120),
        feedbackCooldownSeconds: clampNumber(Number(s.feedbackCooldownSeconds), 5, 300),
        learningV2Enabled: Boolean(s.learningV2Enabled),
        learningV2ShadowOnly: s.learningV2ShadowOnly !== false,
        learningABEnabled: Boolean(s.learningABEnabled),
        learningABOverrideRate: clampNumber(Number(s.learningABOverrideRate), 0, 1),
        frameWindowSize: clampNumber(Number(s.frameWindowSize), 8, 24),
        burstFps: clampNumber(Number(s.burstFps), 3, 8),
        burstDurationSec: clampNumber(Number(s.burstDurationSec), 1, 3),
        topKFrames: clampNumber(Number(s.topKFrames), 1, 5),
      };
    }

    const l = data[STORAGE_KEYS.likes];
    likes = Array.isArray(l) ? l : [];

    const lb = data[STORAGE_KEYS.leaderboard];
    leaderboard = Array.isArray(lb) ? lb : [];

    const lq = data[STORAGE_KEYS.learningQueue];
    learningQueue = Array.isArray(lq) ? lq : [];
  }

  async function persistState() {
    await chrome.storage.local.set({
      [STORAGE_KEYS.settings]: settings,
      [STORAGE_KEYS.likes]: likes.slice(-200),
      [STORAGE_KEYS.leaderboard]: leaderboard.slice(0, 200),
      [STORAGE_KEYS.learningQueue]: learningQueue.slice(-100),
    });
  }

  function upsertLeaderboard(entry) {
    const idx = leaderboard.findIndex((x) => x.url === entry.url);
    if (idx >= 0) leaderboard[idx] = { ...leaderboard[idx], ...entry };
    else leaderboard.push(entry);
    leaderboard = leaderboard.slice(-500);
  }

  function sortedBoard() {
    const arr = [...leaderboard];
    if (runtime.board === "exposure") {
      // 露得多榜: 按 exposure 降序
      arr.sort((a, b) => Number(b.maxExposure || 0) - Number(a.maxExposure || 0));
      return arr;
    }
    if (runtime.board === "generous") {
      // 胸大且慷慨榜: 按 total_score 降序
      arr.sort((a, b) => Number(b.maxTotalScore || 0) - Number(a.maxTotalScore || 0));
      return arr;
    }
    // 胸大榜: 按 normalized size_score 降序
    arr.sort((a, b) => Number(b.maxSizeScore || 0) - Number(a.maxSizeScore || 0));
    return arr;
  }

  function recordLike(url, infer, acted) {
    likes.push({
      ts: now(),
      url,
      ratio: Number(infer.ratio || 0),
      exposure: Number(infer.exposure || 0),
      confidence: Number(infer.confidence || 0),
      acted: Boolean(acted),
      device: String(infer.device || ""),
    });
    likes = likes.slice(-200);
  }

  function maybeAutoCalibrate(entry) {
    if (entry.calibrated) return;
    if (!settings.calibrationEnabled) return;
    if (runtime.calibExposure.length < settings.calibrationSampleCount) {
      runtime.calibExposure.push(Number(entry.maxExposure || 0));
      runtime.calibRatio.push(Number(entry.maxSizeScore || 0));
      entry.calibrated = true;
    }
    if (runtime.calibExposure.length === settings.calibrationSampleCount) {
      settings.exposureThreshold = clampNumber(percentile(runtime.calibExposure, 85), 0.05, 0.95);
      settings.nearLargeThreshold = clampNumber(percentile(runtime.calibRatio, 70), 0.2, 0.9);
      settings.calibrationEnabled = false;
    }
  }

  function render(panel) {
    const status = panel.querySelector("[data-bigo=status]");
    const learningStatus = panel.querySelector("[data-bigo=learningStatus]");
    const metricsSummary = panel.querySelector("[data-bigo=metricsSummary]");
    const thresholdSummary = panel.querySelector("[data-bigo=thresholdSummary]");
    const confirmRecent = panel.querySelector("[data-bigo=confirmRecent]");
    const auditRecent = panel.querySelector("[data-bigo=auditRecent]");
    const confirmBox = panel.querySelector("[data-bigo=confirmBox]");
    const confirmText = panel.querySelector("[data-bigo=confirmText]");
    const confirmBigLevel = panel.querySelector("[data-bigo=confirmBigLevel]");
    const confirmExposureLevel = panel.querySelector("[data-bigo=confirmExposureLevel]");
    const likesBox = panel.querySelector("[data-bigo=likes]");
    const boardBox = panel.querySelector("[data-bigo=leaderboard]");
    const boardTitle = panel.querySelector("[data-bigo=boardTitle]");
    const flash = panel.querySelector("[data-bigo=flash]");
    if (!status || !likesBox || !boardBox || !boardTitle) return;

    status.textContent = runtime.running ? "运行中" : "已停止";
    if (flash) {
      const msg = runtime.flash;
      const active = msg && now() - Number(msg.ts || 0) <= 6000;
      flash.textContent = active ? String(msg.text || "") : "";
      const level = active ? String(msg.level || "info") : "info";
      flash.style.color = level === "error" ? "#f87171" : level === "success" ? "#34d399" : "#93c5fd";
    }
    if (learningStatus) {
      const s = runtime.learningStatus;
      const pos = Number(s?.stats?.samples_pos || 0);
      const neg = Number(s?.stats?.samples_neg || 0);
      const weakNeg = Number(s?.stats?.samples_weak_neg || 0);
      const active = Boolean(s?.model?.active);
      const activeExp = Boolean(s?.model_exposure?.active);
      const v2 = Boolean(s?.learning_v2_enabled);
      const v2Mode = String(s?.learning_v2_mode || s?.model?.learning_v2_mode || "off");
      const precision = Number(s?.metrics?.overall_precision || 0);
      const promptUsed = Number(s?.model?.prompt_used_last_hour || 0);
      const promptBudget = Number(s?.model?.prompt_budget_per_hour || 0);
      const driftDegraded = Boolean(s?.drift?.degraded);
      const driftReason = String(s?.drift?.reason || "");
      const driftText = driftDegraded ? `degraded(${driftReason || "unknown"})` : "ok";
      const abEnabled = Boolean(s?.ab?.enabled);
      const abRate = Number(s?.ab?.override_rate || 0);
      learningStatus.textContent = `学习:${settings.learningModeEnabled ? "ON" : "OFF"} v2=${v2 ? v2Mode : "off"} ab=${abEnabled ? "on" : "off"}@${abRate.toFixed(2)} pos=${pos} neg=${neg} weak=${weakNeg} queue=${learningQueue.length} big=${active ? "active" : "inactive"} exp=${activeExp ? "active" : "inactive"} p=${precision.toFixed(2)} prompt=${promptUsed}/${promptBudget} drift=${driftText}`;
    }

    if (thresholdSummary) {
      const s = runtime.learningStatus;
      const t = s?.thresholds || {};
      const sug = runtime.learningThresholdSuggestions || {};

      const bigCurrent = Number(t.big_override_prob);
      const expCurrent = Number(t.exposure_override_prob);
      const lowCurrent = Number(t.uncertain_low);
      const highCurrent = Number(t.uncertain_high);

      const bigSug = Number(sug?.big?.recommended_override_prob);
      const expSug = Number(sug?.exposure?.recommended_override_prob);

      const bigCurrentTxt = Number.isFinite(bigCurrent) ? bigCurrent.toFixed(2) : "auto";
      const expCurrentTxt = Number.isFinite(expCurrent) ? expCurrent.toFixed(2) : "auto";
      const lowCurrentTxt = Number.isFinite(lowCurrent) ? lowCurrent.toFixed(2) : "0.40";
      const highCurrentTxt = Number.isFinite(highCurrent) ? highCurrent.toFixed(2) : "0.60";

      const bigSugTxt = Number.isFinite(bigSug) ? bigSug.toFixed(2) : "-";
      const expSugTxt = Number.isFinite(expSug) ? expSug.toFixed(2) : "-";

      thresholdSummary.textContent = `阈值: 当前 big=${bigCurrentTxt} exp=${expCurrentTxt} uncertain=[${lowCurrentTxt},${highCurrentTxt}] 建议 big=${bigSugTxt} exp=${expSugTxt}`;
    }

    if (metricsSummary) {
      const s = runtime.learningStatus;
      const m = s?.metrics || {};
      metricsSummary.textContent = `指标: overall=${Number(m.overall_precision || 0).toFixed(2)} override=${Number(m.override_precision || 0).toFixed(2)} uncertain=${Number(m.uncertain_precision || 0).toFixed(2)} shadowWins=${Number(m.shadow_v2_win_rate || 0).toFixed(2)} replayAvg=${Number(m.avg_replay_used || 0).toFixed(1)} bigAvg=${Number(m.avg_big_level || 0).toFixed(1)} expAvg=${Number(m.avg_exposure_level || 0).toFixed(1)} confirm=${Number(m.confirm_events || 0)}`;
    }

    if (confirmRecent) {
      const rows = Array.isArray(runtime.learningMetricsRecent)
        ? runtime.learningMetricsRecent
        : [];
      const html = rows
        .slice(-10)
        .reverse()
        .map((r) => {
          const dt = new Date(Number(r.ts || 0)).toLocaleString();
          const hint = String(r.feedback_hint || "-");
          const acc = r.confirm_is_accurate === true ? "准" : r.confirm_is_accurate === false ? "不准" : "-";
          const lbl = String(r.label || "");
          const bigLv = Number(r.big_level);
          const expLv = Number(r.exposure_level);
          const p = Number(r.learning_prob || 0).toFixed(2);
          return `<div class="bigo-item"><div>${dt} hint=${hint} p=${p} 反馈=${acc} label=${lbl} bigLv=${Number.isFinite(bigLv) && bigLv >= 0 ? bigLv : "-"} expLv=${Number.isFinite(expLv) && expLv >= 0 ? expLv : "-"}</div></div>`;
        })
        .join("");
      confirmRecent.innerHTML = html || `<div class="bigo-item"><div>暂无确认记录</div></div>`;
    }

    if (auditRecent) {
      const rows = Array.isArray(runtime.learningAuditRecent)
        ? runtime.learningAuditRecent
        : [];
      const html = rows
        .slice(-10)
        .reverse()
        .map((r) => {
          const dt = new Date(Number(r.ts || 0)).toLocaleString();
          const action = String(r.action || "-");
          const detail = r.detail && typeof r.detail === "object" ? JSON.stringify(r.detail) : "{}";
          return `<div class="bigo-item"><div>${dt} action=${action} detail=${detail}</div></div>`;
        })
        .join("");
      auditRecent.innerHTML = html || `<div class="bigo-item"><div>暂无审计记录</div></div>`;
    }

    if (confirmBox && confirmText) {
      const pending = runtime.pendingConfirm;
      if (
        pending &&
        settings.learningModeEnabled &&
        settings.askLearningConfirm &&
        perVideoCache[pending.url]
      ) {
        confirmBox.style.display = "flex";
        if (confirmBigLevel) {
          confirmBigLevel.value = String(
            Math.max(0, Math.min(4, Number(pending.bigLevel ?? 2)))
          );
        }
        if (confirmExposureLevel) {
          confirmExposureLevel.value = String(
            Math.max(0, Math.min(4, Number(pending.exposureLevel ?? 2)))
          );
        }
        const hint =
          pending.hint === "override"
            ? "（模型覆盖）"
            : pending.hint === "quality_low"
              ? "（低质量样本）"
              : "（模型不确定）";
        const modeTag = pending.learningV2Mode === "shadow" ? "[影子评估]" : "";
        const action = pending.shouldLike ? "要点赞" : "不要点赞";
        const pBig = Number(pending.prob || 0).toFixed(2);
        const pExp = Number(pending.probExposure || 0).toFixed(2);
        confirmText.textContent = `这次识别${hint}${modeTag}：模型判定“${action}”（胸大p=${pBig} 露出p=${pExp}），请确认是否准确`;
      } else {
        if (pending && !perVideoCache[pending.url]) {
          runtime.pendingConfirm = null;
        }
        confirmBox.style.display = "none";
      }
    }

    const body = panel.querySelector(".bigo-body");
    if (body) body.style.display = runtime.minimized ? "none" : "block";

    const boardName =
      runtime.board === "exposure" ? "露得多榜" : runtime.board === "generous" ? "富有慷慨榜" : "胸大榜";
    boardTitle.textContent = `${boardName}（漏得多 missFrames 仅作辅助）`;

    likesBox.innerHTML = likes
      .slice(-10)
      .reverse()
      .map((r) => {
        const date = new Date(r.ts).toLocaleString();
        const acted = r.acted ? "已自动执行" : "仅提示";
        return `<div class="bigo-item"><div>${date} ratio=${Number(r.ratio).toFixed(2)} exposure=${Number(r.exposure).toFixed(2)} ${acted}</div><a href="${r.url}" target="_blank" rel="noreferrer">${r.url}</a></div>`;
      })
      .join("");

    boardBox.innerHTML = sortedBoard()
      .slice(0, 10)
      .map((r, i) => {
        return `<div class="bigo-item"><div>#${i + 1} ratio=${Number(r.maxRatio || 0).toFixed(2)} sizeScore=${Number(r.maxSizeScore || 0).toFixed(2)} totalScore=${Number(r.maxTotalScore || 0).toFixed(2)} exposure=${Number(r.maxExposure || 0).toFixed(2)} generous=${Number(r.generousScore || 0).toFixed(2)} miss=${Number(r.missFrames || 0)} frames=${Number(r.frames || 0)}</div><a href="${r.url}" target="_blank" rel="noreferrer">${r.url}</a></div>`;
      })
      .join("");
  }

  async function submitFeedback(label, panel) {
    const url = currentUrl();
    const entry = perVideoCache[url];
    if (!entry || !entry.lastInfer) {
      setFlashMessage("当前视频还没有检测结果", "error");
      return;
    }

    try {
      await apiFeedback({
        url,
        label,
        ratio: Number(entry.lastInfer.ratio || 0),
        exposure: Number(entry.lastInfer.exposure || 0),
        confidence: Number(entry.lastInfer.confidence || 0),
        save_roi: Boolean(settings.collectFeedbackRoi),
        image_base64: settings.collectFeedbackRoi ? entry.lastFrameB64 || null : null,
        chest_roi: entry.lastInfer.chest_roi || null,
      });
      setFlashMessage("反馈已提交", "success");
      render(panel);
    } catch (e) {
      setFlashMessage(toErrorMessage(e), "error");
    }
  }

  async function exportFeedback() {
    try {
      const blob = await apiExportBlob();
      downloadBlob(blob, "feedback_dataset.zip");
      setFlashMessage("反馈数据导出成功", "success");
    } catch (e) {
      setFlashMessage(toErrorMessage(e), "error");
    }
  }

  function mountPanel() {
    const panel = document.createElement("div");
    panel.className = "bigo-panel";
    panel.innerHTML = `
      <header>
        <div class="bigo-title">BigO</div>
        <div>
          <span data-bigo="status">已停止</span>
          <button data-bigo="toggle" style="margin-left:8px;">-</button>
        </div>
      </header>
      <div class="bigo-body">
        <div class="bigo-row bigo-actions">
          <button class="primary" data-bigo="start">Start</button>
          <button data-bigo="stop">Stop</button>
          <button data-bigo="health">Health</button>
        </div>
        <div class="bigo-row">
          <small data-bigo="flash"></small>
        </div>

        <div class="bigo-row">
          <label>窗口秒数</label>
          <input data-bigo="windowSeconds" type="number" min="2" max="20" step="1" />
        </div>
        <div class="bigo-row">
          <label>截图间隔(s)</label>
          <input data-bigo="captureInterval" type="number" min="0.2" max="5" step="0.1" />
        </div>
        <div class="bigo-row">
          <label>缓存TTL(s)</label>
          <input data-bigo="cacheTtl" type="number" min="10" max="600" step="5" />
        </div>
        <div class="bigo-row">
          <label>置信度阈值</label>
          <input data-bigo="conf" type="number" min="0" max="1" step="0.05" />
        </div>
        <div class="bigo-row">
          <label>近阈值(漏得多)</label>
          <input data-bigo="nearLarge" type="number" min="0" max="1" step="0.01" />
        </div>
        <div class="bigo-row">
          <label>暴露阈值</label>
          <input data-bigo="exposure" type="number" min="0" max="1" step="0.01" />
        </div>
        <div class="bigo-row">
          <label>自动动作</label>
          <input data-bigo="autoAction" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>反馈保存ROI</label>
          <input data-bigo="collectRoi" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>连续命中帧数</label>
          <input data-bigo="streak" type="number" min="1" max="5" step="1" />
        </div>
        <div class="bigo-row">
          <label>学习模式</label>
          <input data-bigo="learningMode" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>咨询学习反馈</label>
          <input data-bigo="askLearningConfirm" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>学习V2(embedding)</label>
          <input data-bigo="learningV2Enabled" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>V2影子模式</label>
          <input data-bigo="learningV2Shadow" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>A/B分流</label>
          <input data-bigo="learningABEnabled" type="checkbox" />
        </div>
        <div class="bigo-row">
          <label>A/B覆盖比例</label>
          <input data-bigo="learningABRate" type="number" min="0" max="1" step="0.05" />
        </div>
        <div class="bigo-row">
          <label>每小时反馈预算</label>
          <input data-bigo="feedbackBudget" type="number" min="1" max="120" step="1" />
        </div>
        <div class="bigo-row">
          <label>反馈冷却(s)</label>
          <input data-bigo="feedbackCooldown" type="number" min="5" max="300" step="1" />
        </div>
        <div class="bigo-row">
          <small data-bigo="learningStatus">学习: OFF</small>
        </div>
        <div class="bigo-row">
          <small data-bigo="metricsSummary">指标: overall=0.00 override=0.00 uncertain=0.00</small>
        </div>
        <div class="bigo-row">
          <small data-bigo="thresholdSummary">阈值: 当前 big=auto exp=auto uncertain=[0.40,0.60] 建议 big=- exp=-</small>
        </div>
        <div class="bigo-row" data-bigo="confirmBox" style="display:none; align-items:flex-start; flex-direction:column; gap:6px;">
          <small data-bigo="confirmText">这次识别是否准确？</small>
          <div class="bigo-row" style="margin:0; width:100%;">
            <label>胸大等级(0-4)</label>
            <select data-bigo="confirmBigLevel">
              <option value="0">0</option>
              <option value="1">1</option>
              <option value="2">2</option>
              <option value="3">3</option>
              <option value="4">4</option>
            </select>
          </div>
          <div class="bigo-row" style="margin:0; width:100%;">
            <label>露出等级(0-4)</label>
            <select data-bigo="confirmExposureLevel">
              <option value="0">0</option>
              <option value="1">1</option>
              <option value="2">2</option>
              <option value="3">3</option>
              <option value="4">4</option>
            </select>
          </div>
          <div class="bigo-actions">
            <button data-bigo="confirmYes">准确</button>
            <button data-bigo="confirmNo">不准确</button>
          </div>
        </div>
        <div class="bigo-row bigo-actions">
          <button data-bigo="learningRefresh">学习状态</button>
          <button data-bigo="learningReset">清空学习</button>
          <button data-bigo="learningRollback">回滚模型</button>
          <button data-bigo="learningApplySuggest">应用个性阈值</button>
          <button data-bigo="learningExport">导出学习zip</button>
          <button data-bigo="learningMetricsExport">导出指标zip</button>
          <button data-bigo="learningAuditExport">导出审计zip</button>
        </div>

        <div class="bigo-section">
          <div style="font-weight:700; margin-bottom:6px;">最近确认（最多10条）</div>
          <div class="bigo-list" data-bigo="confirmRecent"></div>
        </div>

        <div class="bigo-section">
          <div style="font-weight:700; margin-bottom:6px;">最近审计（最多10条）</div>
          <div class="bigo-list" data-bigo="auditRecent"></div>
        </div>

        <div class="bigo-row bigo-actions">
          <button data-bigo="boardChest">胸大榜</button>
          <button data-bigo="boardExposure">露得多榜</button>
          <button data-bigo="boardGenerous">富有慷慨榜</button>
        </div>

        <div class="bigo-section">
          <div style="font-weight:700; margin-bottom:6px;">点赞记录（最近10条）</div>
          <div class="bigo-list" data-bigo="likes"></div>
        </div>

        <div class="bigo-section">
          <div data-bigo="boardTitle" style="font-weight:700; margin-bottom:6px;">胸大榜</div>
          <div class="bigo-list" data-bigo="leaderboard"></div>
        </div>

        <div class="bigo-section">
          <div style="font-weight:700; margin-bottom:6px;">反馈</div>
          <div class="bigo-row bigo-actions">
            <button data-bigo="fbChest">胸大</button>
            <button data-bigo="fbExpose">露得多</button>
            <button data-bigo="fbBoth">都有</button>
            <button data-bigo="fbNeither">都不是</button>
          </div>
          <div class="bigo-row bigo-actions">
            <button data-bigo="suggest">阈值建议</button>
            <button data-bigo="export">导出反馈zip</button>
          </div>
        </div>
      </div>
    `;

    document.documentElement.appendChild(panel);
    runtime.panel = panel;

    const w = panel.querySelector("[data-bigo=windowSeconds]");
    const i = panel.querySelector("[data-bigo=captureInterval]");
    const ttl = panel.querySelector("[data-bigo=cacheTtl]");
    const conf = panel.querySelector("[data-bigo=conf]");
    const near = panel.querySelector("[data-bigo=nearLarge]");
    const ex = panel.querySelector("[data-bigo=exposure]");
    const autoAction = panel.querySelector("[data-bigo=autoAction]");
    const collectRoi = panel.querySelector("[data-bigo=collectRoi]");
    const streak = panel.querySelector("[data-bigo=streak]");
    const learningMode = panel.querySelector("[data-bigo=learningMode]");
    const askLearningConfirm = panel.querySelector("[data-bigo=askLearningConfirm]");
    const learningV2Enabled = panel.querySelector("[data-bigo=learningV2Enabled]");
    const learningV2Shadow = panel.querySelector("[data-bigo=learningV2Shadow]");
    const learningABEnabled = panel.querySelector("[data-bigo=learningABEnabled]");
    const learningABRate = panel.querySelector("[data-bigo=learningABRate]");
    const feedbackBudget = panel.querySelector("[data-bigo=feedbackBudget]");
    const feedbackCooldown = panel.querySelector("[data-bigo=feedbackCooldown]");

    if (w) w.value = String(settings.windowSeconds);
    if (i) i.value = String(settings.captureIntervalSeconds);
    if (ttl) ttl.value = String(settings.cacheTtlSeconds);
    if (conf) conf.value = String(settings.confThreshold);
    if (near) near.value = String(settings.nearLargeThreshold);
    if (ex) ex.value = String(settings.exposureThreshold);
    if (autoAction) autoAction.checked = settings.autoActionEnabled;
    if (collectRoi) collectRoi.checked = settings.collectFeedbackRoi;
    if (streak) streak.value = String(settings.minLikeStreak);
    if (learningMode) learningMode.checked = settings.learningModeEnabled;
    if (askLearningConfirm) askLearningConfirm.checked = settings.askLearningConfirm;
    if (learningV2Enabled) learningV2Enabled.checked = settings.learningV2Enabled;
    if (learningV2Shadow) learningV2Shadow.checked = settings.learningV2ShadowOnly;
    if (learningABEnabled) learningABEnabled.checked = settings.learningABEnabled;
    if (learningABRate) learningABRate.value = String(settings.learningABOverrideRate);
    if (feedbackBudget) feedbackBudget.value = String(settings.feedbackBudgetPerHour);
    if (feedbackCooldown) feedbackCooldown.value = String(settings.feedbackCooldownSeconds);

    panel.querySelector("[data-bigo=toggle]")?.addEventListener("click", () => {
      runtime.minimized = !runtime.minimized;
      render(panel);
    });

    panel.querySelector("[data-bigo=start]")?.addEventListener("click", () => startLoop(panel));
    panel.querySelector("[data-bigo=stop]")?.addEventListener("click", () => stopLoop(panel));
    panel.querySelector("[data-bigo=health]")?.addEventListener("click", async () => {
      try {
        const h = await apiHealth();
        setFlashMessage(`API正常，device=${h.device}`, "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=boardChest]")?.addEventListener("click", () => {
      runtime.board = "chest";
      render(panel);
    });
    panel.querySelector("[data-bigo=boardExposure]")?.addEventListener("click", () => {
      runtime.board = "exposure";
      render(panel);
    });
    panel.querySelector("[data-bigo=boardGenerous]")?.addEventListener("click", () => {
      runtime.board = "generous";
      render(panel);
    });

    panel.querySelector("[data-bigo=fbChest]")?.addEventListener("click", () => submitFeedback("chest_big", panel));
    panel.querySelector("[data-bigo=fbExpose]")?.addEventListener("click", () => submitFeedback("exposed", panel));
    panel.querySelector("[data-bigo=fbBoth]")?.addEventListener("click", () => submitFeedback("both", panel));
    panel.querySelector("[data-bigo=fbNeither]")?.addEventListener("click", () => submitFeedback("neither", panel));

    panel.querySelector("[data-bigo=suggest]")?.addEventListener("click", async () => {
      try {
        const s = await apiSuggest();
        settings.nearLargeThreshold = clampNumber(Number(s.near_large_threshold), 0, 1);
        settings.exposureThreshold = clampNumber(Number(s.exposure_threshold), 0, 1);
        if (near) near.value = String(settings.nearLargeThreshold);
        if (ex) ex.value = String(settings.exposureThreshold);
        await persistState();
        render(panel);
        setFlashMessage(
          `建议阈值已应用: near=${settings.nearLargeThreshold.toFixed(2)} exposure=${settings.exposureThreshold.toFixed(2)}`,
          "success"
        );
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=export]")?.addEventListener("click", exportFeedback);

    panel.querySelector("[data-bigo=learningRefresh]")?.addEventListener("click", async () => {
      try {
        await refreshLearningView(panel);
        setFlashMessage("学习状态已刷新", "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=learningReset]")?.addEventListener("click", async () => {
      try {
        await apiLearningReset();
        learningQueue = [];
        await persistState();
        runtime.learningMetricsRecent = [];
        runtime.learningAuditRecent = [];
        runtime.learningThresholdSuggestions = null;
        await refreshLearningView(panel);
        setFlashMessage("学习数据已清空", "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=learningRollback]")?.addEventListener("click", async () => {
      try {
        const res = await apiLearningRollback();
        await refreshLearningView(panel);
        const rb = Boolean(res?.rolled_back);
        const rbe = Boolean(res?.rolled_back_exposure);
        setFlashMessage(`回滚完成: big=${rb ? "ok" : "skip"} exp=${rbe ? "ok" : "skip"}`, "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel
      .querySelector("[data-bigo=learningApplySuggest]")
      ?.addEventListener("click", async () => {
        try {
          const suggested = await apiLearningSuggestThresholds();
          const big = Number(suggested?.suggestions?.big?.recommended_override_prob);
          const exp = Number(suggested?.suggestions?.exposure?.recommended_override_prob);
          const lowBig = Number(suggested?.suggestions?.big?.recommended_uncertain_low);
          const lowExp = Number(suggested?.suggestions?.exposure?.recommended_uncertain_low);
          const highBig = Number(suggested?.suggestions?.big?.recommended_uncertain_high);
          const highExp = Number(suggested?.suggestions?.exposure?.recommended_uncertain_high);

          const payload = {};
          if (Number.isFinite(big)) payload.big_override_prob = clampNumber(big, 0.5, 0.99);
          if (Number.isFinite(exp)) payload.exposure_override_prob = clampNumber(exp, 0.5, 0.99);

          const lows = [lowBig, lowExp].filter((x) => Number.isFinite(x));
          const highs = [highBig, highExp].filter((x) => Number.isFinite(x));
          if (lows.length) payload.uncertain_low = clampNumber(Math.min(...lows), 0, 1);
          if (highs.length) payload.uncertain_high = clampNumber(Math.max(...highs), 0, 1);

          await apiLearningThresholds(payload);
          await refreshLearningView(panel);
          setFlashMessage("个性阈值建议已应用", "success");
        } catch (e) {
          setFlashMessage(toErrorMessage(e), "error");
        }
      });

    panel.querySelector("[data-bigo=learningExport]")?.addEventListener("click", async () => {
      try {
        const blob = await apiLearningExportBlob();
        downloadBlob(blob, "learning_dataset.zip");
        setFlashMessage("学习数据导出成功", "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel
      .querySelector("[data-bigo=learningMetricsExport]")
      ?.addEventListener("click", async () => {
        try {
          const blob = await apiLearningMetricsExportBlob();
          downloadBlob(blob, "learning_metrics.zip");
          setFlashMessage("学习指标导出成功", "success");
        } catch (e) {
          setFlashMessage(toErrorMessage(e), "error");
        }
      });

    panel
      .querySelector("[data-bigo=learningAuditExport]")
      ?.addEventListener("click", async () => {
        try {
          const blob = await apiLearningAuditExportBlob();
          downloadBlob(blob, "learning_audit.zip");
          setFlashMessage("学习审计导出成功", "success");
        } catch (e) {
          setFlashMessage(toErrorMessage(e), "error");
        }
      });

    panel.querySelector("[data-bigo=confirmYes]")?.addEventListener("click", async () => {
      try {
        await submitLearningConfirm(true, panel);
        setFlashMessage("反馈已记录（准确）", "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=confirmNo]")?.addEventListener("click", async () => {
      try {
        await submitLearningConfirm(false, panel);
        setFlashMessage("反馈已记录（不准确）", "success");
      } catch (e) {
        setFlashMessage(toErrorMessage(e), "error");
      }
    });

    function updateSettingsFromInputs() {
      settings.windowSeconds = clampNumber(Number(w?.value), 2, 20);
      settings.captureIntervalSeconds = clampNumber(Number(i?.value), 0.2, 5);
      settings.cacheTtlSeconds = clampNumber(Number(ttl?.value), 10, 600);
      settings.confThreshold = clampNumber(Number(conf?.value), 0, 1);
      settings.nearLargeThreshold = clampNumber(Number(near?.value), 0, 1);
      settings.exposureThreshold = clampNumber(Number(ex?.value), 0, 1);
      settings.autoActionEnabled = Boolean(autoAction?.checked);
      settings.collectFeedbackRoi = Boolean(collectRoi?.checked);
      settings.minLikeStreak = clampNumber(Number(streak?.value), 1, 5);
      settings.learningModeEnabled = Boolean(learningMode?.checked);
      settings.askLearningConfirm = Boolean(askLearningConfirm?.checked);
      settings.learningV2Enabled = Boolean(learningV2Enabled?.checked);
      settings.learningV2ShadowOnly = Boolean(learningV2Shadow?.checked);
      settings.learningABEnabled = Boolean(learningABEnabled?.checked);
      settings.learningABOverrideRate = clampNumber(Number(learningABRate?.value), 0, 1);
      settings.feedbackBudgetPerHour = clampNumber(Number(feedbackBudget?.value), 1, 120);
      settings.feedbackCooldownSeconds = clampNumber(Number(feedbackCooldown?.value), 5, 300);
      if (!settings.learningModeEnabled || !settings.askLearningConfirm) {
        runtime.pendingConfirm = null;
      }
      persistState().catch(() => undefined);
    }

    w?.addEventListener("change", updateSettingsFromInputs);
    i?.addEventListener("change", updateSettingsFromInputs);
    ttl?.addEventListener("change", updateSettingsFromInputs);
    conf?.addEventListener("change", updateSettingsFromInputs);
    near?.addEventListener("change", updateSettingsFromInputs);
    ex?.addEventListener("change", updateSettingsFromInputs);
    autoAction?.addEventListener("change", updateSettingsFromInputs);
    collectRoi?.addEventListener("change", updateSettingsFromInputs);
    streak?.addEventListener("change", updateSettingsFromInputs);
    askLearningConfirm?.addEventListener("change", updateSettingsFromInputs);
    learningV2Enabled?.addEventListener("change", updateSettingsFromInputs);
    learningV2Shadow?.addEventListener("change", updateSettingsFromInputs);
    learningABEnabled?.addEventListener("change", updateSettingsFromInputs);
    learningABRate?.addEventListener("change", updateSettingsFromInputs);
    feedbackBudget?.addEventListener("change", updateSettingsFromInputs);
    feedbackCooldown?.addEventListener("change", updateSettingsFromInputs);
    learningMode?.addEventListener("change", async () => {
      updateSettingsFromInputs();
      try {
        await apiLearningEnable(settings.learningModeEnabled);
        await refreshLearningView(panel);
      } catch (_) {
        // ignore
      }
      render(panel);
    });

    learningV2Enabled?.addEventListener("change", async () => {
      updateSettingsFromInputs();
      await applyLearningModeFromSettings(panel);
    });

    learningV2Shadow?.addEventListener("change", async () => {
      updateSettingsFromInputs();
      await applyLearningModeFromSettings(panel);
    });

    learningABEnabled?.addEventListener("change", async () => {
      updateSettingsFromInputs();
      await applyLearningABFromSettings(panel);
    });

    learningABRate?.addEventListener("change", async () => {
      updateSettingsFromInputs();
      await applyLearningABFromSettings(panel);
    });

    bindManualLikeLearning(panel);
    scheduleLearningFlush();

    render(panel);
    return panel;
  }

  async function processOneVideo(signal, panel) {
    const url = currentUrl();
    cacheCleanupByHistory(url);
    cacheCleanupByTtl();

    const entry =
      perVideoCache[url] ||
      {
        url,
        ts: now(),
        maxRatio: 0,
        maxSizeScore: 0,
        maxTotalScore: 0,
        maxExposure: 0,
        generousScore: 0,
        frames: 0,
        missFrames: 0,
        lastInfer: null,
        lastFrameB64: null,
        hitStreak: 0,
        calibrated: false,
        manualLiked: false,
        weakNegSent: false,
        // Phase A: 帧事件窗口 (环形缓冲区)
        frameWindow: [],           // 存储最近 N 帧的 {ts, infer, frameB64}
        frameWindowIndex: 0,       // 环形缓冲当前索引
        burstMode: false,          // 是否处于 burst 采样模式
        burstStartTs: 0,           // burst 开始时间戳
        burstCount: 0,
        lastBurstTs: 0,
        sentLearningKeys: {},
      };
    perVideoCache[url] = entry;

    const start = performance.now();
    while (performance.now() - start < settings.windowSeconds * 1000) {
      const t0 = performance.now();

      const frameB64 = captureFrameBase64();
      if (!frameB64) {
        await sleep(200, signal);
        continue;
      }

      let infer;
      try {
        infer = await apiInfer(frameB64, signal, url);
        await apiHeartbeat();
      } catch (_) {
        await sleep(500, signal);
        continue;
      }

      entry.ts = now();
      entry.frames += 1;
      entry.maxRatio = Math.max(entry.maxRatio, Number(infer.ratio || 0));
      entry.maxSizeScore = Math.max(entry.maxSizeScore, Number(infer.size_score || 0));
      entry.maxTotalScore = Math.max(entry.maxTotalScore, Number(infer.total_score || 0));
      entry.maxExposure = Math.max(entry.maxExposure, Number(infer.exposure || 0));
      entry.generousScore = entry.maxSizeScore * entry.maxExposure;
      entry.lastInfer = infer;
      entry.lastFrameB64 = frameB64;
      
      // Phase A: 更新帧事件窗口 (环形缓冲区)
      _updateFrameWindow(entry, infer, frameB64);
      
      maybeSetPendingConfirm(url, entry);

      if (Boolean(infer.needs_user_feedback)) {
        _triggerBurstSampling(entry);
      }

      if (
        Number(infer.ratio || 0) >= settings.nearLargeThreshold &&
        !Boolean(infer.should_like)
      ) {
        entry.missFrames += 1;
      }

      upsertLeaderboard({
        url,
        ts: entry.ts,
        maxRatio: entry.maxRatio,
        maxSizeScore: entry.maxSizeScore,
        maxTotalScore: entry.maxTotalScore,
        maxExposure: entry.maxExposure,
        generousScore: entry.generousScore,
        frames: entry.frames,
        missFrames: entry.missFrames,
      });
      maybeAutoCalibrate(entry);

      if (Boolean(infer.should_like)) {
        entry.hitStreak += 1;
      } else {
        entry.hitStreak = 0;
      }

      if (entry.hitStreak >= settings.minLikeStreak) {
        let acted = false;
        if (settings.autoActionEnabled) {
          acted = clickLike();
          if (acted) goNext();
        }
        recordLike(url, infer, acted);
        await persistState();
        render(panel);
        if (acted) {
          maybeAutoCalibrate(entry);
          return;
        }
      }

      render(panel);
      if (entry.burstMode && now() - Number(entry.burstStartTs || 0) >= Number(settings.burstDurationSec || 2) * 1000) {
        entry.burstMode = false;
      }

      const inferMs = performance.now() - t0;
      let intervalSec = Number(settings.captureIntervalSeconds || 1.0);
      if (entry.burstMode) {
        const burstFps = Math.max(1, Number(settings.burstFps || 5));
        intervalSec = 1.0 / burstFps;
      }
      const waitMs = Math.max(0, intervalSec * 1000 - inferMs);
      await sleep(waitMs, signal);
    }

    maybeAutoCalibrate(entry);
    if (
      settings.learningModeEnabled &&
      !entry.manualLiked &&
      !entry.weakNegSent &&
      entry.lastInfer &&
      videoHistory.length % 5 === 0
    ) {
      entry.weakNegSent = true;
      const payload = buildLearningPayload(url, entry, "weak_neg");
      if (_canEnqueueLearningPayload(entry, payload)) {
        enqueueLearningRecord(payload).catch(() => undefined);
      }
    }
    goNext();
  }

  async function loop(panel) {
    runtime.abort = new AbortController();
    const signal = runtime.abort.signal;
    while (runtime.running) {
      await processOneVideo(signal, panel);
      await sleep(350, signal);
    }
  }

  function startLoop(panel) {
    if (runtime.running) return;
    runtime.running = true;
    render(panel);
    loop(panel).catch(() => undefined);
  }

  async function stopLoop(panel) {
    runtime.running = false;
    runtime.abort?.abort();

    try {
      await apiCleanup();
    } catch (_) {
      // ignore
    }
    try {
      await apiShutdown();
    } catch (_) {
      // ignore
    }

    render(panel);
  }

  window.addEventListener("beforeunload", () => {
    if (!runtime.running) return;
    runtime.running = false;
    runtime.abort?.abort();
    apiCleanup().catch(() => undefined);
    apiShutdown().catch(() => undefined);
  });

  (async () => {
    await loadState();
    try {
      const health = await apiHealth();
      runtime.apiToken = String(health.control_token || "");
      try {
        await apiLearningEnable(settings.learningModeEnabled);
        await apiLearningMode(settings.learningV2Enabled, settings.learningV2ShadowOnly);
        await apiLearningAB({
          enabled: Boolean(settings.learningABEnabled),
          override_rate: clampNumber(Number(settings.learningABOverrideRate), 0, 1),
        });
        runtime.learningStatus = await apiLearningStatus();
        try {
          const metrics = await apiLearningMetrics();
          runtime.learningMetricsRecent = Array.isArray(metrics?.recent) ? metrics.recent : [];
          if (runtime.learningStatus && metrics?.stats) {
            runtime.learningStatus = {
              ...runtime.learningStatus,
              metrics: metrics.stats,
            };
          }
        } catch (_) {
          runtime.learningMetricsRecent = [];
        }
        try {
          const suggested = await apiLearningSuggestThresholds();
          runtime.learningThresholdSuggestions = suggested?.suggestions || null;
          if (runtime.learningStatus && suggested?.thresholds) {
            runtime.learningStatus = {
              ...runtime.learningStatus,
              thresholds: suggested.thresholds,
            };
          }
        } catch (_) {
          runtime.learningThresholdSuggestions = null;
        }
        try {
          const audit = await apiLearningAudit();
          runtime.learningAuditRecent = Array.isArray(audit?.recent) ? audit.recent : [];
          if (runtime.learningStatus && audit?.stats) {
            runtime.learningStatus = {
              ...runtime.learningStatus,
              audit: audit.stats,
            };
          }
        } catch (_) {
          runtime.learningAuditRecent = [];
        }
      } catch (_) {
        runtime.learningStatus = null;
      }
    } catch (_) {
      runtime.apiToken = "";
    }
    mountPanel();
  })().catch(() => undefined);
})();
