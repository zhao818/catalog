# 安装：开机/登录后自动跑 Clash 省流量监控（不依赖 Clash 是否已开，脚本会等内核）
# 用法（管理员非必须）:
#   powershell -ExecutionPolicy Bypass -File install-autostart.ps1
#   powershell -ExecutionPolicy Bypass -File install-autostart.ps1 -Uninstall

param(
  [switch]$Uninstall,
  [switch]$AutoFix
)

$ErrorActionPreference = "Stop"
$TaskName = "ClashSaveTrafficMonitor"
$Py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $Py) { $Py = (Get-Command py -ErrorAction SilentlyContinue).Source }
if (-not $Py) { throw "python not found in PATH" }

$Script = Join-Path $PSScriptRoot "monitor.py"
if (-not (Test-Path $Script)) { throw "monitor.py missing: $Script" }

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "removed task $TaskName"
  exit 0
}

$argList = "`"$Script`""
if ($AutoFix) { $argList += " --auto-fix" }

$action = New-ScheduledTaskAction -Execute $Py -Argument $argList -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Write-Host "OK: scheduled task '$TaskName' at logon"
Write-Host "  python: $Py"
Write-Host "  script: $Script"
Write-Host "  auto-fix: $AutoFix"
Write-Host "Start now? running once..."
Start-Process -FilePath $Py -ArgumentList $argList -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
Write-Host "monitor started in background. Log: $env:LOCALAPPDATA\clash-save-traffic\monitor.log"
