# Creates deploy/compose.env from deploy/compose.env.example with a new random value for every <placeholder>.
# The same placeholder name gets the same value. Never overwrites an existing file and never prints a value.
#   powershell -ExecutionPolicy Bypass -File deploy\new-compose-env.ps1
param([string]$Output = (Join-Path $PSScriptRoot 'compose.env'))
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Output) {
    Write-Host "$Output already exists; nothing changed. Its secrets belong to the existing volumes, so do not replace it."
    exit 1
}
$random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$values = @{}
$lines = foreach ($line in [IO.File]::ReadAllLines((Join-Path $PSScriptRoot 'compose.env.example'))) {
    if ($line -notmatch '^\s*#') {
        foreach ($match in [regex]::Matches($line, '<[a-z0-9-]+>')) {
            if (-not $values.ContainsKey($match.Value)) {
                $bytes = New-Object byte[] 32
                $random.GetBytes($bytes)
                $values[$match.Value] = [BitConverter]::ToString($bytes).Replace('-', '').ToLower()
            }
            $line = $line.Replace($match.Value, $values[$match.Value])
        }
    }
    $line
}
[IO.File]::WriteAllText($Output, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))
Write-Host "Created $Output with $($values.Count) generated secrets. It is gitignored; keep a copy in your password manager."
