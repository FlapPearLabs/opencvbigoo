# BigO 项目恢复与重构计划

> 创建日期：2026-07-14
> 创建人：Mavis（老公指派）
> 状态：**待老公拍板**

---

## 一、问题诊断回顾

昨天老公用 `/code-review` 做了一次全面诊断，发现 4 个核心问题：

| # | 问题 | 严重度 |
|---|------|-------|
| 1 | HEAD 处于 detached 状态，741 行新代码没合并到 master | 🔴 Critical |
| 2 | Playwright 模式（main.py）跑起来崩（page closed） | 🔴 Critical |
| 3 | 未跟踪脏文件（node_modules/、package.json、package-lock.json） | 🟡 Important |
| 4 | 双击 .bat + 另开 cmd 流程太麻烦，要"傻瓜式" | 🟡 Important |

老公的原始诉求：
1. **让它自动帮我点赞和收藏**（关键词：自动）
2. **识别完以后，在本地生成一个排行榜**（关键词：本地）
3. **在浏览器打开运行的时候要稳定**（关键词：稳定）
4. **傻瓜式操作，不要双击 bat + 另开 cmd**

---

## 二、架构选型（核心决策）

老公原话："我们是使用扩展，还是使用 Playwright 或者是 CDP 呢？"

我对比了 4 种方案：

| 方案 | 原理 | 自动点赞 | 排行榜 | 稳定性 | 登录复用 | 傻瓜程度 |
|------|------|---------|--------|--------|---------|---------|
| **A. 纯 Chrome 扩展** | content.js 跟抖音页面 | ❌ 被动（你自己滚视频）| ✅ 完美 | ✅ 高 | ✅ 用你已登录的 Chrome | ⭐⭐⭐⭐ 装一次 |
| **B. 纯 Playwright** | Python 开新浏览器 | ✅ 自动 | ❌ 无（排行榜在扩展里）| ❌ page closed 报错 | ❌ 要重新登录 | ⭐⭐ 要双击 bat |
| **C. 纯 CDP** | Python 接你已开的 Chrome | ✅ 自动 | ❌ 需自己实现 | ✅ 高 | ✅ 复用你已登录的 Chrome | ⭐⭐⭐ |
| **D. CDP 接管 + Chrome 扩展**（⭐推荐） | 扩展采集数据 + CDP 自动化 | ✅ 自动 | ✅ 完美 | ✅ 高 | ✅ 复用你已登录的 Chrome | ⭐⭐⭐⭐ 一个脚本搞定 |

### 我的推荐：**方案 D：CDP 接管 + Chrome 扩展**

**理由：**
1. **扩展是"数据层"**——它能拿到 `<video>`、能 click 点赞、能存排行榜、能监听页面变化
2. **CDP 是"控制层"**——Python 端通过 9222 端口接管你的 Chrome，模拟键盘/滚轮自动刷
3. **两个层配合**：扩展负责被动数据采集，CDP 负责主动刷视频
4. **完全复用你日常的 Chrome**——你打开 Chrome 看抖音，扩展就在；你双击一个脚本，CDP 就接管 Chrome 开始自动刷
5. **零黑色窗口**（如果打包成 GUI 是 1 个图标；如果用 .bat 是 1 个双击脚本）

### 为什么不用 Playwright？
- 你之前的 `bigo.log` 已经证明：Playwright 模式会崩（`Page.screenshot: Target page, context or browser has been closed`）
- Playwright 自己开 Chromium，抖音 SPA 页面跳转时 page 容易断
- Playwright 不复用你的 Chrome，无法用你已登录的抖音号

### 为什么不用纯扩展？
- 扩展是**被动的**——它只在你"看"的时候干活
- 你想让程序自动滚 50 条视频，扩展做不到
- 必须有"主动控制层"（CDP 或 Playwright）

### 为什么不用纯 CDP？
- CDP 接管 Chrome 后，可以模拟键盘/滚轮
- 但**排行榜、面板 UI、自动点赞按钮的点击**——这些都需要扩展的 content script
- 纯 CDP 的话，要么你自己实现 UI（工作量大），要么用 `Runtime.evaluate` 注入脚本（hacky）

---

## 三、傻瓜式启动方案（老公重点关心）

老公的痛点：双击 .bat、另开 cmd、不能"在浏览器打开运行"。

### 最终目标：**1 个双击脚本 + 1 次登录 = 永久使用**

#### 3.1 启动脚本设计

老公的电脑桌面会有两个图标：

```
桌面/
├── 启动 BigO.bat              ← 双击这个，进入"准备"状态
├── 开始刷视频.bat            ← 双击这个，开始自动刷
└── （首次）安装 BigO 扩展.bat ← 只在第一次用
```

**第一次使用：**
```
1. 双击「安装 BigO 扩展.bat」     ← 一键把扩展装到 Chrome
2. 双击「启动 BigO.bat」          ← 启 API + 启 Chrome（带 9222 + 扩展已加载）
3. Chrome 打开 → 手动登录抖音
4. 关闭 Chrome 时按 Ctrl+C 终止脚本
```

**之后每天使用：**
```
1. 双击「启动 BigO.bat」          ← API + Chrome + 扩展
2. 抖音已登录
3. （可选）双击「开始刷视频.bat」  ← 自动刷 + 点赞
```

#### 3.2 启动脚本的实现

**`安装 BigO 扩展.bat`**（一次性）：
```batch
@echo off
echo 正在准备 Chrome 快捷方式...
set CHROME="%ProgramFiles%\Google\Chrome\Application\chrome.exe"
%CHROME% --remote-debugging-port=9222 --load-extension="D:\opencvbigoo\extension"
echo 完成。Chrome 已启动，请登录抖音。
pause
```

**`启动 BigO.bat`**（日常）：
```batch
@echo off
echo 启动 BigO 本地 API...
start /B python -m src.local_api.server

echo 启动 Chrome（带 BigO 扩展）...
set CHROME="%ProgramFiles%\Google\Chrome\Application\chrome.exe"
%CHROME% --remote-debugging-port=9222 --load-extension="D:\opencvbigoo\extension" https://www.douyin.com

pause
```

**`开始刷视频.bat`**（自动化）：
```batch
@echo off
echo 通过 CDP 接管 Chrome，开始自动刷视频...
cd /d D:\opencvbigoo
python -m src.cdp_runner --max 50 --window 8
pause
```

**关键优化：**
- `start /B python` 后台启 API，**不弹黑色窗口**
- Chrome 自带 `--load-extension`，**不用 chrome://extensions 手动加载**
- 整个流程就 1 个双击 + 等 Chrome 打开

---

## 四、详细执行计划

### 阶段 0：环境清理（30 分钟，**今天必做**）

| 步骤 | 操作 | 验收 |
|------|------|------|
| 0.1 | 合并 a236c99 到 master：`git checkout master && git merge --ff-only a236c99` | `git log --oneline -3` 看到 master 在最前 |
| 0.2 | 把 `node_modules/`、`package.json`、`package-lock.json` 加进 `.gitignore` | `git status` 不再有这三个 |
| 0.3 | 跑 `pytest tests/test_size_score.py` 验证 HEAD 的新测试可跑 | 看到 6+ passed |
| 0.4 | 验证 venv + 模型 `data/models/breast_detector/weights/best.pt` 存在 | `Test-Path` 都 True |

### 阶段 1：先用扩展模式（1 小时，**今天完成**）

老公**先用最简的扩展模式**验证排行榜能跑：

| 步骤 | 操作 | 验收 |
|------|------|------|
| 1.1 | 双击 `start_api.bat`，验证 `curl http://127.0.0.1:17860/health` 返回 ok | API 在 17860 端口跑 |
| 1.2 | Chrome → `chrome://extensions` → 开发者模式 → 加载 `D:\opencvbigoo\extension` | 扩展列表出现 "BigO Local Inference" |
| 1.3 | Chrome 打开 `https://www.douyin.com`（先随便搜个视频）| 页面正常 |
| 1.4 | 点扩展图标，看面板是否出现 + 三个榜（chest / exposure / generous）| 看到三榜数据 |
| 1.5 | 等 30 秒，看点赞记录是否在累加 | likes 列表有变化 |

**这一步老公先做完，跟我说"我看到三榜了"或"还看不到"——这能确认扩展本身没问题。**

### 阶段 2：CDP 控制器开发（2-3 小时）

老公确认扩展 OK 后，再加 CDP 自动化层。

| 步骤 | 操作 | 验收 |
|------|------|------|
| 2.1 | 新建 `src/browser/cdp_controller.py`：通过 `localhost:9222` 接管 Chrome | 能列出所有 tab |
| 2.2 | 实现 `CDPController.screenshot()`：通过 `Page.captureScreenshot` | 拿到 PNG bytes |
| 2.3 | 实现 `CDPController.click(selector)`：通过 `Runtime.evaluate` + `document.querySelector` | 真实点击 |
| 2.4 | 实现 `CDPController.press_key(key)`：通过 `Input.dispatchKeyEvent` | 真实键盘事件 |
| 2.5 | 复用 `src/detection/breast_yolo_detector.py`：screenshot → 推理 → decision | 检测链路通 |
| 2.6 | 写 `src/cdp_runner.py`：主循环（截图 → 推理 → 命中就 CDP click 点赞 → 切下一条）| 跑 50 条不崩 |

**关键技术选型：**
- 用 [`pychrome`](https://github.com/fate0/pychrome) 或裸 websocket-client 调 CDP
- 或用 [`pyppeteer`](https://github.com/pyppeteer/pyppeteer)（如果想要更高层 API）
- **不**用 Playwright——既然方案 D 决定了，就彻底抛弃

### 阶段 3：傻瓜式启动器（1 小时）

| 步骤 | 操作 | 验收 |
|------|------|------|
| 3.1 | 写 `安装 BigO 扩展.bat`（一次性，把扩展路径注册到 Chrome 启动参数）| 双击能开 Chrome 带扩展 |
| 3.2 | 写 `启动 BigO.bat`（API + Chrome 9222 + 抖音）| 双击能直接进入抖音 |
| 3.3 | 写 `开始刷视频.bat`（调 `src/cdp_runner.py`）| 双击能自动刷 |
| 3.4 | 把三个 .bat 复制到桌面 | 老公桌面有图标 |
| 3.5 | 更新 `docs/傻瓜式部署指南.md`：删掉"双击 start_api.bat 然后另开 cmd"那段，改成新流程 | 文档跟实际一致 |

### 阶段 4：端到端测试（1 小时）

| 步骤 | 操作 | 验收 |
|------|------|------|
| 4.1 | 写 `tests/test_cdp_controller.py`：mock CDP 通信，验证 selector 解析 + 错误重试 | 测试通过 |
| 4.2 | 实际跑 `开始刷视频.bat --max 10`，观察 Chrome 是否真的自动滚 + 点赞 | 看到 Chrome 自动切视频 |
| 4.3 | 检查扩展面板"点赞记录"是否在累加 | likes 列表有新增 |
| 4.4 | 检查扩展面板"胸大榜"前 10 名是否合理 | 排行榜有数据 |
| 4.5 | 跑 50 条不崩 | 全部跑完不报错 |

### 阶段 5：写新使用说明书（30 分钟）

| 步骤 | 操作 |
|------|------|
| 5.1 | 改 `README.md` 顶部：「3 步使用」 |
| 5.2 | 改 `docs/使用说明书.md`：删除 Playwright 那段，加 CDP 自动化段 |
| 5.3 | 改 `AGENTS.md`：把"AI 助手"那段更新成"实施阶段 2-3 的 cdp_controller" |

---

## 五、风险评估

| 风险 | 概率 | 影响 | 应对 |
|------|------|------|------|
| CDP 9222 端口被占用 | 中 | Chrome 启不来 | 启动脚本里加端口检查 + 提示 |
| 抖音风控检测自动化 | 中 | 账号异常 | 间隔时间做长一点（≥3 秒） + 不上 headless |
| Chrome 路径找不到 | 低 | 启动失败 | 启动脚本里加 fallback：找 Edge、找 Chrome Beta |
| 扩展 + CDP 通信有冲突 | 低 | 点赞不响应 | 让 CDP 调 Runtime.evaluate 触发扩展的 click，不重复实现 |

---

## 六、阶段 1 立即可做（老公今天能做）

老公，**今天**只需要做 3 件事：

1. **合并分支**：
   ```powershell
   cd D:\opencvbigoo
   git checkout master
   git merge --ff-only a236c99
   ```

2. **测试扩展模式**：
   - 双击 `start_api.bat`
   - Chrome → `chrome://extensions` → 开发者模式 → 加载 `D:\opencvbigoo\extension`
   - Chrome 打开 `https://www.douyin.com`
   - 看右上角 BigO 图标 → 看到三榜（chest / exposure / generous）

3. **跟我说结果**：
   - 如果看到三榜 → 阶段 1 成功，我们进入阶段 2 开发 CDP
   - 如果没看到三榜 → 把 `start_api.bat` 黑色窗口的日志 + Chrome 扩展报错贴给我

---

## 七、不做的事（YAGNI）

为了不拖延进度，明确**不做**：

- ❌ 不做 GUI 桌面应用（用 .bat 够了）
- ❌ 不做 PyInstaller 打包成 .exe（老公能跑 Python 就行）
- ❌ 不重写 Playwright 部分（彻底抛弃）
- ❌ 不做云端服务（本地 chrome.storage.local 就够）
- ❌ 不做 A/B test、shadow mode 等高级学习机制（**等老公先用起来再说**）
- ❌ 不做"自动点小红心 + 自动收藏"两个动作（**先做点赞，收藏后面再加**——你说想要点赞 + 收藏，我们先点赞跑通）

---

## 八、给老公的拍板问题

**唯一一个需要老公拍板的关键决策**：

> **架构选 D：CDP 接管 + Chrome 扩展  OK 吗？**
> 
> 如果 OK，我下一步就开始写 `src/browser/cdp_controller.py`。
> 
> 如果你想用别的方案（比如"我就想纯扩展，被动也行"或"我要 GUI"），告诉我。

---

*写于 2026-07-14，由 Mavis 整理*
