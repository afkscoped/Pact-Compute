@echo off
cd /d "%~dp0"
echo 1. demo-producer
echo 2. demo-consumer
echo 3. admin
echo 4. demo-consumer-2
echo 5. demo-reviewer
echo 6. demo-reviewer-2
choice /c 123456 /m "Copy password for account"
set "PACT_CHOICE=%errorlevel%"
pwsh.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $name=@('demo-producer','demo-consumer','admin','demo-consumer-2','demo-reviewer','demo-reviewer-2')[[int]$env:PACT_CHOICE-1]; $dir='pact-compute/.local/faculty-demo'; $pw=if($name -eq 'admin'){(Get-Content $dir/local-credentials.json -Raw|ConvertFrom-Json).admin_password}else{(Get-Content $dir/market-credentials.json -Raw|ConvertFrom-Json).$name}; if(!$pw){throw 'Start the local demo first.'}; Set-Clipboard -Value $pw; Write-Host Copied password for $name"
pause
