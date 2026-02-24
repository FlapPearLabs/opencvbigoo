(() => {
  function createBigoApi({ apiBase, runtime, settings }) {
    async function apiJson(path, init = {}, { control = false } = {}) {
      const headers = { ...(init.headers || {}) };
      if (control && runtime.apiToken) {
        headers["x-bigo-token"] = runtime.apiToken;
      }

      const res = await fetch(`${apiBase}${path}`, { ...init, headers });
      if (!res.ok) {
        const text = await res.text().catch(() => "");
        throw new Error(`${path} ${res.status} ${text}`);
      }
      return res.json();
    }

    async function apiHealth() {
      return apiJson("/health", { method: "GET" });
    }

    async function apiHeartbeat() {
      return apiJson("/heartbeat", { method: "POST" });
    }

    async function apiCleanup() {
      return apiJson("/cleanup", { method: "POST" }, { control: true });
    }

    async function apiShutdown() {
      return apiJson("/shutdown", { method: "POST" }, { control: true });
    }

    async function apiInfer(imageBase64, signal, abKey = "") {
      return apiJson("/infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_base64: imageBase64,
          conf_threshold: settings.confThreshold,
          near_large_threshold: settings.nearLargeThreshold,
          exposure_threshold: settings.exposureThreshold,
          ab_key: String(abKey || ""),
        }),
        signal,
      });
    }

    async function apiFeedback(payload) {
      return apiJson(
        "/feedback",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
        { control: true }
      );
    }

    async function apiSuggest() {
      return apiJson("/feedback/suggest-thresholds", { method: "GET" }, { control: true });
    }

    async function apiExportBlob() {
      const headers = {};
      if (runtime.apiToken) headers["x-bigo-token"] = runtime.apiToken;
      const res = await fetch(`${apiBase}/feedback/export`, { method: "GET", headers });
      if (!res.ok) {
        const text = await res.text().catch(() => "");
        throw new Error(`/feedback/export ${res.status} ${text}`);
      }
      return res.blob();
    }

    async function apiLearningEnable(enabled) {
      return apiJson(
        "/learning/enable",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled }),
        },
        { control: true }
      );
    }

    async function apiLearningMode(enabled, shadowOnly) {
      return apiJson(
        "/learning/mode",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            enabled,
            shadow_only: shadowOnly,
          }),
        },
        { control: true }
      );
    }

    async function apiLearningStatus() {
      return apiJson("/learning/status", { method: "GET" }, { control: true });
    }

    async function apiLearningRecord(payload) {
      return apiJson(
        "/learning/record",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
        { control: true }
      );
    }

    async function apiLearningReset() {
      return apiJson("/learning/reset", { method: "POST" }, { control: true });
    }

    async function apiLearningRollback() {
      return apiJson("/learning/rollback", { method: "POST" }, { control: true });
    }

    async function apiLearningSuggestThresholds() {
      return apiJson("/learning/suggest-thresholds", { method: "GET" }, { control: true });
    }

    async function apiLearningThresholds(payload) {
      return apiJson(
        "/learning/thresholds",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload || {}),
        },
        { control: true }
      );
    }

    async function apiLearningAB(payload) {
      return apiJson(
        "/learning/ab",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload || {}),
        },
        { control: true }
      );
    }

    async function apiLearningExportBlob() {
      const headers = {};
      if (runtime.apiToken) headers["x-bigo-token"] = runtime.apiToken;
      const res = await fetch(`${apiBase}/learning/export`, { method: "GET", headers });
      if (!res.ok) {
        const text = await res.text().catch(() => "");
        throw new Error(`/learning/export ${res.status} ${text}`);
      }
      return res.blob();
    }

    async function apiLearningMetrics() {
      return apiJson("/learning/metrics", { method: "GET" }, { control: true });
    }

    async function apiLearningMetricsExportBlob() {
      const headers = {};
      if (runtime.apiToken) headers["x-bigo-token"] = runtime.apiToken;
      const res = await fetch(`${apiBase}/learning/metrics/export`, {
        method: "GET",
        headers,
      });
      if (!res.ok) {
        const text = await res.text().catch(() => "");
        throw new Error(`/learning/metrics/export ${res.status} ${text}`);
      }
      return res.blob();
    }

    async function apiLearningAudit() {
      return apiJson("/learning/audit", { method: "GET" }, { control: true });
    }

    async function apiLearningAuditExportBlob() {
      const headers = {};
      if (runtime.apiToken) headers["x-bigo-token"] = runtime.apiToken;
      const res = await fetch(`${apiBase}/learning/audit/export`, {
        method: "GET",
        headers,
      });
      if (!res.ok) {
        const text = await res.text().catch(() => "");
        throw new Error(`/learning/audit/export ${res.status} ${text}`);
      }
      return res.blob();
    }

    return {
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
    };
  }

  window.__BIGO_CREATE_API__ = createBigoApi;
})();
