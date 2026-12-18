<#
.SYNOPSIS
  Updates an installed Claude usage widget to the latest version on main.

.DESCRIPTION
  Pulls the latest changes into this folder (the clone you installed from), then re-runs
  install.ps1 so the new scripts are copied in and the card restarts. Your status line,
  login shortcut, card position and colors are kept as they are.

  The only extra network call is the git pull to GitHub, and it only happens when you run this.

.PARAMETER InstallDir   Where the widget is installed, if you used a custom one. Default: <claude config dir>\usage-widget
.PARAMETER Reinstall    Copy the scripts and restart the card even if there was nothing new to pull.
#>
param(
    [string]$InstallDir,
    [switch]$Reinstall
)
$ErrorActionPreference = 'Stop'

$claudeDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }
if (-not $InstallDir) { $InstallDir = Join-Path $claudeDir 'usage-widget' }

if (-not (Test-Path (Join-Path $InstallDir 'claude_overlay.pyw'))) {
    throw "The widget is not installed in $InstallDir. Run install.ps1 first, or pass -InstallDir if you installed it somewhere else."
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'git was not found, so this folder cannot be updated. Download the latest ZIP from GitHub, unzip it, and run install.ps1 from there.'
}

# Run git inside this folder. Check exit codes instead of stderr, since git prints progress there.
function Invoke-Git {
    $out = & git -C $PSScriptRoot @args
    if ($LASTEXITCODE -ne 0) { throw "git $($args -join ' ') failed (exit code $LASTEXITCODE)." }
    return $out
}

# Windows PowerShell 5.1 turns redirected git errors into exceptions, hence the try.
$inside = try { & git -C $PSScriptRoot rev-parse --is-inside-work-tree 2>$null } catch { $null }
if ($inside -ne 'true') {
    throw 'This folder is not a git clone (it was probably downloaded as a ZIP). Download the latest ZIP from GitHub, unzip it, and run install.ps1 from there.'
}

$branch = Invoke-Git rev-parse --abbrev-ref HEAD
if ($branch -ne 'main') {
    throw "This folder is on the branch '$branch', not main. Switch back with 'git switch main' and run this again."
}
if (Invoke-Git status --porcelain --untracked-files=no) {
    throw 'This folder has local changes to the widget files, so I did not touch it. Undo or commit them first.'
}

$before = Invoke-Git rev-parse HEAD
Write-Host 'Getting the latest version from GitHub...'
& git -C $PSScriptRoot pull --ff-only --quiet
if ($LASTEXITCODE -ne 0) {
    throw 'Could not get the latest version. Check that you are online and signed in to GitHub, then try again.'
}
$after = Invoke-Git rev-parse HEAD

if ($before -eq $after) {
    Write-Host 'You already have the latest version.'
    if (-not $Reinstall) { return }
} else {
    Write-Host 'New changes:'
    Invoke-Git log --oneline --no-decorate "$before..$after" | ForEach-Object { Write-Host "  $_" }
}

# Settings and the login shortcut already point at $InstallDir, so leave them alone.
& (Join-Path $PSScriptRoot 'install.ps1') -InstallDir $InstallDir -SkipSettings -SkipStartup
