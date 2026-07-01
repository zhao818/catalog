#Requires -RunAsAdministrator

$LogFile = "$env:USERPROFILE\windows-optimizer.log"
$Tag = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

function Write-Log { param([string]$Msg)
    $line = "[$Tag] $Msg"
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

function Write-Separator {
    $line = "-- $Tag " + ("-" * 50)
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

# Check if first run today
$LastFullRunLog = "$env:TEMP\_optimizer_last_full.txt"
$IsFirstRunToday = $true
if (Test-Path $LastFullRunLog) {
    $LastDate = Get-Content $LastFullRunLog -Raw | ForEach-Object { $_.Trim() }
    if ($LastDate -eq (Get-Date).Date.ToString("yyyy-MM-dd")) {
        $IsFirstRunToday = $false
    }
}

# ===== Header =====
Write-Separator
Write-Log "==================== Windows Optimization Started ===================="
Write-Log ("Mode: " + $(if ($IsFirstRunToday) { "Daily Full (incl. SFC)" } else { "Periodic" }))
Write-Log ("Computer: " + $env:COMPUTERNAME)
Write-Log ("System: " + (Get-CimInstance Win32_OperatingSystem | Select-Object -ExpandProperty Caption))
$LastBoot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
Write-Log ("Last boot: " + $LastBoot.ToString("yyyy-MM-dd HH:mm"))

# ===== 1. DISM =====
Write-Log ""
Write-Log "<< Step 1/4: DISM Image Repair >>"
$DismStart = Get-Date
try {
    Write-Log "  Running: DISM.exe /Online /Cleanup-image /Restorehealth (may take 5-15 min)..."
    $DismResult = & DISM.exe /Online /Cleanup-image /Restorehealth /LimitAccess 2>&1
    $DismEnd = Get-Date
    $DismDuration = ($DismEnd - $DismStart).TotalSeconds
    $DismOutput = $DismResult -join "`n"
    Write-Log ("  DISM completed, took " + [math]::Round($DismDuration, 0) + " sec")
    $SummaryLine = $DismOutput -split "`n" | Select-String -Pattern "success|completed successfully|error|corrupt|repair|component store" | Select-Object -First 2
    if ($SummaryLine) {
        Write-Log ("  Result: " + ($SummaryLine -join " | "))
    }
    $DismResult | Out-File -FilePath "$env:USERPROFILE\.dism_last_output.txt" -Encoding UTF8
} catch {
    Write-Log ("  DISM error: " + $_)
}

# Daily SFC
if ($IsFirstRunToday) {
    Write-Log "  Daily: SFC /scannow..."
    try {
        $SfcResult = & SFC /SCANNOW 2>&1
        $SfcOutput = $SfcResult -join "`n"
        Write-Log "  SFC completed"
        $SfcSummary = $SfcOutput -split "`n" | Select-String -Pattern "Windows Resource Protection|integrity|corrupt|repair" | Select-Object -First 2
        if ($SfcSummary) {
            Write-Log ("  Result: " + ($SfcSummary -join " | "))
        }
    } catch {
        Write-Log ("  SFC error: " + $_)
    }
    (Get-Date).Date.ToString("yyyy-MM-dd") | Out-File -FilePath $LastFullRunLog -Encoding UTF8
} else {
    Write-Log "  SFC skipped (already ran today)"
}

# ===== 2. Memory Optimization =====
Write-Log ""
Write-Log "<< Step 2/4: Memory Optimization >>"
$MemStart = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
Write-Log ("  Free memory before: " + [math]::Round($MemStart / 1MB, 1) + " GB")

# Empty working sets
try {
    $Kernel32 = Add-Type -MemberDefinition @'
        [DllImport("kernel32.dll")]
        public static extern bool SetProcessWorkingSetSize(IntPtr hProcess, int dwMin, int dwMax);
'@ -Name "Kernel32" -Namespace "Win32" -PassThru
    $Freed = 0
    Get-Process | Where-Object { $_.Id -gt 4 } | ForEach-Object {
        try {
            $null = $Kernel32::SetProcessWorkingSetSize($_.Handle, -1, -1)
            $Freed++
        } catch { }
    }
    Write-Log ("  Emptied working set for " + $Freed + " processes")
} catch {
    Write-Log ("  Memory optimization: " + $_)
}

# .NET GC
try {
    [System.GC]::Collect(2, [System.GCCollectionMode]::Optimized)
    [System.GC]::WaitForPendingFinalizers()
    [System.GC]::Collect(2, [System.GCCollectionMode]::Optimized)
    Write-Log "  .NET GC compacted"
} catch { }

Start-Sleep -Seconds 2
$MemEnd = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
Write-Log ("  Free memory after: " + [math]::Round($MemEnd / 1MB, 1) + " GB")
$MemFreed = ($MemEnd - $MemStart) / 1MB
if ($MemFreed -gt 0) {
    Write-Log ("  Memory freed: " + [math]::Round($MemFreed, 1) + " GB")
} else {
    Write-Log "  Memory pressure low, no additional release needed"
}

# ===== 3. Disk Cleanup =====
Write-Log ""
Write-Log "<< Step 3/4: Disk Cleanup >>"

# Temp files (older than 3 days)
$TempPaths = @("$env:WINDIR\Temp", "$env:TEMP", "$env:TMP", "$env:USERPROFILE\AppData\Local\Temp")
foreach ($Path in $TempPaths) {
    if (Test-Path $Path) {
        try {
            $BeforeSize = (Get-ChildItem $Path -Recurse -Force -ErrorAction SilentlyContinue |
                Where-Object { !$_.PSIsContainer } |
                Measure-Object -Property Length -Sum).Sum
            if (!$BeforeSize) { $BeforeSize = 0 }
            $Cutoff = (Get-Date).AddDays(-3)
            Get-ChildItem $Path -Recurse -Force -ErrorAction SilentlyContinue |
                Where-Object { $_.LastWriteTime -lt $Cutoff } |
                Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
            $AfterSize = (Get-ChildItem $Path -Recurse -Force -ErrorAction SilentlyContinue |
                Where-Object { !$_.PSIsContainer } |
                Measure-Object -Property Length -Sum).Sum
            if (!$AfterSize) { $AfterSize = 0 }
            $Cleaned = [math]::Round(($BeforeSize - $AfterSize) / 1MB, 1)
            if ($Cleaned -gt 1) {
                Write-Log ("  Temp [" + [System.IO.Path]::GetFileName($Path) + "]: cleaned " + $Cleaned + " MB")
            }
        } catch { }
    }
}

# Recycle bin check
try {
    $Shell = New-Object -ComObject Shell.Application
    $RecBin = $Shell.NameSpace(0x0a)
    Write-Log ("  Recycle bin: " + $RecBin.Items().Count + " items")
} catch { }

# Windows Update cache check
try {
    $WUPath = "C:\Windows\SoftwareDistribution\Download"
    if (Test-Path $WUPath) {
        $WUSize = (Get-ChildItem $WUPath -Recurse -Force -ErrorAction SilentlyContinue |
            Where-Object { !$_.PSIsContainer } |
            Measure-Object -Property Length -Sum).Sum
        $WUSizeGB = [math]::Round(($WUSize / 1GB), 2)
        Write-Log ("  Windows Update cache: " + $WUSizeGB + " GB")
        if ($WUSizeGB -gt 1) {
            Write-Log "  >1GB, consider manual cleanup"
        }
    }
} catch { }

# Daily: cleanmgr
if ($IsFirstRunToday) {
    Write-Log "  Running Windows Disk Cleanup..."
    try {
        & cleanmgr /d C: /verylowdisk 2>&1 | Out-Null
        Write-Log "  Disk cleanup triggered"
    } catch { }
}

# ===== 4. Status Report =====
Write-Log ""
Write-Log "<< Step 4/4: System Status >>"

# Disks
try {
    Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
        $F = [math]::Round($_.FreeSpace / 1GB, 1)
        $T = [math]::Round($_.Size / 1GB, 1)
        $P = [math]::Round(($_.FreeSpace / $_.Size) * 100, 1)
        Write-Log ("  Disk " + $_.DeviceID + ": " + $F + "GB / " + $T + "GB free (" + $P + "%)")
        if ($P -lt 10) {
            Write-Log ("  WARNING: " + $_.DeviceID + " below 10% free space")
        }
    }
} catch { }

# Uptime
try {
    $OS = Get-CimInstance Win32_OperatingSystem
    $Uptime = (Get-Date) - $OS.LastBootUpTime
    Write-Log ("  Uptime: " + $Uptime.Days + "d " + $Uptime.Hours + "h " + $Uptime.Minutes + "m")
} catch { }

# Memory
try {
    $OS = Get-CimInstance Win32_OperatingSystem
    $TotalMem = [math]::Round($OS.TotalVisibleMemorySize / 1MB, 1)
    $FreeMem = [math]::Round($OS.FreePhysicalMemory / 1MB, 1)
    $UsedMem = $TotalMem - $FreeMem
    Write-Log ("  Memory: " + $FreeMem + "GB / " + $TotalMem + "GB free (" + $UsedMem + "GB used)")
} catch { }

# ===== Footer =====
Write-Log ""
Write-Log "==================== Optimization Complete ===================="
Write-Separator