"""本地模拟推荐页。通过真实 worker 代码测试自检、版本协商和页面只读行为。"""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright
from bigo_adversarial import HTML


def test_extension_panel_mounts_with_mock_api():
    ext = Path(__file__).resolve().parents[1] / "extension"
    health = dict(ok=True, api_version="0.4.0", device="cpu", auxiliary="skin",
                  breast_model_loaded=True, exposure_max=0.3, control_token="local-only")
    calls = []

    def respond(route):
        path = route.request.url.split("/")[-1]
        if path == "fixture":
            route.fulfill(body=HTML, content_type="text/html")
        elif path == "health":
            route.fulfill(json=health)
        elif path == "infer":
            calls.append(route.request.post_data_json)
            route.fulfill(json=dict(breast_detected=True, should_like=True, confidence=.93,
                                    size_score=.8, exposure=.1, total_score=.08))
        else:
            route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BIGO_CHROMIUM"))
        try:
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.route("**/*", respond)
            page.goto("http://127.0.0.1:17860/fixture")
            page.wait_for_function("player.readyState>=2")
            page.evaluate("""() => {
                chrome.action={onClicked:{addListener(){}}};
                let listener;
                chrome.runtime={
                  id:"test",onMessage:{addListener(fn){listener??=fn}},
                  sendMessage:msg=>new Promise(resolve=>listener(msg,
                    {id:"test",tab:{id:1},frameId:0,url:"https://www.douyin.com/"},resolve))
                };
            }""")
            page.add_style_tag(path=ext / "style.css")
            for filename in ("worker.js", "content.js"):
                page.add_script_tag(path=ext / filename)
            assert page.locator(".bigo-panel input:checked").count() == 0
            page.locator("[data-bigo=inspect]").click()
            page.wait_for_function("document.querySelector('[data-bigo=videoStatus]').textContent.includes('未写榜')")
            assert len(calls) == 1 and calls[0]["image_base64"]
            assert page.evaluate("[audit.clicks, audit.next, saved]") == [[], 0, {}]
            assert "local-only" not in page.evaluate("async()=>JSON.stringify(await chrome.runtime.sendMessage({type:'health'}))")
            health["api_version"] = "0.3.0"
            page.locator("[data-bigo=run]").click()
            page.wait_for_function("document.querySelector('[data-bigo=flash]').textContent.includes('新版 API')")
            assert len(calls) == 1
            assert page.locator("[data-bigo=status]").inner_text() == "已停止"
        finally:
            browser.close()
