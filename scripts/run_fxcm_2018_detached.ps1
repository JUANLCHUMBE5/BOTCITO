$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$Log = Join-Path $RepoRoot "logs\fxcm_2018_detached.log"
Set-Location $RepoRoot
"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | START download_2018_intraday_fxcm_period.py" | Out-File -FilePath $Log -Encoding UTF8
& $Py scripts\download_2018_intraday_fxcm_period.py *>> $Log
"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | START fxcm_2018_causal_research.py" | Add-Content -Path $Log -Encoding UTF8
& $Py scripts\fxcm_2018_causal_research.py *>> $Log
"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | DONE" | Add-Content -Path $Log -Encoding UTF8
