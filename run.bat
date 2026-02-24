@echo off
chcp 65001 >nul
echo ========================================
echo   BigO - 大胸内容自动识别系统
echo ========================================
echo.
echo 使用说明:
echo   1. 系统会自动打开浏览器
echo   2. 请手动登录抖音账号
echo   3. 登录后按回车开始
echo   4. 按 Ctrl+C 或 Q 退出
echo.
echo ========================================
echo.
cd /d D:\opencvbigoo
python src\main.py --mode auto --platform douyin --max 50 --window-seconds 8 --capture-interval 1.0
pause
