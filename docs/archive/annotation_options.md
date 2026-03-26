# 标注方案选择

## 方案1：在线标注工具（推荐）

### make-sense.ai（免费，简单易用）

**网址**：https://www.makesense.ai

**优点**：
- ✅ 无需安装，浏览器直接打开
- ✅ 支持YOLO格式导出
- ✅ 操作简单，不会闪退
- ✅ 随时随地可用

**使用步骤**：

1. 打开 https://www.makesense.ai
2. 点击 "Get Started"
3. 拖入图片（从 `data/annotation_images` 选500张）
4. 点击 "Object Detection"
5. 添加标签：输入 `breast`，点击 +
6. 开始标注：
   - 鼠标画框
   - 选择标签 "breast"
   - 下一张
7. 完成后点击 "Actions" → "Export Annotations"
8. 选择格式：**YOLO**
9. 下载zip文件
10. 解压到 `data/annotated/`

---

## 方案2：Label Studio（功能更强）

**网址**：https://labelstud.io/

**或使用本地版**：
```bash
pip install label-studio
label-studio start
```

---

## 方案3：我帮你标注（示例）

你可以先发给我**10张图片**，我：
1. 标注这10张做示例
2. 确认流程正确
3. 告诉你具体怎么标
4. 你再继续标剩下的490张

---

## 建议

**强烈推荐方案1（make-sense.ai）**：
- 最简单，不会出错
- 10分钟就能上手
- 标完直接导出YOLO格式

**需要我详细教你怎么用 make-sense.ai 吗？**
