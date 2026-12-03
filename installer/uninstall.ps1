<#
.SYNOPSIS
    Uninstaller for Clipboard Manager + Image Saver.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = "$env:LOCALAPPDATA\Programs\ClipboardManager",
    [string]$StartMenuDir = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
    [string]$DesktopDir = [Environment]::GetFolderPath('Desktop'),
    [switch]$RemoveData,
    [switch]$SkipRegistry,
    [switch]$Silent
)

$ErrorActionPreference = "Stop"

Get-Process -Name "ClipboardManager" -ErrorAction SilentlyContinue | ForEach-Object {
    try {
        $_.Kill()
        $_.WaitForExit(3000) | Out-Null
    } catch { }
}

foreach ($lnk in @(
    (Join-Path $StartMenuDir "Clipboard Manager.lnk"),
    (Join-Path $DesktopDir "Clipboard Manager.lnk")
)) {
    if (Test-Path $lnk) {
        Remove-Item -Path $lnk -Force -ErrorAction SilentlyContinue
    }
}

if (-not $SkipRegistry) {
    Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipboardManager" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "ClipboardManager" -Force -ErrorAction SilentlyContinue
}

if (Test-Path $InstallDir) {
    Remove-Item -Path $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
}

if ($RemoveData) {
    $DataDir = Join-Path $env:APPDATA "ClipboardManager"
    if (Test-Path $DataDir) {
        Remove-Item -Path $DataDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if (-not $Silent) {
    Write-Host "Clipboard Manager has been uninstalled." -ForegroundColor Green
}
