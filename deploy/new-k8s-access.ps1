# Creates deploy/k8s-access/config: the dev cluster's kubeconfig (from pact-compute/deploy/k8s/dev-cluster.ps1) for use
# INSIDE the Compose container (docker-compose.k8s.yml). Same credentials and context name (pact-dev); only the address
# changes from 127.0.0.1:6550 to host.docker.internal:6550, with the certificate checked against "localhost", a name
# k3s always puts in its certificate. Gitignored; never prints the file. Re-run after recreating the dev cluster.
#   powershell -ExecutionPolicy Bypass -File deploy\new-k8s-access.ps1
param([string]$Source = (Join-Path $HOME '.pact\pact-dev.kubeconfig'),
      [string]$Output = (Join-Path $PSScriptRoot 'k8s-access\config'))
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Source)) {
    Write-Host "No dev cluster kubeconfig at $Source. Create the cluster first: pact-compute\deploy\k8s\dev-cluster.ps1"
    exit 1
}
$text = [IO.File]::ReadAllText($Source)
if ($text -notmatch 'server: https://127\.0\.0\.1:6550') {
    Write-Host "$Source does not point at https://127.0.0.1:6550 (the dev cluster); nothing changed."
    exit 1
}
$text = [regex]::Replace($text, '(?m)^(\s*)server: https://127\.0\.0\.1:6550\s*$',
                         '${1}server: https://host.docker.internal:6550' + "`n" + '${1}tls-server-name: localhost')
New-Item -ItemType Directory -Force -Path (Split-Path $Output) | Out-Null
[IO.File]::WriteAllText($Output, $text, (New-Object Text.UTF8Encoding $false))
Write-Host "Created $Output (dev cluster access for the Compose container; gitignored)."
