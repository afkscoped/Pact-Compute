@echo off
rem Prints the local demo sign-ins (usernames, workspaces, passwords). Never share this window on screen.
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = 'pact-compute\.local\faculty-demo';" ^
  "if (-not (Test-Path \"$s\market-credentials.json\")) { Write-Host 'Start the demo once with run-demo.cmd first.'; exit 1 };" ^
  "$admin = (Get-Content \"$s\local-credentials.json\" -Raw | ConvertFrom-Json).admin_password;" ^
  "$m = Get-Content \"$s\market-credentials.json\" -Raw | ConvertFrom-Json;" ^
  "$rows = @([pscustomobject]@{Username='admin'; Workspace='Operations and research'; Password=$admin});" ^
  "foreach ($p in $m.PSObject.Properties) { $w = if ($p.Name -like '*producer*') {'Producer (GPU owner)'} elseif ($p.Name -like '*consumer*') {'Consumer (student)'} else {'Operations and research'}; $rows += [pscustomobject]@{Username=$p.Name; Workspace=$w; Password=$p.Value} };" ^
  "$g = \"$s\platform-credentials.json\"; if (Test-Path $g) { foreach ($p in (Get-Content $g -Raw | ConvertFrom-Json).PSObject.Properties) { $rows += [pscustomobject]@{Username=$p.Name; Workspace=$(if ($p.Name -eq 'priya') { 'Consumer (student) on the GPU platform' } else { 'Operations and research (GPU platform researcher)' }); Password=$p.Value} } };" ^
  "$t = \"$s\team-credentials.json\"; if (Test-Path $t) { foreach ($p in (Get-Content $t -Raw | ConvertFrom-Json).PSObject.Properties) { $rows += [pscustomobject]@{Username=$p.Name; Workspace='Operations and research (team researcher, temporary password)'; Password=$p.Value} } };" ^
  "$rows | Format-Table -AutoSize | Out-String -Width 200 | Write-Host;" ^
  "Write-Host 'Open http://127.0.0.1:8767 and pick the Workspace shown for each account.'"
pause
