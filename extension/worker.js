// Only these operations are available to the content script. Never proxy arbitrary URLs.
chrome.action.onClicked.addListener(tab => {
  chrome.tabs.sendMessage(tab.id, {type: "show"}).catch(() => {});
});

async function request(type, body) {
  const res = await fetch("http://127.0.0.1:17860/" + type, {
    method: body ? "POST" : "GET",
    headers: body ? {"Content-Type": "application/json"} : {},
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(type === "health" ? 4000 : 20000),
    redirect: "error",
  });
  if (!res.ok) throw Error(type + " HTTP " + res.status);
  const data = await res.json();
  if (type === "health") {
    if (data.api_version !== "0.4.0" || !data.ok || !data.breast_model_loaded) throw Error("请启动新版 API，确认 best.pt 已加载");
    return {device:data.device, auxiliary:data.auxiliary, max:data.exposure_max, auto:data.auto_confidence};
  }
  if (typeof data.breast_detected !== "boolean" || typeof data.should_like !== "boolean" ||
      ![data.size_score, data.total_score, data.exposure, data.confidence].every(
        n => Number.isFinite(n) && n >= 0 && n <= 1)) throw Error("推理响应格式异常");
  const {breast_detected,should_like,decision,size_score,exposure,total_score,confidence,chest_roi,
         breast_exposed,breast_covered} = data;
  return {breast_detected,should_like,decision,size_score,exposure,total_score,confidence,chest_roi,
          breast_exposed,breast_covered};
}

async function capture(tab, rect) {
  const active = async () => {
    const [current] = await chrome.tabs.query({windowId: tab.windowId, active: true});
    if (current?.id !== tab.id) throw Error("请保持当前视频标签页在前台");
  };
  await active();
  let url;
  try {
    url = await chrome.tabs.captureVisibleTab(tab.windowId, {format:"png"});
  } catch {
    throw Error("跨域视频，请点击 BigO 工具栏图标授权，再开始扫描");
  }
  await active();
  const bitmap = await createImageBitmap(await (await fetch(url)).blob());
  try {
    const sx = bitmap.width / rect.vw, sy = bitmap.height / rect.vh;
    const scale = Math.min(1, 960 / Math.max(rect.w * sx, rect.h * sy));
    const canvas = new OffscreenCanvas(Math.round(rect.w*sx*scale), Math.round(rect.h*sy*scale));
    canvas.getContext("2d").drawImage(bitmap, rect.x*sx, rect.y*sy, rect.w*sx, rect.h*sy,
      0, 0, canvas.width, canvas.height);
    const blob = await canvas.convertToBlob({type:"image/jpeg", quality:0.82});
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let binary = "";
    for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(binary);
  } finally {
    bitmap.close();
  }
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id || sender.frameId !== 0 || !sender.tab ||
      !sender.url?.startsWith("https://www.douyin.com/")) return;
  let task;
  if (msg.type === "health") task = request("health");
  else if (msg.type === "infer") task = request("infer", msg.body);
  else if (msg.type === "capture") task = capture(sender.tab, msg.rect);
  else return;
  task.then(data => reply({data}), e => reply({error: e.message}));
  return true;
});
