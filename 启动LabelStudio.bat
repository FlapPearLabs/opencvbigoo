@echo off
echo ========================================
echo BigO - Label Studio 标注工具
echo ========================================
echo.

cd /d D:\opencvbigoo

echo 启动 Label Studio...
echo.
echo 启动后会自动打开浏览器访问 http://localhost:8080
echo.
echo 首次使用需要注册账号（任意邮箱密码即可）
echo.

D:\opencvbigoo\venv\Scripts\label-studio.exe start

echo.
pause
