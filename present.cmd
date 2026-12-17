@echo off
setlocal
cd /d "%~dp0pact-compute"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\present.ps1 %*
if errorlevel 1 pause
