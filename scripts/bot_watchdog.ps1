# Bot Watchdog: supervisa main.py y lo reinicia automaticamente si se detiene, enviando alerta por Telegram.
param(
    [int]$CheckIntervalSeconds = 30
)

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$MainPy = Join-Path $RepoRoot "main.py"
$EnvFile = Join-Path $RepoRoot ".env"
$LogFile = Join-Path $RepoRoot "logs\watchdog.log"

function Write-WatchdogLog {
    param([string]$Message)
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "$ts | WATCHDOG | $Message"
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
    Write-Host $line
}

function Send-TelegramAlert {
    param([string]$Text)
    if (-not (Test-Path $EnvFile)) { return }
    $token = ""
    $chatId = ""
    foreach ($line in Get-Content $EnvFile) {
        if ($line -match "^TELEGRAM_TOKEN=(.+)$") { $token = $Matches[1].Trim().Trim('"') }
        if ($line -match "^CHAT_ID=(.+)$") { $chatId = $Matches[1].Trim().Trim('"') }
    }
    if (-not $token -or -not $chatId) { return }
    try {
        $uri = "https://api.telegram.org/bot$token/sendMessage"
        Invoke-RestMethod -Uri $uri -Method Post -Body @{ chat_id = $chatId; text = $Text } -TimeoutSec 10 | Out-Null
    } catch {
        Write-WatchdogLog "No se pudo enviar alerta Telegram: $_"
    }
}

Write-WatchdogLog "Watchdog iniciado (intervalo ${CheckIntervalSeconds}s, repo: $RepoRoot)"

while ($true) {
    $running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*main.py*" }

    if (-not $running) {
        Write-WatchdogLog "main.py no detectado. Reiniciando bot..."
        Send-TelegramAlert "⚠️ Watchdog: el bot se detuvo. Reiniciando automáticamente..."
        Start-Process -FilePath $PythonExe -ArgumentList $MainPy -WorkingDirectory $RepoRoot -WindowStyle Hidden
        Start-Sleep -Seconds 10
        $verify = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -like "*main.py*" }
        if ($verify) {
            Write-WatchdogLog "Bot reiniciado con exito (PID: $($verify.ProcessId -join ', '))."
            Send-TelegramAlert "✅ Watchdog: bot reiniciado y corriendo normalmente."
        } else {
            Write-WatchdogLog "ERROR: el bot no logro mantenerse activo tras el reinicio."
            Send-TelegramAlert "❌ Watchdog: error al reiniciar el bot. Revisar logs/bot.log."
        }
    }
    Start-Sleep -Seconds $CheckIntervalSeconds
}
