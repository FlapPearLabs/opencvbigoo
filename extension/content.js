(() => {
  "use strict";
  const defaults = { windowSeconds: 8, captureInterval: 1, conf: 0.6,
    nearLarge: 0.60, exposure: 0, streak: 2 };
  const settings = {...defaults};
  const panel = document.createElement("div");
  panel.className = "bigo-panel";
    panel.innerHTML = `
      <header>
        <div class="bigo-title">
          <span class="bigo-dot"></span>
          BigO <span class="bigo-version">0.4</span>
          <small data-bigo="status">启动中…</small>
        </div>
        <button data-bigo="run" class="bigo-btn primary" disabled>开始扫描</button>
        <button data-bigo="toggle" class="bigo-iconbtn" title="收起/展开">−</button>
      </header>
      <div class="bigo-body">

        <div class="bigo-row">
          <span>自动操作</span>
          <label><input data-bigo="like" type="checkbox">点赞</label>
          <label><input data-bigo="collect" type="checkbox">收藏</label>
          <label><input data-bigo="next" type="checkbox">下滑</label>
        </div>
        <div data-bigo="flash" role="status" class="bigo-flash">默认只看榜单。仅用于已确认的成人内容。</div>
        <div class="bigo-card">
          <div class="bigo-model" data-bigo="model">正在检测本机服务…</div>
          <div class="bigo-current">

            <div class="bigo-current-info">
              <div class="bigo-current-url" data-bigo="currentUrl">—</div>
              <div class="bigo-stats">
                <div>富有<b data-bigo="score">—</b></div>
                <div>慷慨<b data-bigo="total">—</b></div>
                <div>采样<b data-bigo="frames">0</b></div>
                <div>连击<b data-bigo="hits">0</b></div>
              </div>
              <div class="bigo-video-status" data-bigo="videoStatus">⏳ 等待视频…</div>
            </div>
          </div>
          <div class="bigo-row">
            <button data-bigo="collectNow" class="bigo-btn">手动收藏</button>
            <button data-bigo="likeNow" class="bigo-btn primary">手动点赞</button>
            <button data-bigo="nextNow" class="bigo-btn">下一条</button>
          </div>
        </div>

        <!-- 三个榜 -->
        <div class="bigo-card">
          <div class="bigo-tabs">
            <button class="bigo-tab active" data-bigo-tab="chest" data-bigo="boardChest">富有榜</button>
            <button class="bigo-tab" data-bigo-tab="exposure" data-bigo="boardExposure">露出榜</button>
            <button class="bigo-tab" data-bigo-tab="generous" data-bigo="boardGenerous">慷慨榜</button>
          </div>
          <div class="bigo-list" data-bigo="leaderboard"></div>
        </div>

        <!-- 点赞记录 -->
        <details class="bigo-card">
          <summary>最近操作 (<span data-bigo="likeCount">0</span>)</summary>
          <div class="bigo-list" data-bigo="likes"></div>
        </details>

        <!-- 高级设置（折叠） -->
        <details class="bigo-advanced">
          <summary>高级设置</summary>
          <div class="bigo-advanced-body">
            <div class="bigo-row"><label>检测时长（秒）</label><input data-bigo="windowSeconds" type="number" min="2" max="30" step="1" /></div>
            <div class="bigo-row"><label>截图间隔（秒）</label><input data-bigo="captureInterval" type="number" min="0.6" max="5" step="0.1" /></div>
            <div class="bigo-row"><label>检测门槛（自动至少 0.85）</label><input data-bigo="conf" type="number" min="0.05" max="1" step="0.05" /></div>
            <div class="bigo-row"><label>富有分下限</label><input data-bigo="nearLarge" type="number" min="0" max="1" step="0.01" /></div>
            <div class="bigo-row"><label>露出分下限（0 不限）</label><input data-bigo="exposure" type="number" min="0" max="1" step="0.01" /></div>
            <div class="bigo-row"><label>连击次数</label><input data-bigo="streak" type="number" min="1" max="5" step="1" /></div>
            <div class="bigo-row"><button data-bigo="saveSettings" class="bigo-btn primary">保存设置</button></div>
          </div>
        </details>

        <!-- 底部操作 -->
        <div class="bigo-row bigo-bottom">
          <button data-bigo="export" class="bigo-btn small">导出榜单</button>
          <button data-bigo="inspect" class="bigo-btn small">一键自检</button>
          <button data-bigo="health" class="bigo-btn small">连接模型</button>
          <button data-bigo="restart" class="bigo-btn small">清空记录</button>
        </div>


      </div>
    `;
    document.documentElement.appendChild(panel);
  const el = name => panel.querySelector('[data-bigo="' + name + '"]');
  const message = (text, error = false) => {
    el("flash").textContent = text;
    el("flash").style.color = error ? "#fca5a5" : "#93c5fd";
  };
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const send = async (type, args = {}) => {
    const res = await chrome.runtime.sendMessage({type, ...args});
    if (!res || res.error) throw Error(res?.error || "扩展连接已失效，请刷新");
    return res.data;
  };
  let run = null, current = null, board = "chest", rows = [], actions = [];
  let checking = false, busy = false, ready = false, lastMedia = null, generation = 0;
  const fields = {chest:"size", exposure:"exposure", generous:"total"};
  const sorted = () => [...rows].sort((a,b) => b[fields[board]] - a[fields[board]]);
  const link = id => /^\d+$/.test(id) ? "https://www.douyin.com/video/" + id : "";
  const format = score => Number.isFinite(score) ? score.toFixed(3) : "—";
  const manualKeys = ["likeNow","collectNow","nextNow"];
  const outstanding = new Set();
  const uid = crypto.randomUUID();

  // 历史记录不直接写入宿主网页的普通 DOM。
  function privateList(name) {
    const shadow = el(name).attachShadow({mode:"closed"});
    const style = document.createElement("style");
    style.textContent = `
      ol{padding:0;margin:0;list-style:none;color:#a7b3c5;font:12px/1.5 system-ui,sans-serif}
      li{padding:6px 2px;display:flex;gap:9px;align-items:center;border-bottom:1px solid #283142}
      li:last-child{border:0} img{width:34px;height:40px;border-radius:5px;object-fit:cover}
      a{color:#d9e3f0;text-decoration:none} a:hover{text-decoration:underline}
      b{color:#65e3c3;font-size:15px;margin-left:auto;font-variant-numeric:tabular-nums}
      span{overflow-wrap:anywhere} small{display:block;font-size:11px;color:#94a7bf}
    `;
    const list = document.createElement("ol");
    shadow.append(style, list);
    return list;
  }
  const ranking = privateList("leaderboard"), history = privateList("likes");
  function lists() {
    el("likeCount").textContent = actions.length;
    history.replaceChildren(...actions.slice(-10).reverse().map(a => {
      const li = document.createElement("li");
      li.textContent = new Date(a.ts).toLocaleTimeString() + " · " + a.text + " · " + a.id;
      return li;
    }));
    for (const tab of panel.querySelectorAll(".bigo-tab")) tab.classList.toggle("active",tab.dataset.bigoTab===board);
    ranking.replaceChildren(...sorted().slice(0,10).map((r,i) => {
      const item=document.createElement("li");
      const index=document.createElement("span"), image=document.createElement("img");
      const meta=document.createElement("span"), a=document.createElement("a");
      const extra=document.createElement("small"), score=document.createElement("b");
      index.textContent=String(i+1).padStart(2,"0");
      const thumb=r.thumbs?.[fields[board]];
      if (thumb) image.src="data:image/jpeg;base64,"+thumb;
      else image.hidden=true;
      if (link(r.id)) a.href=link(r.id);
      a.rel="noreferrer noopener";
      a.target="_blank";
      a.textContent=link(r.id) ? r.id : "无固定链接";
      extra.textContent="富有 "+format(r.size)+" · 露出 "+format(r.exposure);
      score.textContent=format(r[fields[board]]);
      meta.append(a,extra);
      item.append(index,image,meta,score);
      return item;
    }));
    if (!rows.length) ranking.textContent="尚无匹配视频";
  }
  function render() {
    el("status").textContent=checking ? "自检中" : busy ? "确认中" : run ? "扫描中" : "已停止";
    el("run").textContent=run ? "停止" : "开始扫描";
    el("run").disabled=!ready || (!run && busy);
    panel.querySelector(".bigo-dot").classList.toggle("on", !!run);
    for (const k of ["like","collect","next"]) el(k).disabled=!!run || busy;
    for (const k of [...manualKeys,"saveSettings","restart"]) el(k).disabled=busy || !ready;
    el("inspect").disabled=!ready || busy || !!run;
    el("health").disabled=busy || !!run;
    el("frames").textContent=current?.frames || 0;
    el("hits").textContent=current?.hits || 0;
    el("score").textContent=format(current?.score);
    el("total").textContent=format(current?.total);
    el("currentUrl").textContent=current?.id ? "视频 "+current.id : "等待推荐视频";
    el("videoStatus").textContent=current?.status || "—";
  }
  function restore(saved) {
    if (!saved) return;
    rows=saved.rows || [];
    actions=saved.actions || [];
    generation=saved.generation || 0;
    Object.assign(settings,saved.settings);
  }
  // 同源标签页共用一把短写锁，清空或设置变更使旧扫描失效。
  const locked = (key,fn) => navigator.locks.request("bigo-04-"+key,fn);
  async function write(kind, update) {
    const expected=generation;
    return locked("storage",async () => {
      const {bigo_v3:saved}=await chrome.storage.local.get("bigo_v3");
      if (saved) restore(saved);
      if (kind==="data" && generation!==expected) {
        lists();
        throw Error("记录或参数已在其他页面变更，请重新开始");
      }
      if (!update()) return;
      if (kind!=="data") generation++;
      await chrome.storage.local.set({bigo_v3:{rows,actions,settings,generation,writer:uid}});
      lists();
    });
  }

  function visibleArea(node) {
    const r=node.getBoundingClientRect();
    if (node.hidden || (node.checkVisibility && !node.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))) return 0;
    return Math.max(0,Math.min(r.right,innerWidth)-Math.max(0,r.left))*
           Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(0,r.top));
  }
  const feedSelector='[data-e2e="feed-active-video"]';
  const scopeSelector=feedSelector+',[data-e2e="feed-item"],[data-aweme-id],[data-item-id],article';
  function blocked() {
    return [...document.querySelectorAll('[role="dialog"][aria-modal="true"],[data-e2e="login-modal"]')].some(visibleArea);
  }
  function front(node,container) {
    const r=node.getBoundingClientRect();
    const x=(Math.max(0,r.left)+Math.min(innerWidth,r.right))/2;
    const y=(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2;
    const top=document.elementsFromPoint(x,y).find(n=>!panel.contains(n));
    return top && (top===node || container.contains(top)) && (top.tagName!=="VIDEO" || top===node);
  }
  let problem="";
  function unavailable(reason) { problem=reason; return null; }
  function active() {
    if (document.hidden) return unavailable("标签页不在前台");
    if (blocked()) return unavailable("请先关闭弹窗");
    const modal=new URL(location.href).searchParams.get("modal_id");
    const route=modal || location.pathname.match(/^\/video\/(\d+)/)?.[1];
    const feeds=[...document.querySelectorAll(feedSelector)].filter(visibleArea);
    if (feeds.length>1) return unavailable("正在切换播放器");
    const candidates=[...(feeds[0] || document).querySelectorAll("video")]
      .filter(v=>visibleArea(v)>10000 && (!v.closest('[data-e2e="feed-video"]') || v.closest(feedSelector)));
    if (candidates.length!==1) return unavailable("等待唯一可见的推荐视频");
    const video=candidates[0], root=feeds[0] || video.closest(scopeSelector) || video.parentElement;
    const ids=[root.dataset.e2eVid,root.dataset.awemeId,root.dataset.itemId,root.dataset.vid,route].filter(Boolean);
    if (new Set(ids).size!==1 || !link(ids[0])) return unavailable("无法确认视频编号，或前景与推荐流冲突");
    if (!front(video,root)) return unavailable("当前视频被遮挡");
    const source=video.srcObject || video.currentSrc || video.src;
    if (!source || video.readyState<2 || !video.videoWidth || !video.videoHeight) return unavailable("等待视频画面就绪");
    return {video,root,source,id:ids[0]};
  }
  function same(v) {
    const other=active();
    return !!other && v.video===other.video && v.source===other.source && v.id===other.id && v.root===other.root;
  }
  function synchronized(v) {
    if (!lastMedia) return true;
    return (v.id===lastMedia.id)===(v.source===lastMedia.source);
  }
  function remember(v) { lastMedia={id:v.id,source:v.source}; }
  function jpeg(video, limit, quality) {
    const factor = Math.min(1, limit / Math.max(video.videoWidth, video.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(video.videoWidth * factor);
    canvas.height = Math.round(video.videoHeight * factor);
    canvas.getContext("2d").drawImage(video,0,0,canvas.width,canvas.height);
    return canvas.toDataURL("image/jpeg",quality).split(",")[1];
  }
  async function frame(video) {
    try {
      return {image: jpeg(video,960,0.82), thumb:jpeg(video,96,0.55)};
    } catch (err) {
      if (err.name !== "SecurityError") throw err;
      const r = video.getBoundingClientRect();
      const rect = {x:Math.max(0,r.left), y:Math.max(0,r.top), vw:innerWidth, vh:innerHeight};
      rect.w = Math.min(r.right,innerWidth)-rect.x;
      rect.h = Math.min(r.bottom,innerHeight)-rect.y;
      panel.style.visibility = "hidden";
      try {
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        return {image:await send("capture",{rect}), thumb:null};
      } finally { panel.style.visibility = ""; }
    }
  }

  function rank(id, data, thumb) {
    let row = rows.find(r => r.id === id);
    if (!row) {
      row = {id, thumbs:{}};
      rows.push(row);
      if (rows.length > 200) rows.shift();
    }
    let changed = false;
    for (const [key, value] of Object.entries({size:data.size_score, exposure:data.exposure, total:data.total_score})) {
      if (row[key] === undefined || value > row[key]) {
        changed = true;
        row[key] = value;
        row.thumbs[key] = thumb;
      }
    }
    return changed;
  }

  const controls = {
    like: '[data-e2e="video-player-digg"],[data-e2e="like-icon"],[data-e2e="video-like"],[aria-label="点赞"],[aria-label="取消点赞"]',
    collect: '[data-e2e="video-player-collect"],[data-e2e="collect-icon"],[data-e2e="favorite-icon"],[data-e2e="video-collect"],[aria-label="收藏"],[aria-label="取消收藏"]',
    next: '[data-e2e="video-switch-next-arrow"],[data-e2e="video-next"],[data-e2e="feed-next"],[aria-label="下一条"],[title="下一条"]'
  };
  const names = {like:"点赞", collect:"收藏", next:"下滑"};
  function control(v, kind) {
    const matches = root => [...root.querySelectorAll(controls[kind])].filter(node =>
      visibleArea(node) && !node.closest('.bigo-panel,[data-e2e*="comment"],[disabled],[aria-disabled="true"]'));
    const local = matches(v.root);
    const nodes = local.length ? local : matches(document).filter(node => {
      const feed = node.closest('[data-e2e="feed-item"],[data-e2e="feed-active-video"],article,[data-aweme-id],[data-item-id]');
      return feed ? feed.contains(v.video) : kind === "next";
    });
    const buttons = new Set(nodes.map(node => node.closest('button,[role="button"]') || node));
    const unique=[...buttons].filter(b=>![...buttons].some(other=>other!==b && other.contains(b)));
    return unique.length===1 ? unique[0] : null;
  }
  function selected(btn, kind) {
    if (!btn) return null;
    const states = new Set();
    for (const node of [btn, ...btn.querySelectorAll('[data-e2e-state],[aria-pressed],[data-state],[aria-label],[data-active],[title]')]) {
      const state = node.getAttribute("data-e2e-state");
      if (kind === "like" && state === "video-player-no-digged") states.add(false);
      if (kind === "like" && state === "video-player-digged") states.add(true);
      if (kind === "collect" && state === "video-player-no-collect") states.add(false);
      if (kind === "collect" && ["video-player-collect","video-player-collected"].includes(state)) states.add(true);
      for (const attr of ["aria-pressed","data-active","data-state"]) {
        const flag=node.getAttribute(attr);
        if (["true","1","on","active","checked"].includes(flag)) states.add(true);
        if (["false","0","off","inactive","unchecked"].includes(flag)) states.add(false);
      }
      for (const name of ["aria-label","title"]) {
        const label=node.getAttribute(name)?.trim() || "";
        if (label.startsWith("取消"+names[kind]) || label.startsWith("已"+names[kind])) states.add(true);
        if (label===names[kind] || label==="未"+names[kind]) states.add(false);
      }
    }
    return states.size===1 ? [...states][0] : null;
  }

  async function advance(v, btn) {
    if (!btn) throw Error("下一条按钮缺失或不唯一，请手动切换");
    message("正在核对新视频和画面…");
    btn.click();
    const until=performance.now()+4500;
    while (performance.now()<until) {
      await delay(100);
      const now=active();
      if (now && now.id!==v.id && now.source!==v.source) {
        await delay(180);
        if (same(now)) { remember(now); message("已切换至 "+now.id); return; }
      }
    }
    throw Error("下滑后未确认新视频与新画面，已停止。请手动切换");
  }

  async function act(v,kind,token) {
    if (token!==run || busy) return;
    busy=true;
    render();
    try {
      await navigator.locks.request("bigo-04-action",{ifAvailable:true},async lock => {
        if (!lock) throw Error("另一个标签页正在操作，请稍后再试");
        if (run!==token) return;
        if (!same(v) || !synchronized(v)) throw Error("画面已切换，取消后续操作");
        remember(v);
        const btn=control(v,kind);
        if (btn && !front(btn,btn)) throw Error(names[kind]+"按钮被遮挡，请关闭浮层");
        const key=v.id+"/"+kind;
        if (outstanding.has(key)) throw Error("上一次"+names[kind]+"结果不明，请人工核对后刷新");
        if (kind==="next") {
          outstanding.add(key);
          await advance(v,btn);
          outstanding.delete(key);
          return;
        }
        const state=selected(btn,kind);
        if (state===null) throw Error("无法确认"+names[kind]+"状态，已停止，未点击该按钮");
        if (state) { message("已"+names[kind]+"，跳过"); return; }
        const epoch=generation;
        message("等待页面确认"+names[kind]+"…");
        outstanding.add(key);
        const icon=btn.querySelector('[role="img"]');
        (typeof icon?.click==="function" ? icon : btn).click();
        // 已经发出的动作不能撤销。停止后继续核对这一次，绝不追加后续动作。
        let since=0;
        const until=performance.now()+2600;
        while (performance.now()<until) {
          await delay(50);
          if (!same(v) || epoch!==generation) break;
          if (selected(control(v,kind),kind)!==true) { since=0; continue; }
          const t=performance.now();
          since ||= t;
          if (t-since<600) continue;
          await write("data",()=>{
            actions=[...actions.slice(-99),{id:v.id,ts:Date.now(),text:names[kind]+"已确认"}];
            return true;
          });
          outstanding.delete(key);
          message(names[kind]+"已确认 · "+v.id);
          return;
        }
        throw Error(names[kind]+"状态未稳定，请人工核对，已停止");
      });
    } finally { busy=false; render(); }
  }

  function stop() {
    run?.release?.();
    run=null;
    if (current) current.status="已停止 · 上次采样";
    render();
  }
  async function health() {
    try {
      const h=await send("health");
      const aux=h.auxiliary==="skin" ? "肤色估算" : (h.auxiliary || "本机");
      el("model").textContent=h.device+" · 自训 + 姿态 + "+aux+" · 露出上限 "+(h.max ?? 1);
      el("exposure").max=h.max ?? 1;
      return h;
    } catch (err) {
      el("model").textContent="本机模型未连接 · 请检查启动窗口";
      throw err;
    }
  }
  function overlaps(a,b) {
    if (!a || !b) return true;
    const intersection=Math.max(0,Math.min(a.x2,b.x2)-Math.max(a.x1,b.x1))*
                       Math.max(0,Math.min(a.y2,b.y2)-Math.max(a.y1,b.y1));
    return intersection>=0.25*Math.min((a.x2-a.x1)*(a.y2-a.y1),(b.x2-b.x1)*(b.y2-b.y1));
  }
  async function sample(v,token) {
    const {image,thumb}=await frame(v.video);
    if (run!==token || !same(v)) return null;
    const data=await send("infer",{body:{
      image_base64:image,conf_threshold:settings.conf,
      near_large_threshold:settings.nearLarge,exposure_threshold:settings.exposure
    }});
    return run===token && same(v) ? {data,thumb} : null;
  }
  async function scan(token) {
    const h=await health();
    if (token!==run) return;
    if (settings.exposure>h.max) throw Error("当前露出分最高 "+h.max+"，请调低下限或启用辅助模型");
    message((Object.keys(names).filter(k=>token[k]).map(k=>names[k]).join(" / ") || "只看榜单")+" · 按 Esc 停止");
    let waiting=performance.now();
    while (run===token) {
      const v=active();
      if (!v || !synchronized(v)) {
        const reason=v ? "编号和画面尚未同步" : problem;
        if (performance.now()-waiting>5500) throw Error(reason+"，请检查页面");
        current={status:reason};
        render();
        await delay(220);
        continue;
      }
      remember(v);
      const entry=current={id:v.id,frames:0,hits:0,status:"取帧中"};
      render();
      let acted=false,lastTime=-1,lastProgress=performance.now(),previous=null;
      const start=performance.now(), windowMs=settings.windowSeconds*1000;
      while (run===token && same(v)) {
        const t=performance.now();
        if (v.video.currentTime===lastTime) {
          if (t-lastProgress>windowMs) throw Error("画面未推进，请恢复播放");
          await delay(200);
          continue;
        }
        lastProgress=t;
        lastTime=v.video.currentTime;
        const result=await sample(v,token);
        if (!result || run!==token || !same(v)) break;
        const {data,thumb}=result;
        entry.frames++;
        entry.score=data.size_score;
        entry.total=data.total_score;
        const hit=data.breast_detected && data.should_like &&
          data.confidence>=Math.max(.85,settings.conf) && data.size_score>=settings.nearLarge &&
          data.exposure>=settings.exposure;
        entry.hits=hit ? (overlaps(previous,data.chest_roi) ? entry.hits+1 : 1) : 0;
        previous=hit ? data.chest_roi : null;
        const decision=data.decision==="manual" ? " · 人工确认" : hit ? " · 命中" : "";
        entry.status=(data.breast_detected ? "置信度 "+format(data.confidence)+" · 露出 "+format(data.exposure)+decision : "本帧未匹配")
          +" · "+Math.round(performance.now()-t)+" ms";
        const prior=rows.find(row=>row.id===v.id);
        if (data.breast_detected && (!prior || data.size_score>prior.size || data.exposure>prior.exposure || data.total_score>prior.total)) {
          await write("data",()=>run===token && same(v) && rank(v.id,data,thumb));
        }
        if (run!==token || !same(v)) break;
        render();
        if (!acted && entry.hits>=settings.streak) {
          acted=true;
          for (const kind of ["like","collect"]) if (token[kind]) await act(v,kind,token);
        }
        if (token.next && (acted || performance.now()-start>=windowMs)) {
          if (entry.frames<settings.streak) throw Error("采样不足，未下滑。请增加检测时长");
          await act(v,"next",token);
          break;
        }
        await delay(Math.max(50,settings.captureInterval*1000-(performance.now()-t)));
      }
      waiting=performance.now();
      await delay(120);
    }
  }
  function collapse(value) {
    panel.querySelector(".bigo-body").style.display = value ? "none" : "";
    el("toggle").textContent = value ? "+" : "−";
  }
  chrome.runtime.onMessage.addListener(msg => { if (msg.type === "show") collapse(false); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && run) { stop(); message("标签页已隐藏，扫描停止"); }
  });
  window.addEventListener("pagehide",stop);
  const fail = err => message(err.message === "Failed to fetch" ? "无法连接本地 API，请运行 start_api.bat" : err.message, true);
  function handle(key, fn) {
    el(key).addEventListener("click", async e => {
      if (!e.isTrusted) return;
      try { await fn(); } catch (err) { fail(err); }
    });
  }
  async function init() {
    const {bigo_v3:saved} = await chrome.storage.local.get("bigo_v3");
    restore(saved);
    for (const key of Object.keys(defaults)) el(key).value = settings[key];
    handle("run", () => {
      if (run) { stop(); message("已停止"); return; }
      if (busy) return;
      const token = run = {};
      for (const key of Object.keys(controls)) {
        token[key] = el(key).checked;
        el(key).disabled = true;
      }
      current = null;
      render();
      message("正在连接模型…");
      const abort=err=>{
        if (run===token) { stop(); fail(err); collapse(false); }
      };
      navigator.locks.request("bigo-04-scan",{ifAvailable:true},lock=>{
        if (run!==token) return;
        if (!lock) throw Error("另一个标签页正在扫描，请先停止");
        const stopped=new Promise(resolve=>{token.release=resolve;});
        scan(token).catch(abort);
        return stopped;
      }).catch(abort);
    });
    handle("toggle", () => collapse(el("toggle").textContent === "−"));
    for (const key of Object.keys(controls)) handle(key+"Now", async () => {
      if (busy) return;
      stop();
      const v = active();
      if (!v) throw Error(problem);
      await act(v,key,null);
    });
    for (const tab of panel.querySelectorAll(".bigo-tab")) handle(tab.dataset.bigo, () => {
      board = tab.dataset.bigoTab;
      lists();
    });
    handle("inspect", async () => {
      const v = active();
      if (!v) throw Error(problem);
      if (!synchronized(v)) throw Error("编号和画面尚未同步");
      const flags = ["like","collect"].map(key => {
        const btn = control(v,key);
        const value = selected(btn,key);
        return names[key] + (btn ? (value === null ? "状态不明" : value ? "已选中" : "未选中") : "未找到");
      });
      flags.push(control(v,"next") ? "有下滑按钮" : "下滑按钮不明");
      const info=[v.id,...flags].join(" · ");
      message(info);
      checking=busy=true;
      render();
      try {
        const h=await health();
        if (settings.exposure>h.max) throw Error("当前露出分最高 "+h.max+"，请调低下限或启用辅助模型");
        if (!same(v)) throw Error("画面已切换，请重新自检");
        const started=performance.now();
        const result=await sample(v,null);
        if (!result) throw Error("画面已切换，请重新自检");
        remember(v);
        const mode=result.thumb ? "视频直读" : "屏幕裁剪";
        const time=Math.round(performance.now()-started);
        current={id:v.id,score:result.data.size_score,total:result.data.total_score,frames:1,
          status:mode+" · 推理完成 "+time+" ms · 未操作，未写榜"};
        message(info+" · "+(result.data.breast_detected ? "已匹配" : "未匹配"));
      } finally { checking=busy=false; render(); }
    });
    handle("health", async () => message("模型已加载 · " + (await health()).device));
    handle("saveSettings", async () => {
      const keys = Object.keys(defaults);
      if (keys.some(k => !el(k).value || !el(k).reportValidity())) throw Error("请检查参数范围");
      const next=Object.fromEntries(keys.map(k=>[k,Number(el(k).value)]));
      if (next.windowSeconds<=(next.streak-1)*next.captureInterval) throw Error("检测时长太短，请增加时长或减少连击");
      stop();
      await write("settings",()=>{ Object.assign(settings,next); return true; });
      message("已保存，请重新开始扫描");
    });
    handle("restart", async () => {
      if (!confirm("清空本机 BigO 榜单及操作记录？")) return;
      stop();
      current = null;
      await write("clear",()=>{ rows=[]; actions=[]; return true; });
      render();
      message("记录已清空");
    });
    handle("export", () => {
      const lines = ["rank,size,exposure,generous,url"];
      sorted().forEach((r,i) => lines.push([i+1,r.size,r.exposure,r.total,link(r.id)].join(",")));
      const a = document.createElement("a");
      a.download = "BigO-" + board + ".csv";
      a.href = URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href),1000);
    });
    chrome.storage.onChanged?.addListener((changes, area) => {
      const saved=changes.bigo_v3?.newValue;
      if (area!=="local" || !saved || saved.writer===uid) return;
      const changed=saved.generation!==generation || Object.keys(defaults).some(k=>saved.settings?.[k]!==settings[k]);
      restore(saved);
      if (changed) {
        stop();
        current=null;
        for (const k of Object.keys(defaults)) el(k).value=settings[k];
        message("其它标签页修改了记录或设置，已停止");
      }
      lists();
      render();
    });
    document.addEventListener("keydown",e=>{
      if (e.isTrusted && e.key==="Escape" && run) { stop(); message("已停止"); }
    },true);
    ready=true;
    lists();
    render();
    health().catch(()=>{});
  }
  init().catch(fail);
})();
