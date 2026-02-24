@echo off
setlocal

echo [BigO] Stopping local API service on 127.0.0.1:17860 ...
powershell -Command "try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17860/shutdown | Out-Null; 'shutdown requested' } catch { 'service not reachable' }"

echo [BigO] Done.
endlocal
