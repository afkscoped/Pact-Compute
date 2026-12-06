@echo off
rem Stops the PACT demo services (API, worker, GPU runner). Accounts, jobs and results are kept.
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0pact-compute\scripts\demo.ps1" -Stop
exit /b %errorlevel%
