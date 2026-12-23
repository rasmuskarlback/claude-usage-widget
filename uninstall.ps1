<#
.SYNOPSIS
  Removes the Claude usage widget: stops it, removes its shortcuts and the status line, deletes its folder.
#>
param([string]$InstallDir)
$ErrorActionPreference = 'Stop'

$claudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }
if (-not $InstallDir) { $InstallDir = Join-Path $claudeDir 'usage-widget' }

Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*$InstallDir*claude_overlay.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }

$shortcuts = @(
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'Claude usage overlay.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Claude usage widget.lnk')
)
foreach ($lnk in $shortcuts) {
    if (Test-Path $lnk) {
        $args0 = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk).Arguments
        if ($args0 -like "*$InstallDir*") { Remove-Item $lnk; Write-Host "Removed shortcut $lnk" }
    }
}

$settingsPath = Join-Path $claudeDir 'settings.json'
if (Test-Path $settingsPath) {
    $settings = Get-Content $settingsPath -Raw | ConvertFrom-Json
    $sl = $settings.PSObject.Properties['statusLine']
    if ($sl -and "$($sl.Value.command)" -like '*claude_statusline.py*') {
        Copy-Item $settingsPath "$settingsPath.bak-$(Get-Date -Format yyyyMMddHHmmss)"
        $settings.PSObject.Properties.Remove('statusLine')
        [System.IO.File]::WriteAllText($settingsPath, ($settings | ConvertTo-Json -Depth 20), (New-Object System.Text.UTF8Encoding($false)))
        Write-Host 'Removed the status line from settings.json.'
    }
}

if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force; Write-Host "Deleted $InstallDir" }
