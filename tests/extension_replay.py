"""Local Chromium replay. Supply a known positive frame and a running BigO API.
Use --mv3 after the two filenames for a real unpacked extension in full Chromium.
Without it a minimal chrome.* shim replaces extension transport in headless-shell.
No requests are sent to Douyin. Usage: python tests/extension_replay.py positive.jpg second.jpg
"""
import base64
import csv
import os
import sys
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

EXT = Path(__file__).resolve().parents[1] / "extension"
HTML = """<!doctype html><meta charset="utf-8">
<div data-e2e="feed-video" data-e2e-vid="500"><video style="position:absolute;top:-2000px;width:1200px;height:1000px"></video></div>
<div data-e2e="feed-active-video" data-e2e-vid="101">
<video autoplay muted style="width:340px;height:490px"></video>
<div data-e2e="video-player-digg" data-e2e-state="video-player-no-digged">Like</div>
<div data-e2e="video-player-collect" data-e2e-state="video-player-no-collect">Save</div></div>
<div data-e2e="video-switch-next-arrow">Next</div>
<script>
const find = key => document.querySelector('[data-e2e="'+key+'"]');
const root = find("feed-active-video"), v=root.querySelector("video");
const like=find("video-player-digg"), collect=find("video-player-collect");
window.counts=[0,0,0];
like.onclick=()=>{counts[0]++; like.dataset.e2eState="video-player-digged"};
collect.onclick=()=>{counts[1]++; collect.dataset.e2eState="video-player-collect"};
find("video-switch-next-arrow").onclick=()=>{counts[2]++; root.dataset.e2eVid="102"; img.src="data:image/jpeg;base64,SECONDINPUT"};
const canvas=document.createElement("canvas"), img=new Image();
img.onload=()=>{
 canvas.width=img.width;canvas.height=img.height;
 canvas.getContext("2d").drawImage(img,0,0);
 v.srcObject=canvas.captureStream(12);
};
setInterval(()=>{if(img.complete) canvas.getContext("2d").drawImage(img,0,0)},50);
img.src="data:image/jpeg;base64,FRAME";
let listener;
const chromeShim = {
 storage:{local:{get:async()=>structuredClone(window.saved||{}),set:async data=>{window.saved=structuredClone(data)}}},
 action:{onClicked:{addListener(){}}},
 runtime:{id:"test",onMessage:{addListener(fn){listener??=fn}},
 sendMessage:msg=>new Promise(resolve=>listener(msg,{id:"test",tab:{id:1},frameId:0,url:"https://www.douyin.com/"},resolve))}
};
Object.assign(window.chrome??={},chromeShim);
</script>"""

def fixture(full=False):
    image=base64.b64encode(Path(sys.argv[1]).read_bytes()).decode()
    second=base64.b64encode(Path(sys.argv[2]).read_bytes()).decode()
    assert image!=second
    html=HTML.split("let listener;")[0]+"</script>" if full else HTML
    return html.replace("FRAME",image).replace("SECONDINPUT",second)


with sync_playwright() as pw:
    full="--mv3" in sys.argv
    path=os.getenv("BIGO_CHROMIUM")
    if full:
        browser=pw.chromium.launch_persistent_context("",channel="chromium",headless=True,executable_path=path,
            args=["--disable-gpu",f"--disable-extensions-except={EXT}",f"--load-extension={EXT}",
                  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    else:
        browser=pw.chromium.launch(executable_path=path,args=["--disable-gpu"])
    page=browser.new_page()
    page.set_default_timeout(12000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    if full:
        url="https://www.douyin.com/fixture"
        page.route("**/*",lambda r:r.fulfill(content_type="text/html",body=fixture(True)) if r.request.url==url else r.abort())
        page.goto(url)
        worker=browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker",timeout=15000)
        assert worker.url.startswith("chrome-extension://")
        print("MV3",browser.browser.version,worker.url,flush=True)
    else:
        page.route("**/fixture",lambda r:r.fulfill(content_type="text/html",body=fixture()))
        page.goto("http://127.0.0.1:17860/fixture")
        for filename in ["worker.js","content.js"]:
            page.add_script_tag(path=EXT/filename)
        page.add_style_tag(path=EXT/"style.css")

    def read(expr):
        if full:
            return worker.evaluate("async()=>{const saved=await chrome.storage.local.get('bigo_v3');return "+expr+"}")
        return page.evaluate(expr)

    def button(key):
        return page.locator('[data-bigo="'+key+'"]')
    try:
        page.wait_for_function('v.readyState>=2')
        assert page.evaluate("counts")==[0,0,0]
        button("inspect").click()
        page.wait_for_function("document.querySelector('[data-bigo=videoStatus]').innerText.includes('未写榜')",timeout=25000)
        assert page.evaluate("counts")==[0,0,0] and not read("saved.bigo_v3?.rows?.length" if full else "window.saved?.bigo_v3?.rows?.length")
        print("PASS one-frame self-check",button("videoStatus").inner_text(),button("model").inner_text())
        assert "101" in button("flash").inner_text() and "未选中" in button("flash").inner_text()
        for key in ("like","collect","next"):
            button(key).check()
        button("run").click()
        page.wait_for_function("counts[2]===1", timeout=30000)
        if full:
            for _ in range(120):
                if read("saved.bigo_v3?.rows?.length") == 2:
                    break
                page.wait_for_timeout(100)
        else:
            page.wait_for_function("saved.bigo_v3.rows.length===2")
        button("run").click()
        assert page.evaluate("counts")==[1,1,1]
        assert read("saved.bigo_v3.rows.map(r=>r.id)")==["101","102"]
        assert read("saved.bigo_v3.actions.length")==2
        button("boardGenerous").click()
        with page.expect_download() as d:
            button("export").click()
        download=d.value
        assert download.suggested_filename=="BigO-generous.csv"
        with download.path().open() as stream:
            rows=list(csv.DictReader(stream))
        assert len(rows)==2
        assert [float(r["generous"]) for r in rows]==read("saved.bigo_v3.rows.map(r=>r.total).sort((a,b)=>b-a)")
        assert rows[0]["generous"]!=rows[1]["generous"]
        button("likeNow").click()
        expect(button("flash")).to_contain_text("已点赞，跳过")
        button("collectNow").click()
        expect(button("flash")).to_contain_text("已收藏，跳过")
        assert page.evaluate("counts")==[1,1,1]
        print("PASS live HTTP inference, two frames, like, collect, next, distinct IDs, boards, idempotence")
        page.evaluate('like.dataset.e2eState="unknown"')
        button("likeNow").click()
        expect(button("flash")).to_contain_text("无法确认点赞状态")
        assert page.evaluate("counts")==[1,1,1]
        if full:
            assert not errors,errors
            assert "NudeNet" in button("model").inner_text() or "肤色" in button("model").inner_text()
            print("PASS real MV3 worker, local API, storage, CSV, unknown state",button("model").inner_text())
            sys.exit(0)
        page.route("**/infer",lambda route:route.fulfill(status=503,body="offline"))
        button("run").click()
        page.wait_for_function("document.querySelector('[data-bigo=flash]').innerText.includes('503')")
        assert page.evaluate("counts")==[1,1,1]
        page.unroute("**/infer")
        page.evaluate("""() => {
          window.delayed = false;
          const original = chrome.runtime.sendMessage;
          chrome.runtime.sendMessage=async msg=>{
            const reply = await original(msg);
            if (msg.type==="infer" && !window.delayed) {
              window.delayed=true;
              root.dataset.e2eVid="103";
              return reply;
            }
            return reply;
          };
        }""")
        button("run").click()
        page.wait_for_function("window.delayed")
        button("run").click()
        assert page.evaluate("counts")==[1,1,1]
        assert read("saved.bigo_v3.rows.map(r=>r.id)")==["101","102"]
        print("PASS discard stale prediction when the active item changes")
        assert not errors,errors
        print("PASS unknown state and HTTP error stop without clicks")
    finally:
        print(button("flash").inner_text(),button("videoStatus").inner_text(),page.evaluate("counts"),errors)
        browser.close()
