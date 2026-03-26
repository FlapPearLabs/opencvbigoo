@echo off
chcp 65001 >nul
echo ========================================
echo   Labelme 图像标注工具
echo ========================================
echo.
echo 待标注图片: 269张 (109张差异帧 + 160张新帧)
echo.
echo 使用说明:
echo   1. 用鼠标框选胸部区域
echo   2. 输入标签名: breast
echo   3. 按 D 键下一张
echo   4. 标注完成后自动保存
echo.
echo ========================================
echo.
cd /d D:\opencvbigoo
labelme data\all_pending --output data\annotated --labels breast
pause
