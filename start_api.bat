@echo off
setlocal
cd /d "%~dp0" || goto fail
set "PYTHONUTF8=1"
set "PY=.bigo-env\Scripts\python.exe"
if not exist "data\models\breast_detector\weights\best.pt" goto weights
if not exist "yolov8n-pose.pt" goto weights
if not exist "%PY%" (
  echo [BigO] Preparing a Python 3.12 environment...
  py -3.12 -m venv .bigo-env || python -m venv .bigo-env || goto fail
)
if not exist ".bigo-env\ready-040" (
  echo [BigO] First run downloads the CPU runtime. Please wait...
  "%PY%" -m pip install --upgrade pip || goto fail
  "%PY%" -m pip install torch==2.10.0 torchvision==0.25.0 --index-url https://download.pytorch.org/whl/cpu || goto fail
  "%PY%" -m pip install -r requirements-local.txt || goto fail
  echo ok>".bigo-env\ready-040"
)
"%PY%" setup_aux.py
if errorlevel 1 (
  set "BIGO_AUX=0"
  echo [BigO] Optional model unavailable. Continuing with basic scoring.
)
echo [BigO] Keep this window open. Press Ctrl+C to stop.
set "BIGO_IDLE_SECONDS=86400"
"%PY%" -m src.local_api.server
if errorlevel 1 goto fail
exit /b 0
:weights
echo [BigO] Missing weights. Extract the complete ZIP before starting.
pause
exit /b 1
:fail
echo [BigO] Startup failed. Check Python 3.12 x64, internet access, and port 17860.
pause
exit /b 1
