@echo off
setlocal

echo [BigO] Starting local API service...
start "BigO Local API" cmd /c python -m src.local_api.server

echo [BigO] API launch command sent.
endlocal
