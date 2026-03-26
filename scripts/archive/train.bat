@echo off
chcp 65001 >nul
echo ========================================
echo   BigO - 模型训练脚本
echo ========================================
echo.
echo 训练说明:
echo   1. 确保已完成标注 (至少100张)
echo   2. 训练时间约 2-6 小时
echo   3. 需要NVIDIA显卡 (无显卡会很慢)
echo.
echo ========================================
echo.

cd /d D:\opencvbigoo

echo [步骤1] 转换标注格式...
python src\utils\labelme_to_yolo.py
if errorlevel 1 (
    echo 转换失败，请检查标注文件
    pause
    exit /b 1
)

echo.
echo [步骤2] 开始训练模型...
echo 训练参数: 100轮, 批次16, 图像尺寸640
echo.
python src\detection\train_yolo.py --epochs 100 --batch 16 --model n

if errorlevel 1 (
    echo.
    echo ========================================
    echo 训练失败！
    echo.
    echo 可能的原因:
    echo   1. 网络问题 - 需要手动下载模型
    echo      访问: https://github.com/ultralytics/assets/releases
    echo      下载 yolov8n.pt 放到 D:\opencvbigoo\
    echo   2. 标注数据不足 - 至少需要50张标注
    echo   3. GPU驱动问题 - 检查CUDA安装
    echo ========================================
    pause
    exit /b 1
)

echo.
echo ========================================
echo 训练完成！
echo 模型位置: data\models\breast_detector\weights\best.pt
echo ========================================
pause
