@echo off
cd /d "%~dp0pact-compute"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\launch-demo.ps1 %*
if errorlevel 1 pause
exit /b %errorlevel%
