#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Launches nvidia_proxy.py as a background process (hidden window).
.DESCRIPTION
    Starts the proxy, saves its PID to nvidia_proxy.pid, and logs
    stdout/stderr to nvidia_proxy.log  (both in the script directory).
#>

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonScript = Join-Path $ScriptDir "nvidia_proxy.py"
$LogFile      = Join-Path $ScriptDir "nvidia_proxy.log"
$PidFile      = Join-Path $ScriptDir "nvidia_proxy.pid"

# ---- pre-flight checks -------------------------------------------------------
if (-not (Test-Path $PythonScript)) {
    Write-Error "Missing: $PythonScript"
    exit 1
}

$python = Get-Command python, python3 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source
if (-not $python) {
    Write-Error "Python 3 not found.  Install it and make sure it's on PATH."
    exit 1
}

# ---- kill existing instance --------------------------------------------------
if (Test-Path $PidFile) {
    try {
        $oldPid = [int](Get-Content $PidFile -Raw)
        $proc = Get-Process -Id $oldPid -ErrorAction Stop
        Write-Warning "Stopping existing proxy (PID $oldPid)..."
        Stop-Process -Id $oldPid -Force
        Start-Sleep -Seconds 1
    } catch {
        # stale PID file, ignore
    }
}

# ---- launch ------------------------------------------------------------------
$process = Start-Process `
    -WindowStyle Hidden `
    -FilePath $python `
    -ArgumentList "`"$PythonScript`"" `
    -PassThru `
    -RedirectStandardOutput $LogFile `
    -RedirectStandardError $LogFile

$process.Id | Out-File -NoNewline -FilePath $PidFile

Write-Host "✓ NVIDIA Proxy started (PID: $($process.Id))"
Write-Host "  Endpoint    http://127.0.0.1:18000/v1/chat/completions"
Write-Host "  Log file    $LogFile"
Write-Host "  PID file    $PidFile"
