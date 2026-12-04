# pidgin-llm-tools stopper — PowerShell (Windows).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (Test-Path ".pid") {
    $pidValue = Get-Content ".pid" -ErrorAction SilentlyContinue
    if ($pidValue) {
        $proc = Get-Process -Id $pidValue -ErrorAction SilentlyContinue
        if ($proc) {
            Stop-Process -Id $pidValue -Force
            Write-Host "Stopped pidgin-llm-tools (PID $pidValue)."
        } else {
            Write-Host "No running server found for the recorded PID."
        }
    }
    Remove-Item ".pid" -Force
} else {
    Write-Host "No .pid file - nothing to stop."
}
