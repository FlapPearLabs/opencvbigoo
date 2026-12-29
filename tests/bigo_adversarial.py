"""BigO 0.3.0 离线对抗回放。运行 python bigo_adversarial.py <解压后的BigO目录>。
需 pip install playwright 和 python -m playwright install chromium，也可通过
BIGO_CHROMIUM 指向现有 Chromium。只读加载 content.js 和样式。合成页面、固定高分，
不运行模型、不使用真实账户或扩展权限。退出码 1 代表至少一项回归断言未满足。
"""
import os
import sys
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

EXT = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()) / "extension"
HTML = """<!doctype html><meta charset="utf-8">
<style>video{display:block;width:320px;height:400px}button{height:32px}</style>
<div data-e2e="feed-active-video" data-e2e-vid="101">
<video autoplay muted></video>
<button id="heart" data-e2e="video-player-digg" data-e2e-state="video-player-no-digged">Like</button>
</div>
<button id="forward" data-e2e="video-switch-next-arrow">Next</button>
<script>
const card=document.querySelector('[data-e2e="feed-active-video"]');
const like=document.getElementById("heart"), next=document.getElementById("forward");
const canvas=document.createElement("canvas"), player=card.querySelector("video");
canvas.width=canvas.height=320;
setInterval(()=>{const ctx=canvas.getContext("2d");ctx.fillStyle="#abcdef";ctx.fillRect(0,0,320,320)},40);
player.srcObject=canvas.captureStream(12);
const audit={clicks:[],next:0,requests:0,delay:0};
const off="video-player-no-digged",on="video-player-digged";
like.addEventListener("click",()=>audit.clicks.push(card.dataset.e2eVid||"?"));
like.onclick=()=>like.dataset.e2eState=on;
next.onclick=()=>{ audit.next++; card.dataset.e2eVid="102"; };
let saved={}, notify;
Object.assign(window.chrome??={},{
 storage:{local:{get:async()=>({}),set:async data=>{saved=structuredClone(data.bigo_v3)}},
          onChanged:{addListener(fn){notify=fn}}},
 runtime:{onMessage:{addListener(){}},sendMessage:async msg=>{
   if(msg.type==="health")return {data:{device:"local fixture"}};
   if(msg.type!=="infer")throw Error("unexpected call");
   audit.requests++;
   if(audit.delay)await new Promise(r=>setTimeout(r,audit.delay));
   return {data:{breast_detected:true,should_like:true,size_score:0.85,exposure:0.12,total_score:0.102,confidence:0.92}};
 }}
});
</script>"""
CASES = {
    "baseline": "",
    "id_only": """next.onclick=()=>{
         audit.next++;
         if(audit.next===1){card.dataset.e2eVid='102';like.dataset.e2eState=off;}
       };""",
    "double": """like.onclick=()=>setTimeout(()=>{
       like.dataset.e2eState=like.dataset.e2eState===off?on:off},650);""",
    "overlay": """const front=document.createElement('section');
       front.dataset.e2eVid='202';
       front.style.cssText='position:fixed;left:0;top:0;width:760px;height:640px;background:white;z-index:150';
       front.innerHTML='<video autoplay muted style="width:760px;height:640px"></video>';
       document.body.append(front);front.querySelector('video').srcObject=canvas.captureStream(12);
       history.pushState({},'', '/?modal_id=202');
       audit.foreground=document.elementFromPoint(120,150).parentElement.dataset.e2eVid;""",
    "rollback": """like.onclick=()=>{like.dataset.e2eState=on;
       setTimeout(()=>like.dataset.e2eState=off,450)};""",
    "contradiction": """like.setAttribute('aria-pressed','true');like.setAttribute('aria-label','取消点赞');
       like.onclick=()=>like.setAttribute('aria-pressed','false');""",
    "related_link": """card.removeAttribute('data-e2e-vid');
       card.insertAdjacentHTML('afterbegin','<a href="/video/202">相关推荐</a>');""",
    "hidden_modal": """document.body.insertAdjacentHTML("afterbegin",'<div role="dialog" aria-modal="true" hidden></div>');""",
    "cross_tab": """card.dataset.e2eVid='440';""",
    "slow": "audit.delay=8300;",
}


def replay(browser, name, setup):
    page = browser.new_page()
    try:
        page.set_default_timeout(4500)
        page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=HTML))
        page.goto("http://127.0.0.1:17860/fixture")
        page.wait_for_function("player.readyState>=2")
        page.evaluate("() => {" + setup + "}")
        page.add_style_tag(path=EXT / "style.css")
        page.add_script_tag(path=EXT / "content.js")

        def button(key):
            return page.locator('[data-bigo="'+key+'"]')

        if name != "cross_tab":
            button("like").check()
        if name in ("slow","id_only"):
            button("next").check()
        button("run").click()
        if name == "double":
            page.wait_for_function("audit.clicks.length===1")
            manual = button("likeNow")
            if manual.is_enabled():
                manual.click()
            page.wait_for_timeout(1300)
        elif name == "cross_tab":
            page.wait_for_function("saved.rows?.length===1")
            page.evaluate("""()=>{const old=saved;saved={actions:[],rows:[],settings:{...saved.settings,nearLarge:0.95}};
                notify({bigo_v3:{oldValue:old,newValue:saved}},'local');card.dataset.e2eVid='441'}""")
            page.wait_for_timeout(1950)
        elif name == "id_only":
            page.wait_for_function("audit.next===1")
            page.wait_for_timeout(2050)
        elif name == "slow":
            page.wait_for_function("audit.requests===1")
            page.wait_for_timeout(8950)
        else:
            page.wait_for_timeout(2000)
        data=page.evaluate("""()=>({...audit, state:like.dataset.e2eState, pressed:like.getAttribute('aria-pressed'),
            rows:(saved.rows||[]).map(r=>r.id),confirmed:(saved.actions||[]).filter(a=>a.text.includes('已确认')).map(a=>a.id),
            threshold:saved.settings?.nearLarge,status:document.querySelector('[data-bigo=status]').textContent})""")
        clicks,confirmed = data["clicks"],data["confirmed"]
        if name in ("baseline","hidden_modal","double"):
            ok = clicks == ["101"] and data["state"]=="video-player-digged" and confirmed==["101"]
        elif name=="id_only":
            ok = clicks==["101"] and "102" not in data["rows"] and data["next"]==1
        elif name=="overlay":
            ok = data["foreground"]=="202" and "101" not in clicks+data["rows"]+confirmed
        elif name=="rollback":
            ok = clicks==["101"] and not confirmed
        elif name=="cross_tab":
            ok = "440" not in data["rows"] and data["threshold"]==0.95
        elif name=="slow":
            ok = data["next"]==0 and not clicks
        else:
            ok = not clicks and not confirmed and "202" not in data["rows"]
        return ok,data
    finally:
        page.close()


if __name__ == "__main__":
    if not (EXT/"content.js").is_file():
        sys.exit("参数应为含 extension 子目录的 BigO 根目录")
    failures=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("BIGO_CHROMIUM"),args=["--disable-gpu"])
        try:
            for case,setup in CASES.items():
                try:
                    passed,result=replay(browser,case,setup)
                except PWTimeout as exc:
                    passed,result=False,{"timeout":str(exc)}
                failures += int(not passed)
                print("PASS" if passed else "FAIL",case,json.dumps(result,ensure_ascii=False),flush=True)
        finally:
            browser.close()
    print(f"{len(CASES)-failures} passed, {failures} failed")
    sys.exit(int(bool(failures)))
