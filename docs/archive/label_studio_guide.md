# Label Studio 使用指南

## 启动

双击运行：`启动LabelStudio.bat`

启动后会自动打开浏览器访问 http://localhost:8080

## 首次使用

1. **注册账号**
   - 首次打开需要注册
   - 可以使用任意邮箱和密码
   - 这只是本地账号，不需要真实邮箱验证

2. **创建项目**
   - 点击 "Create Project"
   - 项目名称：`breast_detection`
   - 点击 "Data Import"
   - 上传图片：选择 `data/annotation_images` 文件夹中的图片

3. **设置标注模板**
   - 选择 "Object Detection with Bounding Boxes"
   - 或者选择 "Custom Template"
   - 在 Labeling Setup 中添加标签：
     ```
     <View>
       <Image name="image" value="$image"/>
       <RectangleLabels name="label" toName="image">
         <Label value="breast" background="green"/>
       </RectangleLabels>
     </View>
     ```

4. **开始标注**
   - 点击 "Label All Tasks"
   - 使用鼠标画框标注胸部区域
   - 选择标签 "breast"
   - 点击 "Submit" 提交
   - 点击右下角箭头进入下一张

## 快捷键

- `Ctrl + Enter` = 提交标注
- `Ctrl + →` = 下一张
- `Ctrl + ←` = 上一张
- `Ctrl + Z` = 撤销
- `Delete` = 删除选中的框

## 导出标注

1. 点击项目页面的 "Export" 按钮
2. 选择格式：**YOLO**
3. 点击 "Export" 下载
4. 解压后将所有 `.txt` 文件放到 `data/annotated/` 目录

## 注意事项

1. **分批导入**：如果528张图片太多，可以分批导入标注
2. **自动保存**：Label Studio会自动保存，不用担心丢失
3. **随时退出**：标注过程中可以随时关闭，下次打开继续

## 推荐流程

1. 先导入50张测试熟悉操作
2. 熟练后导入全部528张
3. 标注完成500张后导出
4. 导出YOLO格式后告诉我

---

**有问题随时问我！**
