@echo off
chcp 65001
cls

echo ========================================
echo BigO - B站收藏夹视频批量下载工具
echo ========================================
echo.

REM 设置路径
set "PYTHON=D:\opencvbigoo\venv\Scripts\python.exe"
set "SCRIPT=D:\opencvbigoo\src\utils\bilibili_downloader.py"
set "VIDEO_DIR=D:\素材"
set "FAVLIST_URL=https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create"

echo 收藏夹URL: %FAVLIST_URL%
echo 视频保存: %VIDEO_DIR%
echo.

REM 创建目录
if not exist "%VIDEO_DIR%" mkdir "%VIDEO_DIR%"

echo 开始下载收藏夹视频...
echo 这可能需要一些时间，请耐心等待...
echo.

REM 执行下载
"%PYTHON%" -m you_get -o "%VIDEO_DIR%" --playlist "%FAVLIST_URL%"

echo.
echo ========================================
echo 下载完成！
echo 视频保存在: %VIDEO_DIR%
echo ========================================
echo.

pause
