param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$OutputDir = (Join-Path $ProjectRoot "dist"),
    [string]$BundleName = "",
    [switch]$IncludeState
)

$ErrorActionPreference = "Stop"

if (-not $BundleName) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $BundleName = if ($IncludeState) {
        "xrp-bot-migration-$stamp"
    } else {
        "xrp-bot-release-$stamp"
    }
}

$stagingRoot = Join-Path ([System.IO.Path]::GetTempPath()) $BundleName
$payloadRoot = Join-Path $stagingRoot "payload"
$bundlePath = Join-Path $OutputDir "$BundleName.zip"

if (Test-Path $stagingRoot) {
    Remove-Item -Recurse -Force $stagingRoot
}

New-Item -ItemType Directory -Force -Path $payloadRoot | Out-Null
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$exclusions = @(
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    "dist",
    ".env"
)

Get-ChildItem -Force $ProjectRoot | Where-Object {
    $name = $_.Name
    if ($exclusions -contains $name) { return $false }
    if (-not $IncludeState -and $name -in @("data", "logs")) { return $false }
    return $true
} | ForEach-Object {
    Copy-Item $_.FullName -Destination $payloadRoot -Recurse -Force
}

Get-ChildItem -Path $payloadRoot -Directory -Recurse -Force | Where-Object {
    $_.Name -in @("__pycache__", ".pytest_cache", ".ruff_cache")
} | Remove-Item -Recurse -Force
Get-ChildItem -Path $payloadRoot -File -Recurse -Filter "*.pyc" | Remove-Item -Force

$readme = @"
Bundle: $BundleName
CreatedAt: $(Get-Date -Format s)
ProjectRoot: $ProjectRoot
IncludeState: $IncludeState

Runtime: Windows con MetaTrader 5 Desktop instalado.

Instalación:
  1. Descomprime el bundle.
  2. Copia .env.example a .env y completa los secretos.
  3. Ejecuta: py -m venv .venv
  4. Ejecuta: .venv\Scripts\python.exe -m pip install -r requirements.txt
  5. Mantén trading_mode=paper hasta validar el sistema.

If IncludeState is false:
  El bundle nunca incluye .env ni credenciales.
"@

Set-Content -Path (Join-Path $stagingRoot "BUNDLE_INFO.txt") -Value $readme -Encoding UTF8

if (Test-Path $bundlePath) {
    Remove-Item -Force $bundlePath
}

Compress-Archive -Path (Join-Path $stagingRoot "*") -DestinationPath $bundlePath -CompressionLevel Optimal | Out-Null

Write-Host "Bundle created at: $bundlePath"
