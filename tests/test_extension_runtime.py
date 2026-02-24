"""扩展脚本运行时回归测试（Mock 本地 API）。"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def _json_response(route, payload: dict[str, object]):
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(payload, ensure_ascii=False),
    )


def test_extension_panel_mounts_with_mock_api():
    content_api_js = Path("extension/content_api.js").read_text(encoding="utf-8")
    content_js = Path("extension/content.js").read_text(encoding="utf-8")
    style_css = Path("extension/style.css").read_text(encoding="utf-8")

    def handler(route):
        path = urlparse(route.request.url).path
        if path == "/health":
            return _json_response(
                route,
                {
                    "ok": True,
                    "device": "cpu",
                    "control_token": "token-test",
                    "learning_v2_enabled": False,
                    "learning_v2_mode": "off",
                    "ab": {"enabled": True, "override_rate": 0.3},
                    "embedding": {},
                    "calibration": {
                        "big": {"count": 0, "avg_level": 0.0},
                        "exposure": {"count": 0, "avg_level": 0.0},
                    },
                    "thresholds": {
                        "big_override_prob": None,
                        "exposure_override_prob": None,
                        "uncertain_low": 0.4,
                        "uncertain_high": 0.6,
                        "defaults": {"uncertain_low": 0.4, "uncertain_high": 0.6},
                    },
                    "strategy_snapshot_count": 0,
                    "drift": {
                        "degraded": False,
                        "reason": "",
                        "last_trigger_ts": 0,
                        "last_recover_ts": 0,
                    },
                },
            )
        if path == "/learning/enable":
            return _json_response(route, {"ok": True, "enabled": False})
        if path == "/learning/mode":
            return _json_response(
                route,
                {"ok": True, "learning_v2_enabled": False, "learning_v2_mode": "off"},
            )
        if path == "/learning/ab":
            return _json_response(
                route,
                {"ok": True, "ab": {"enabled": True, "override_rate": 0.3}},
            )
        if path == "/learning/status":
            return _json_response(
                route,
                {
                    "enabled": False,
                    "learning_v2_enabled": False,
                    "learning_v2_mode": "off",
                    "ab": {"enabled": True, "override_rate": 0.3},
                    "stats": {
                        "total_samples": 0,
                        "samples_pos": 0,
                        "samples_neg": 0,
                        "samples_weak_neg": 0,
                        "last_sample_ts": 0,
                    },
                    "model": {
                        "active": False,
                        "model_version": "",
                        "prompt_used_last_hour": 0,
                        "prompt_budget_per_hour": 12,
                    },
                    "model_exposure": {"active": False, "model_version": ""},
                    "metrics": {
                        "overall_precision": 0.0,
                        "override_precision": 0.0,
                        "uncertain_precision": 0.0,
                        "shadow_v2_win_rate": 0.0,
                        "avg_replay_used": 0.0,
                        "avg_big_level": 0.0,
                        "avg_exposure_level": 0.0,
                        "confirm_events": 0,
                    },
                    "calibration": {
                        "big": {"count": 0, "avg_level": 0.0},
                        "exposure": {"count": 0, "avg_level": 0.0},
                    },
                    "audit": {"total_events": 1, "last_event_ts": 1, "by_action": {}},
                    "thresholds": {
                        "big_override_prob": None,
                        "exposure_override_prob": None,
                        "uncertain_low": 0.4,
                        "uncertain_high": 0.6,
                    },
                    "strategy_snapshot_count": 0,
                    "drift": {
                        "degraded": False,
                        "reason": "",
                        "last_trigger_ts": 0,
                        "trigger_count": 0,
                        "last_recover_ts": 0,
                        "recover_count": 0,
                    },
                },
            )
        if path == "/learning/metrics":
            return _json_response(
                route,
                {
                    "stats": {
                        "overall_precision": 0.0,
                        "override_precision": 0.0,
                        "uncertain_precision": 0.0,
                        "shadow_v2_win_rate": 0.0,
                        "avg_replay_used": 0.0,
                        "avg_big_level": 0.0,
                        "avg_exposure_level": 0.0,
                        "confirm_events": 0,
                    },
                    "recent": [],
                },
            )
        if path == "/learning/suggest-thresholds":
            return _json_response(
                route,
                {
                    "ok": True,
                    "suggestions": {
                        "big": {
                            "ready": False,
                            "count": 0,
                            "recommended_override_prob": 0.9,
                            "recommended_uncertain_low": 0.4,
                            "recommended_uncertain_high": 0.6,
                        },
                        "exposure": {
                            "ready": False,
                            "count": 0,
                            "recommended_override_prob": 0.9,
                            "recommended_uncertain_low": 0.4,
                            "recommended_uncertain_high": 0.6,
                        },
                    },
                    "thresholds": {
                        "big_override_prob": None,
                        "exposure_override_prob": None,
                        "uncertain_low": 0.4,
                        "uncertain_high": 0.6,
                    },
                },
            )
        if path == "/learning/audit":
            return _json_response(
                route,
                {
                    "stats": {
                        "total_events": 1,
                        "last_event_ts": 1,
                        "by_action": {"learning_mode": 1},
                    },
                    "recent": [
                        {
                            "ts": 1,
                            "action": "learning_mode",
                            "source": "api",
                            "detail": {"mode": "off"},
                        }
                    ],
                },
            )

        return _json_response(route, {"ok": True})

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        context.route("http://127.0.0.1:17860/**", handler)
        page = context.new_page()

        page.add_init_script(
            """
            (() => {
              const store = {};
              const localApi = {
                get: async (keys) => {
                  if (!Array.isArray(keys)) return {};
                  const out = {};
                  for (const key of keys) {
                    out[key] = store[key];
                  }
                  return out;
                },
                set: async (obj) => {
                  for (const [k, v] of Object.entries(obj || {})) {
                    store[k] = v;
                  }
                },
              };
              const chromeObj = window.chrome || {};
              chromeObj.storage = { local: localApi };
              window.chrome = chromeObj;
            })();
            """
        )

        page.goto(
            "data:text/html,<html><body><video></video><div data-e2e='like-icon'></div></body></html>"
        )
        page.add_style_tag(content=style_css)
        page.add_script_tag(content=content_api_js)
        page.add_script_tag(content=content_js)

        page.wait_for_selector(".bigo-panel", timeout=10000, state="attached")
        assert page.locator("[data-bigo=learningStatus]").count() == 1
        assert page.locator("[data-bigo=auditRecent]").count() == 1

        page.click("[data-bigo=learningRefresh]")
        page.wait_for_timeout(300)
        status_text = page.text_content("[data-bigo=learningStatus]") or ""
        assert "ab=on@0.30" in status_text
        assert page.text_content("[data-bigo=auditRecent]")

        browser.close()
