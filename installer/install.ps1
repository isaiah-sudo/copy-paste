<#
.SYNOPSIS
    Zero-dependency Windows installer for Clipboard Manager + Image Saver.
#>
[CmdletBinding()]
param(
    [string]$SourceExe = "",
    [string]$InstallDir = "$env:LOCALAPPDATA\Programs\ClipboardManager",
    [switch]$NoDesktopShortcut,
    [switch]$StartWithWindows,
    [switch]$Silent,
    [switch]$LaunchAfter,
    [string]$StartMenuDir = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
    [string]$DesktopDir = [Environment]::GetFolderPath('Desktop'),
    [switch]$SkipRegistry
)

$ErrorActionPreference = "Stop"

if (-not $SourceExe) {
    $candidate1 = Join-Path $PSScriptRoot "..\dist\ClipboardManager.exe"
    $candidate2 = Join-Path $PSScriptRoot "ClipboardManager.exe"
    if (Test-Path $candidate1) {
        $SourceExe = (Resolve-Path $candidate1).Path
    } elseif (Test-Path $candidate2) {
        $SourceExe = (Resolve-Path $candidate2).Path
    } else {
        throw "ClipboardManager.exe not found. Run 'python build.py' first or pass -SourceExe."
    }
}

if (-not (Test-Path $SourceExe)) {
    throw "Source executable not found at: $SourceExe"
}

# Stop running instance if installed in target directory
Get-Process -Name "ClipboardManager" -ErrorAction SilentlyContinue | ForEach-Object {
    try {
        if ($_.Path -and $_.Path.StartsWith($InstallDir, [System.StringComparison]::OrdinalIgnoreCase)) {
            $_.Kill()
            $_.WaitForExit(3000) | Out-Null
        }
    } catch { }
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
$TargetExe = Join-Path $InstallDir "ClipboardManager.exe"
Copy-Item -Path $SourceExe -Destination $TargetExe -Force

$UninstallScript = Join-Path $PSScriptRoot "uninstall.ps1"
if (Test-Path $UninstallScript) {
    Copy-Item -Path $UninstallScript -Destination (Join-Path $InstallDir "uninstall.ps1") -Force
}

$WshShell = New-Object -ComObject WScript.Shell

# Start Menu shortcut
New-Item -ItemType Directory -Path $StartMenuDir -Force | Out-Null
$StartShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "Clipboard Manager.lnk"))
$StartShortcut.TargetPath = $TargetExe
$StartShortcut.WorkingDirectory = $InstallDir
$StartShortcut.IconLocation = "$TargetExe,0"
$StartShortcut.Description = "Clipboard Manager + Image Saver"
$StartShortcut.Save()

# Desktop shortcut
if (-not $NoDesktopShortcut) {
    New-Item -ItemType Directory -Path $DesktopDir -Force | Out-Null
    $DeskShortcut = $WshShell.CreateShortcut((Join-Path $DesktopDir "Clipboard Manager.lnk"))
    $DeskShortcut.TargetPath = $TargetExe
    $DeskShortcut.WorkingDirectory = $InstallDir
    $DeskShortcut.IconLocation = "$TargetExe,0"
    $DeskShortcut.Description = "Clipboard Manager + Image Saver"
    $DeskShortcut.Save()
}

if (-not $SkipRegistry) {
    $RegUninstall = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipboardManager"
    New-Item -Path $RegUninstall -Force | Out-Null
    Set-ItemProperty -Path $RegUninstall -Name "DisplayName" -Value "Clipboard Manager"
    Set-ItemProperty -Path $RegUninstall -Name "DisplayVersion" -Value "1.0.0"
    Set-ItemProperty -Path $RegUninstall -Name "Publisher" -Value "isaiah-sudo"
    Set-ItemProperty -Path $RegUninstall -Name "InstallLocation" -Value $InstallDir
    Set-ItemProperty -Path $RegUninstall -Name "DisplayIcon" -Value "$TargetExe,0"
    Set-ItemProperty -Path $RegUninstall -Name "UninstallString" -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$InstallDir\uninstall.ps1`""
    Set-ItemProperty -Path $RegUninstall -Name "NoModify" -Value 1 -Type DWord
    Set-ItemProperty -Path $RegUninstall -Name "NoRepair" -Value 1 -Type DWord

    $enableStartup = $StartWithWindows.IsPresent
    if (-not $enableStartup -and -not $Silent) {
        $ans = Read-Host "Launch Clipboard Manager automatically when Windows starts? (y/N)"
        if ($ans -match '^[Yy]') { $enableStartup = $true }
    }
    if ($enableStartup) {
        $RegRun = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
        New-Item -Path $RegRun -Force | Out-Null
        Set-ItemProperty -Path $RegRun -Name "ClipboardManager" -Value "`"$TargetExe`" --minimized"
    }
}

if (-not $Silent) {
    Write-Host "Clipboard Manager installed to: $InstallDir" -ForegroundColor Green
}

if ($LaunchAfter) {
    Start-Process -FilePath $TargetExe
}
