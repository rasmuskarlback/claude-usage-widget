<#
.SYNOPSIS
  Installs the Claude usage widget: an always-on-top overlay plus a Claude Code status line.

.PARAMETER InstallDir     Where the scripts and cache files go. Default: <claude config dir>\usage-widget
.PARAMETER SkipSettings   Do not touch Claude Code's settings.json (no status line).
.PARAMETER SkipStartup    Do not create the "start at login" shortcut.
.PARAMETER NoLaunch       Do not start the overlay now.
.PARAMETER Force          Replace an existing statusLine setting.
#>
param(
    [string]$InstallDir,
    [switch]$SkipSettings,
    [switch]$SkipStartup,
    [switch]$NoLaunch,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'

$claudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }
if (-not $InstallDir) { $InstallDir = Join-Path $claudeDir 'usage-widget' }
$src = Join-Path $PSScriptRoot 'src'

# 1. Python with tkinter
$python = Get-Command python -ErrorAction SilentlyContinue
$pythonw = Get-Command pythonw -ErrorAction SilentlyContinue
if (-not $python -or -not $pythonw) { throw 'Python 3 (python.exe and pythonw.exe) was not found on PATH. Install it from python.org and tick "Add python.exe to PATH".' }
& python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) { throw 'Python was found but tkinter is missing. Reinstall Python and keep "tcl/tk and IDLE" ticked.' }

# 2. Stop a running copy, then copy files
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*$InstallDir*claude_overlay.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force $InstallDir | Out-Null
Copy-Item (Join-Path $src '*') $InstallDir -Force
Write-Host "Installed files to $InstallDir"

# 3. Status line in Claude Code settings
if (-not $SkipSettings) {
    $settingsPath = Join-Path $claudeDir 'settings.json'
    $settings = if (Test-Path $settingsPath) { Get-Content $settingsPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
    $existing = $settings.PSObject.Properties['statusLine']
    if ($existing -and -not $Force) {
        Write-Warning "settings.json already has a statusLine, so I left it alone. Re-run with -Force to replace it."
    } else {
        if (Test-Path $settingsPath) { Copy-Item $settingsPath "$settingsPath.bak-$(Get-Date -Format yyyyMMddHHmmss)" }
        $script = (Join-Path $InstallDir 'claude_statusline.py') -replace '\\', '/'
        $status = [pscustomobject]@{ type = 'command'; command = "python `"$script`"" }
        $settings | Add-Member -NotePropertyName statusLine -NotePropertyValue $status -Force
        New-Item -ItemType Directory -Force $claudeDir | Out-Null
        [System.IO.File]::WriteAllText($settingsPath, ($settings | ConvertTo-Json -Depth 20), (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Status line added to $settingsPath (backup saved next to it)."
    }
}

# 4. Start at login
$overlay = Join-Path $InstallDir 'claude_overlay.pyw'
if (-not $SkipStartup) {
    $lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'Claude usage overlay.lnk'
    $sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $sc.TargetPath = $pythonw.Source
    $sc.Arguments = "`"$overlay`""
    $sc.WorkingDirectory = $InstallDir
    $sc.WindowStyle = 7
    $sc.Save()
    Write-Host 'Startup shortcut created.'
}

# 5. Check that the account returns spend data (makes one request to api.anthropic.com)
Write-Host 'Checking that your account returns spend data...'
& python (Join-Path $InstallDir 'claude_spend.py')

# 6. Launch
if (-not $NoLaunch) {
    Start-Process $pythonw.Source -ArgumentList "`"$overlay`""
    Write-Host 'Overlay started. Double-click it to expand, right-click to close, drag to move.'
}
