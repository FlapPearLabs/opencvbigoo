@echo off
setlocal
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $api='http://127.0.0.1:17860'; try { $state=Invoke-RestMethod -Uri ($api+'/health') -TimeoutSec 4; if (-not $state.control_token) { throw 'Not a BigO server' }; Invoke-RestMethod -Method Post -Uri ($api+'/shutdown') -Headers @{'x-bigo-token'=$state.control_token} -TimeoutSec 4 | Out-Null; 'BigO shutdown requested' } catch { Write-Host 'BigO shutdown failed. Close the server using Ctrl+C.'; exit 1 }"
exit /b %errorlevel%
