# pidgin-llm-tools installer / starter — PowerShell (Windows).
# Usage:
#   .\install.ps1              install (check python, create .env) and start
#   .\install.ps1 -StartOnly   just start the server
#
# Note: this script was syntax-reviewed but not executed on the build
# machine (no PowerShell there). It needs Python 3 on PATH.

param([switch]$StartOnly)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Find a Python 3 interpreter.
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $py) {
    Write-Error "Python 3 not found. Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
    exit 1
}

if (-not $StartOnly) {
    # Create .env from the example if it does not exist yet. Your key goes
    # in .env only — never commit it, never share it.
    if (-not (Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
        Write-Host "Created .env from .env.example (no key set - offline phrasebook mode)."
        Write-Host "To enable AI translation, edit .env and set OPENAI_API_KEY."
    }
}

# Stop any previous instance started by this script.
if (Test-Path ".pid") {
    $oldPid = Get-Content ".pid" -ErrorAction SilentlyContinue
    if ($oldPid) {
        $proc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
        if ($proc) { Stop-Process -Id $oldPid -Force }
    }
    Remove-Item ".pid" -Force
}

if (-not (Test-Path "logs")) { New-Item -ItemType Directory -Path "logs" | Out-Null }

$proc = Start-Process -FilePath $py.Source -ArgumentList "server.py" `
    -RedirectStandardOutput "logs\server.log" `
    -RedirectStandardError "logs\server.err.log" `
    -WindowStyle Hidden -PassThru
$proc.Id | Out-File -FilePath ".pid" -Encoding ascii

Start-Sleep -Seconds 2
$port = "8000"
if (Test-Path ".env") {
    $line = Get-Content ".env" | Where-Object { $_ -match '^PORT=' } | Select-Object -Last 1
    if ($line) { $port = ($line -split '=', 2)[1].Trim() }
}
if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) {
    Write-Host "pidgin-llm-tools is running."
    Write-Host "Local URL: http://127.0.0.1:$port"
    Write-Host "Stop it with: .\stop.ps1"
} else {
    Write-Error "Server failed to start - see logs\server.err.log"
    exit 1
}
