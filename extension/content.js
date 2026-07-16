// BigO 浏览器扩展 - 内容脚本（极简版 v2）
// 设计目标：清爽、用户友好、傻瓜式

(() => {
  const API_BASE = "http://127.0.0.1:17860";

  const DEFAULTS = {
    windowSeconds: 8,                // 单视频检测时长
    captureIntervalSeconds: 1.0,     // 截图间隔
    confThreshold: 0.5,              // 置信度阈值
    nearLargeThreshold: 0.40,        // "胸大"判定阈值（从 0.55 降低，更宽松）
    exposureThreshold: 0.25,         // "露得多"判定阈值（从 0.35 降低）
    autoActionEnabled: false,        // 自动点赞开关（默认关，老公看分数自己决定）
    minLikeStreak: 1,                // 命中次数（1=单帧命中即可，2=连续两帧）
  };

  const STORAGE_KEYS = {
    settings: "bigo_settings_v2",
    likes: "bigo_like_records_v2",
    leaderboard: "bigo_leaderboard_v2",
  };

  // 运行时状态
  const runtime = {
    running: false,
    abort: null,
    board: "chest",            // 当前榜：chest | exposure | generous
    apiToken: "",
    minimized: false,
    panel: null,
    flash: null,
    videoStatus: "初始化中…",
  };

  let settings = { ...DEFAULTS };
  let likes = [];
  let leaderboard = [];
  const perVideoCache = Object.create(null);
  const videoHistory = [];

  // ===== 工具函数 =====
  function now() { return Date.now(); }
  function toErrorMessage(err) {
    return err instanceof Error && err.message ? err.message : String(err || "未知错误");
  }
  function setFlashMessage(message, level = "info") {
    runtime.flash = { text: String(message || ""), level: String(level || "info"), ts: now() };
    if (runtime.panel) render(runtime.panel);
  }
  function clampNumber(v, min, max) {
    if (typeof v !== "number" || Number.isNaN(v)) return min;
    return Math.min(max, Math.max(min, v));
  }
  function sleep(ms, signal) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(resolve, ms);
      if (signal) {
        signal.addEventListener("abort", () => {
          clearTimeout(t);
          reject(new Error("aborted"));
        }, { once: true });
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
  function getVideoEl() { return document.querySelector("video"); }

  function getBestVideo() {
    // 抖音页面上可能有多个 <video>（主视频、预加载的下一个），选"最大且可见且有尺寸"的那个
    const videos = Array.from(document.querySelectorAll("video"));
    if (videos.length === 0) return null;
    const candidates = videos.filter((v) => {
      const r = v.getBoundingClientRect();
      return r.width > 100 && r.height > 100 && v.videoWidth > 0 && v.videoHeight > 0;
    });
    if (candidates.length === 0) return null;
    candidates.sort((a, b) => {
      const ra = a.getBoundingClientRect();
      const rb = b.getBoundingClientRect();
      return rb.width * rb.height - ra.width * ra.height;
    });
    return candidates[0];
  }

  function getVideoDebug() {
    const all = document.querySelectorAll("video");
    if (all.length === 0) return "页面上找不到 <video> 元素";
    const v = all[0];
    const readyNames = ["HAVE_NOTHING", "HAVE_METADATA", "HAVE_CURRENT_DATA", "HAVE_FUTURE_DATA", "HAVE_ENOUGH_DATA"];
    return `<video>×${all.length} 首个: ${v.videoWidth}×${v.videoHeight} ready=${readyNames[v.readyState] || v.readyState} src=${String(v.src || v.currentSrc || "").slice(0, 40)}`;
  }

  function captureFrameBase64() {
    const video = getBestVideo();
    if (!video) {
      runtime.videoStatus = "找不到合适的 <video> 元素";
      return null;
    }
    if (!video.videoWidth || !video.videoHeight) {
      runtime.videoStatus = `video 尺寸 0 (${video.videoWidth}×${video.videoHeight})`;
      return null;
    }
    if (video.readyState < 2) {
      const names = ["NOTHING", "METADATA", "CURRENT", "FUTURE", "ENOUGH"];
      runtime.videoStatus = `video 未就绪 (readyState=${names[video.readyState] || video.readyState})`;
      return null;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      runtime.videoStatus = "无法创建 canvas 2d context";
      return null;
    }
    try {
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const dataUrl = canvas.toDataURL("image/jpeg", 0.75);
      runtime.videoStatus = `✓ 截图中 (${video.videoWidth}×${video.videoHeight})`;
      return b64FromDataUrl(dataUrl);
    } catch (e) {
      // 跨域 video 会触发 SecurityError
      runtime.videoStatus = "⚠ canvas 被跨域污染: " + e.message;
      return null;
    }
  }

  function currentUrl() { return location.href; }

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

  function goNext() {
    const video = getVideoEl();
    if (video) video.click();
    try {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", code: "ArrowDown" }));
      window.dispatchEvent(new KeyboardEvent("keyup", { key: "ArrowDown", code: "ArrowDown" }));
    } catch (_) {}
    try {
      window.dispatchEvent(new WheelEvent("wheel", { deltaY: 900 }));
    } catch (_) {}
    window.scrollBy(0, window.innerHeight);
  }

  // ===== 排行榜 =====
  function upsertLeaderboard(entry) {
    const idx = leaderboard.findIndex((x) => x.url === entry.url);
    if (idx >= 0) leaderboard[idx] = { ...leaderboard[idx], ...entry };
    else leaderboard.push(entry);
    leaderboard = leaderboard.slice(-500);
  }

  function sortedBoard() {
    const arr = [...leaderboard];
    if (runtime.board === "exposure") {
      arr.sort((a, b) => Number(b.maxExposure || 0) - Number(a.maxExposure || 0));
    } else if (runtime.board === "generous") {
      arr.sort((a, b) => Number(b.maxTotalScore || 0) - Number(a.maxTotalScore || 0));
    } else {
      arr.sort((a, b) => Number(b.maxSizeScore || 0) - Number(a.maxSizeScore || 0));
    }
    return arr;
  }

  function recordLike(url, infer, acted) {
    likes.push({
      ts: now(),
      url,
      score: Number(infer.total_score || infer.size_score || 0),
      ratio: Number(infer.ratio || 0),
      exposure: Number(infer.exposure || 0),
      acted: Boolean(acted),
    });
    likes = likes.slice(-200);
  }

  // ===== API 客户端（精简版，只保留 infer / health / heartbeat / cleanup / shutdown） =====
  async function apiJson(path, init = {}) {
    const headers = { ...(init.headers || {}) };
    if (runtime.apiToken && (path.includes("/cleanup") || path.includes("/shutdown"))) {
      headers["x-bigo-token"] = runtime.apiToken;
    }
    const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`${path} ${res.status} ${text}`);
    }
    return res.json();
  }
  const apiHealth = () => apiJson("/health", { method: "GET" });
  const apiHeartbeat = () => apiJson("/heartbeat", { method: "POST" });
  const apiCleanup = () => apiJson("/cleanup", { method: "POST" });
  const apiShutdown = () => apiJson("/shutdown", { method: "POST" });
  const apiInfer = (imageBase64, signal) => apiJson("/infer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      image_base64: imageBase64,
      conf_threshold: settings.confThreshold,
      near_large_threshold: settings.nearLargeThreshold,
      exposure_threshold: settings.exposureThreshold,
    }),
    signal,
  });

  // ===== 存储 =====
  async function loadState() {
    const data = await chrome.storage.local.get([
      STORAGE_KEYS.settings,
      STORAGE_KEYS.likes,
      STORAGE_KEYS.leaderboard,
    ]);
    const s = data[STORAGE_KEYS.settings];
    if (s && typeof s === "object") {
      settings = {
        windowSeconds: clampNumber(Number(s.windowSeconds), 2, 30),
        captureIntervalSeconds: clampNumber(Number(s.captureIntervalSeconds), 0.2, 5),
        confThreshold: clampNumber(Number(s.confThreshold), 0, 1),
        nearLargeThreshold: clampNumber(Number(s.nearLargeThreshold), 0, 1),
        exposureThreshold: clampNumber(Number(s.exposureThreshold), 0, 1),
        autoActionEnabled: Boolean(s.autoActionEnabled),
        minLikeStreak: clampNumber(Number(s.minLikeStreak), 1, 5),
      };
    }
    const l = data[STORAGE_KEYS.likes];
    likes = Array.isArray(l) ? l : [];
    const lb = data[STORAGE_KEYS.leaderboard];
    leaderboard = Array.isArray(lb) ? lb : [];
  }
  async function persistState() {
    await chrome.storage.local.set({
      [STORAGE_KEYS.settings]: settings,
      [STORAGE_KEYS.likes]: likes.slice(-200),
      [STORAGE_KEYS.leaderboard]: leaderboard.slice(0, 500),
    });
  }

  // ===== 面板渲染 =====
  function render(panel) {
    const status = panel.querySelector("[data-bigo=status]");
    const currentUrlEl = panel.querySelector("[data-bigo=currentUrl]");
    const framesEl = panel.querySelector("[data-bigo=frames]");
    const hitsEl = panel.querySelector("[data-bigo=hits]");
    const scoreEl = panel.querySelector("[data-bigo=score]");
    const videoStatusEl = panel.querySelector("[data-bigo=videoStatus]");
    const currentThumb = panel.querySelector("[data-bigo=currentThumb]");
    const toggleAutoBtn = panel.querySelector("[data-bigo=toggleAuto]");
    const likeCountEl = panel.querySelector("[data-bigo=likeCount]");
    const likesBox = panel.querySelector("[data-bigo=likes]");
    const boardBox = panel.querySelector("[data-bigo=leaderboard]");
    const boardTitle = panel.querySelector("[data-bigo=boardTitle]");
    const dot = panel.querySelector(".bigo-dot");
    if (!status || !boardBox) return;

    // 状态指示
    status.textContent = runtime.running ? "运行中" : "已停止";
    dot.className = "bigo-dot " + (runtime.running ? "on" : "off");

    // 当前视频
    const url = currentUrl();
    const entry = perVideoCache[url];
    if (currentUrlEl) currentUrlEl.textContent = url;
    if (framesEl) framesEl.textContent = String(entry?.frames || 0);
    if (hitsEl) hitsEl.textContent = String(entry?.hitStreak || 0);
    if (scoreEl) {
      const score = Number(entry?.lastInfer?.total_score || entry?.maxTotalScore || 0);
      scoreEl.textContent = score.toFixed(2);
    }
    if (currentThumb && entry?.lastFrameB64) {
      currentThumb.src = `data:image/jpeg;base64,${entry.lastFrameB64}`;
      currentThumb.style.display = "block";
    } else if (currentThumb) {
      currentThumb.style.display = "none";
    }
    if (videoStatusEl) {
      videoStatusEl.textContent = String(runtime.videoStatus || "—");
      videoStatusEl.className = "bigo-video-status " + (String(runtime.videoStatus).startsWith("✓") ? "ok" : String(runtime.videoStatus).startsWith("⚠") ? "warn" : "");
    }
    if (toggleAutoBtn) {
      toggleAutoBtn.textContent = settings.autoActionEnabled ? "自动点赞: 开" : "自动点赞: 关";
      toggleAutoBtn.className = settings.autoActionEnabled ? "bigo-btn on" : "bigo-btn";
    }

    // Tab 高亮
    panel.querySelectorAll(".bigo-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.bigoTab === runtime.board);
    });

    // 三个榜的标题
    if (boardTitle) {
      const name = runtime.board === "exposure" ? "露得多榜"
                  : runtime.board === "generous" ? "慷慨榜"
                  : "胸大榜";
      boardTitle.textContent = name;
    }

    // 排行榜（带缩略图）
    const boardData = sortedBoard().slice(0, 10);
    if (boardData.length === 0) {
      boardBox.innerHTML = `<div class="bigo-empty">还没数据 — 让系统跑一会儿，每条视频采样到高分帧就会自动上榜</div>`;
    } else {
      boardBox.innerHTML = boardData.map((r, i) => {
        const score = runtime.board === "exposure" ? Number(r.maxExposure || 0).toFixed(2)
                    : runtime.board === "generous" ? Number(r.maxTotalScore || 0).toFixed(2)
                    : Number(r.maxSizeScore || 0).toFixed(2);
        const medal = i === 0 ? "🥇" : i === 1 ? "🥈" : i === 2 ? "🥉" : `#${i + 1}`;
        const thumb = r.thumbB64
          ? `<img class="bigo-thumb" src="data:image/jpeg;base64,${r.thumbB64}" />`
          : `<div class="bigo-thumb bigo-thumb-empty">📷</div>`;
        const urlText = String(r.url || "").replace(/^https?:\/\//, "").slice(0, 40);
        return `
          <div class="bigo-board-item">
            <div class="bigo-board-rank">${medal}</div>
            ${thumb}
            <div class="bigo-board-meta">
              <div class="bigo-board-score">${score}</div>
              <a class="bigo-board-url" href="${r.url}" target="_blank" rel="noreferrer">${urlText}</a>
              <div class="bigo-board-extra">曝光 ${Number(r.maxExposure || 0).toFixed(2)} · 命中 ${r.frames || 0} 帧</div>
            </div>
          </div>`;
      }).join("");
    }

    // 点赞记录
    if (likeCountEl) likeCountEl.textContent = String(likes.length);
    if (likesBox) {
      likesBox.innerHTML = likes.slice(-10).reverse().map((r) => {
        const dt = new Date(r.ts).toLocaleString();
        return `<div class="bigo-like-item">
          <span class="bigo-like-dot ${r.acted ? "acted" : "skip"}"></span>
          <span class="bigo-like-time">${dt}</span>
          <span class="bigo-like-score">评分 ${Number(r.score || 0).toFixed(2)}</span>
        </div>`;
      }).join("") || `<div class="bigo-empty">还没点赞记录</div>`;
    }

    // 折叠
    const body = panel.querySelector(".bigo-body");
    if (body) body.style.display = runtime.minimized ? "none" : "block";
  }

  // ===== 面板 HTML（极简） =====
  function mountPanel() {
    const panel = document.createElement("div");
    panel.className = "bigo-panel";
    panel.innerHTML = `
      <header>
        <div class="bigo-title">
          <span class="bigo-dot off"></span>
          BigO
          <small data-bigo="status">启动中…</small>
        </div>
        <button data-bigo="toggle" class="bigo-iconbtn" title="收起/展开">−</button>
      </header>
      <div class="bigo-body">

        <!-- 当前视频 -->
        <div class="bigo-card">
          <div class="bigo-card-title">当前视频</div>
          <div class="bigo-current">
            <img data-bigo="currentThumb" class="bigo-current-thumb" />
            <div class="bigo-current-info">
              <div class="bigo-current-url" data-bigo="currentUrl">—</div>
              <div class="bigo-stats">
                <div><span>采样</span><b data-bigo="frames">0</b><span>帧</span></div>
                <div><span>连击</span><b data-bigo="hits">0</b><span>次</span></div>
                <div><span>评分</span><b data-bigo="score">0.00</b></div>
              </div>
              <div class="bigo-video-status" data-bigo="videoStatus">⏳ 等待视频…</div>
            </div>
          </div>
          <div class="bigo-row">
            <button data-bigo="toggleAuto" class="bigo-btn">自动点赞: 关</button>
            <button data-bigo="likeNow" class="bigo-btn primary">手动点赞</button>
            <button data-bigo="nextNow" class="bigo-btn">下一条</button>
          </div>
        </div>

        <!-- 三个榜 -->
        <div class="bigo-card">
          <div class="bigo-tabs">
            <button class="bigo-tab active" data-bigo-tab="chest" data-bigo="boardChest">胸大榜</button>
            <button class="bigo-tab" data-bigo-tab="exposure" data-bigo="boardExposure">露得多榜</button>
            <button class="bigo-tab" data-bigo-tab="generous" data-bigo="boardGenerous">慷慨榜</button>
          </div>
          <div class="bigo-list" data-bigo="leaderboard"></div>
        </div>

        <!-- 点赞记录 -->
        <div class="bigo-card">
          <div class="bigo-card-title">最近点赞 (<span data-bigo="likeCount">0</span>)</div>
          <div class="bigo-list" data-bigo="likes"></div>
        </div>

        <!-- 高级设置（折叠） -->
        <details class="bigo-advanced">
          <summary>高级设置</summary>
          <div class="bigo-advanced-body">
            <div class="bigo-row"><label>检测时长（秒）</label><input data-bigo="windowSeconds" type="number" min="2" max="30" step="1" /></div>
            <div class="bigo-row"><label>截图间隔（秒）</label><input data-bigo="captureInterval" type="number" min="0.2" max="5" step="0.1" /></div>
            <div class="bigo-row"><label>置信度阈值</label><input data-bigo="conf" type="number" min="0" max="1" step="0.05" /></div>
            <div class="bigo-row"><label>胸大阈值</label><input data-bigo="nearLarge" type="number" min="0" max="1" step="0.01" /></div>
            <div class="bigo-row"><label>露得多阈值</label><input data-bigo="exposure" type="number" min="0" max="1" step="0.01" /></div>
            <div class="bigo-row"><label>连击次数</label><input data-bigo="streak" type="number" min="1" max="5" step="1" /></div>
            <div class="bigo-row"><button data-bigo="saveSettings" class="bigo-btn primary">保存设置</button></div>
          </div>
        </details>

        <!-- 底部操作 -->
        <div class="bigo-row bigo-bottom">
          <button data-bigo="export" class="bigo-btn small">导出榜单</button>
          <button data-bigo="health" class="bigo-btn small">检查 API</button>
          <button data-bigo="restart" class="bigo-btn small">重新扫描</button>
        </div>

        <div data-bigo="flash" class="bigo-flash"></div>
      </div>
    `;
    document.documentElement.appendChild(panel);
    runtime.panel = panel;

    // 绑定
    panel.querySelector("[data-bigo=toggle]").addEventListener("click", () => {
      runtime.minimized = !runtime.minimized;
      panel.querySelector("[data-bigo=toggle]").textContent = runtime.minimized ? "+" : "−";
      render(panel);
    });

    panel.querySelector("[data-bigo=toggleAuto]").addEventListener("click", () => {
      settings.autoActionEnabled = !settings.autoActionEnabled;
      persistState().catch(() => undefined);
      setFlashMessage(settings.autoActionEnabled ? "已开启自动点赞" : "已关闭自动点赞", "info");
    });

    panel.querySelector("[data-bigo=likeNow]").addEventListener("click", () => {
      const ok = clickLike();
      setFlashMessage(ok ? "已点赞" : "没找到点赞按钮", ok ? "success" : "error");
    });

    panel.querySelector("[data-bigo=nextNow]").addEventListener("click", () => {
      goNext();
      setFlashMessage("已切换下一条", "info");
    });

    panel.querySelector("[data-bigo=boardChest]").addEventListener("click", () => { runtime.board = "chest"; render(panel); });
    panel.querySelector("[data-bigo=boardExposure]").addEventListener("click", () => { runtime.board = "exposure"; render(panel); });
    panel.querySelector("[data-bigo=boardGenerous]").addEventListener("click", () => { runtime.board = "generous"; render(panel); });

    panel.querySelector("[data-bigo=export]").addEventListener("click", () => {
      const data = sortedBoard();
      const lines = ["rank,score,exposure,frames,url"];
      data.forEach((r, i) => {
        const score = runtime.board === "exposure" ? r.maxExposure
                    : runtime.board === "generous" ? r.maxTotalScore
                    : r.maxSizeScore;
        lines.push(`${i + 1},${Number(score || 0).toFixed(4)},${Number(r.maxExposure || 0).toFixed(4)},${r.frames || 0},${r.url}`);
      });
      const blob = new Blob([lines.join("\n")], { type: "text/csv" });
      downloadBlob(blob, `bigo_leaderboard_${runtime.board}.csv`);
      setFlashMessage("榜单已导出", "success");
    });

    panel.querySelector("[data-bigo=health]").addEventListener("click", async () => {
      try {
        const h = await apiHealth();
        setFlashMessage(`API 正常 · 设备 ${h.device}`, "success");
      } catch (e) {
        setFlashMessage("API 不通: " + toErrorMessage(e), "error");
      }
    });

    panel.querySelector("[data-bigo=restart]").addEventListener("click", () => {
      // 清空当前视频缓存，强制重新采样
      Object.keys(perVideoCache).forEach((k) => delete perVideoCache[k]);
      videoHistory.length = 0;
      setFlashMessage("已重置缓存", "info");
    });

    // 高级设置
    const w = panel.querySelector("[data-bigo=windowSeconds]");
    const i = panel.querySelector("[data-bigo=captureInterval]");
    const conf = panel.querySelector("[data-bigo=conf]");
    const near = panel.querySelector("[data-bigo=nearLarge]");
    const ex = panel.querySelector("[data-bigo=exposure]");
    const streak = panel.querySelector("[data-bigo=streak]");
    if (w) w.value = String(settings.windowSeconds);
    if (i) i.value = String(settings.captureIntervalSeconds);
    if (conf) conf.value = String(settings.confThreshold);
    if (near) near.value = String(settings.nearLargeThreshold);
    if (ex) ex.value = String(settings.exposureThreshold);
    if (streak) streak.value = String(settings.minLikeStreak);

    panel.querySelector("[data-bigo=saveSettings]").addEventListener("click", () => {
      settings.windowSeconds = clampNumber(Number(w?.value), 2, 30);
      settings.captureIntervalSeconds = clampNumber(Number(i?.value), 0.2, 5);
      settings.confThreshold = clampNumber(Number(conf?.value), 0, 1);
      settings.nearLargeThreshold = clampNumber(Number(near?.value), 0, 1);
      settings.exposureThreshold = clampNumber(Number(ex?.value), 0, 1);
      settings.minLikeStreak = clampNumber(Number(streak?.value), 1, 5);
      persistState().catch(() => undefined);
      setFlashMessage("设置已保存", "success");
    });

    render(panel);
    return panel;
  }

  // ===== 检测循环（保留核心） =====
  async function processOneVideo(signal, panel) {
    const url = currentUrl();
    const entry = perVideoCache[url] || {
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
    };
    perVideoCache[url] = entry;

    const start = performance.now();
    while (performance.now() - start < settings.windowSeconds * 1000) {
      const t0 = performance.now();
      const frameB64 = captureFrameBase64();
      if (!frameB64) {
        // 截图失败：更新状态显示，让老公知道为什么
        render(panel);
        await sleep(500, signal);
        continue;
      }
      let infer;
      try {
        infer = await apiInfer(frameB64, signal);
        apiHeartbeat().catch(() => undefined);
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

      // 命中判断：单视频内任一帧评分超过阈值（更简单、更快响应）
      const isBig = entry.maxSizeScore >= settings.nearLargeThreshold;
      const isExposed = entry.maxExposure >= settings.exposureThreshold;
      const isHit = isBig || isExposed;

      if (isHit) entry.hitStreak += 1;
      else entry.hitStreak = 0;

      // 写排行榜（保存缩略图）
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
        thumbB64: entry.lastFrameB64,  // ★ 缩略图
      });

      // 命中 → 点赞（如果开了自动）+ 切下一条
      if (entry.hitStreak >= settings.minLikeStreak) {
        if (settings.autoActionEnabled) {
          const ok = clickLike();
          recordLike(url, infer, ok);
          await persistState();
          render(panel);
          if (ok) {
            goNext();
            return;
          }
        } else {
          // 自动关：只记录，不点赞，让老公看面板决定
          if (entry.hitStreak === settings.minLikeStreak) {
            recordLike(url, infer, false);
            await persistState();
          }
        }
      }

      render(panel);
      const inferMs = performance.now() - t0;
      const waitMs = Math.max(0, settings.captureIntervalSeconds * 1000 - inferMs);
      await sleep(waitMs, signal);
    }

    // 单视频检测完，自动切下一条（关键：让扩展能"自己滚"）
    goNext();
  }

  async function loop(panel) {
    runtime.abort = new AbortController();
    const signal = runtime.abort.signal;
    while (runtime.running) {
      try {
        await processOneVideo(signal, panel);
      } catch (_) {
        // aborted
        return;
      }
      await sleep(400, signal);
    }
  }

  function startLoop(panel) {
    if (runtime.running) return;
    runtime.running = true;
    render(panel);
    loop(panel).catch(() => undefined);
  }

  async function stopLoop() {
    runtime.running = false;
    runtime.abort?.abort();
    try { await apiCleanup(); } catch (_) {}
    try { await apiShutdown(); } catch (_) {}
    if (runtime.panel) render(runtime.panel);
  }

  window.addEventListener("beforeunload", () => {
    if (!runtime.running) return;
    runtime.running = false;
    runtime.abort?.abort();
    apiCleanup().catch(() => undefined);
    apiShutdown().catch(() => undefined);
  });

  // ===== 启动 =====
  (async () => {
    let initError = null;
    try {
      await loadState();
      // 获取 API token
      try {
        const h = await apiHealth();
        runtime.apiToken = String(h.control_token || "");
      } catch (_) {
        runtime.apiToken = "";
      }
      const panel = mountPanel();
      setFlashMessage(runtime.apiToken ? "API 已连接，开始自动扫描" : "⚠ API 未连通，请检查 start_api.bat 是否启动", runtime.apiToken ? "success" : "error");
      // ★ 自动启动（老公不用点 Start）
      startLoop(panel);
    } catch (e) {
      initError = e;
      console.error("[BigO] 扩展初始化失败:", e);
    }
    if (initError) {
      // 显式在页面顶部显示错误条（即使 panel mount 失败也能看到）
      try {
        const err = document.createElement("div");
        err.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;background:#dc2626;color:#fff;padding:12px 16px;border-radius:8px;font:13px/1.4 -apple-system,sans-serif;max-width:340px;box-shadow:0 4px 12px rgba(0,0,0,0.3);";
        err.innerHTML = "<b>BigO 扩展加载失败</b><br>" + String(initError?.message || initError) + "<br><small>请刷新抖音页 (F5) 重试</small>";
        document.body.appendChild(err);
      } catch (_) {}
    }
  })();
})();
