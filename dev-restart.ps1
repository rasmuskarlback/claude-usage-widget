<#
.SYNOPSIS
  Development helper: restarts the card from this repo folder so code changes show up.
.DESCRIPTION
  Stops any card started from this folder's src\claude_overlay.pyw and starts it again.
  An installed copy (or one from another folder) is left alone. If one is running,
  the script stops and says so, because only one card can run at a time.
#>
$ErrorActionPreference = 'Stop'

$overlay = Join-Path $PSScriptRoot 'src\claude_overlay.pyw'
$pythonw = Get-Command pythonw -ErrorAction SilentlyContinue
if (-not $pythonw) { throw 'pythonw.exe was not found on PATH.' }

function Get-Cards {
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains('claude_overlay.pyw') }
}

# A card counts as ours if it was started with this folder's full path, or with the
# relative path src\claude_overlay.pyw (how the docs say to start it by hand).
$mine = @(Get-Cards | Where-Object {
    $_.CommandLine.Contains($overlay) -or $_.CommandLine -match '(^|[\s"])src[\\/]claude_overlay\.pyw'
})
foreach ($p in $mine) { Stop-Process -Id $p.ProcessId -ErrorAction SilentlyContinue }
foreach ($p in $mine) { Wait-Process -Id $p.ProcessId -Timeout 5 -ErrorAction SilentlyContinue }

$others = @(Get-Cards)
if ($others.Count) {
    Write-Host 'Another copy of the card is running (probably the installed one). Close it with a right-click, then run this again.'
    exit 1
}

Start-Process $pythonw.Source -ArgumentList "`"$overlay`"" -WorkingDirectory $PSScriptRoot
Write-Host ($(if ($mine.Count) { 'Restarted' } else { 'Started' }) + " the card from $overlay")
