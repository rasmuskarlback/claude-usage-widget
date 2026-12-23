# Claude usage widget

A small always-on-top card for Windows that shows how much of your monthly Claude spend limit you have used, and whether you are on pace to hit it. It also adds a colored status line to Claude Code.

It was built for Claude Enterprise seats with usage-based billing, where the useful number is "spend this month against my limit", the same figure `/usage` shows inside Claude Code.

## Quick start with Claude

If you use Claude Code, paste this and let it do the work:

> Install the Claude usage widget from https://github.com/rasmuskarlback/claude-usage-widget. Follow the instructions in its CLAUDE.md.

Claude will explain what the tool does, ask for your OK, then install it (and Python, if you do not have it) and check that it works.

## What you get

**Overlay (compact):** spend so far, the limit, a progress bar with a faded extension showing where the month is projected to end, and a one-word verdict (`Under pace`, `On pace`, `Over pace`). Hover the bar for a two-line explanation.

**Overlay (expanded, double-click):** adds this machine's Claude Code context size, tokens today and over 7 days, cache volume, an estimated session cost, and a 7-day activity chart.

**Status line in Claude Code:** `Sonnet 5.5 | ctx 71k (7%) | cache 96% | month $78/$800 (10%) | under pace ~$144 | $0.52`

**Menu:** right-click the card, or click the `⋯` button in its top-right corner, to pick the bar style (plain bar or car), the colors (automatic, plain or Christmas), the size, or to close it.

**Car theme:** pick Car in the menu (or middle-click the card, or Shift+double-click) to swap the progress bar for a road. A little car in your pace color drives towards a finish flag at your limit, and the faded stretch of road shows where it is projected to be at month end. Pick Plain bar to go back.

**Resizing:** drag the grip in the bottom-right corner (or use Size in the menu). The card shows more as it grows: the smallest size is just the amount (for example `$121 / $800`), then the amount with the bar, then the compact card with the pace line, then this machine's stats, then the 7-day chart. Double-click still toggles compact and full.

**Christmas theme:** from December 1 to 26 the card turns pine green with gold accents, a string of twinkling lights along the top and gentle snowfall behind the numbers. The pace colors stay the same. To force it on or off all year, pick Christmas or Plain under Colors in the menu. Automatic is the default. The choice is saved as `"theme"` in `overlay_pos.json` (next to the installed scripts).

**Closing and reopening:** pick Close in the menu to close the card. To open it again, press the Windows key, type `Claude usage widget` and press Enter. This also works if the card did not start at login.

Drag the card to move it. It remembers its position, its size, and which bar style and colors you picked.

## Requirements

- Windows 10 or 11
- Python 3.9 or newer with `python` and `pythonw` on PATH, including tkinter (the default python.org installer has it). If you do not have Python, run the installer with `-InstallPython` and it installs it with winget.
- Claude Code, signed in with your claude.ai account (the widget reads the login Claude Code already stored)
- An account that has a monthly spend limit. Without one the widget shows "no monthly spend limit" and the token stats still work.

## Install

```powershell
git clone https://github.com/rasmuskarlback/claude-usage-widget
cd claude-usage-widget
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer copies the scripts to `~\.claude\usage-widget`, adds a `statusLine` entry to Claude Code's `settings.json` (it backs the file up first and leaves an existing status line alone unless you pass `-Force`), creates a Start menu shortcut and a "start at login" shortcut, makes one test request to check your account returns spend data, and starts the overlay.

Options: `-InstallPython`, `-SkipSettings`, `-SkipStartup`, `-NoLaunch`, `-Force`, `-InstallDir <path>`.

To update to the latest version, run this from the same folder you installed from:

```powershell
powershell -ExecutionPolicy Bypass -File .\update.ps1
```

It runs `git pull` on `main`, shows what changed, copies the new scripts in and restarts the card. Your status line, login shortcut, card position and colors stay as they are. Nothing updates by itself: the widget never contacts GitHub, only this script does, and only when you run it. Pass `-Reinstall` to copy the scripts and restart the card even when there is nothing new. If you installed from a ZIP, download the latest ZIP and run `install.ps1` from it instead.

To remove everything: `powershell -ExecutionPolicy Bypass -File .\uninstall.ps1`

## How it gets the number

The widget reads the login token Claude Code keeps in `~\.claude\.credentials.json` and calls `https://api.anthropic.com/api/oauth/usage` with it, once every 5 minutes (15 minutes after a rate-limit response). That is the same data `/usage` shows. Anthropic has not published this endpoint, so an update can change or remove it, and the card would then show an old value or an error until the widget is fixed.

What the widget does and does not do with your token:

- It reads the token from the local credentials file and sends it only to `api.anthropic.com`.
- It never prints, copies, logs or stores the token, and it never refreshes it. Claude Code refreshes the token itself. If the token has expired, the card shows `token expired` until you use Claude Code again.
- Nothing else leaves your machine. There is no telemetry and no other network call. (`update.ps1` talks to GitHub, but only when you run it.)
- It stores only spend numbers (used, limit, percent, timestamps) in `spend_cache.json` next to the scripts.

Anyone who can read your credentials file already has full access to your Claude account. This widget does not change that, but it is a reason to keep the install under your own user account.

## How the numbers work

- **Spend, limit, percent:** from the usage endpoint above.
- **Pace:** a straight-line projection. Month-to-date spend divided by the fraction of the calendar month that has passed, compared with the limit. Under 85% of the limit is `Under pace`, 85 to 105% is `On pace`, above 105% is `Over pace` (with the date the limit would be reached). No projection is shown in the first two days of a month. If your billing month does not start on the 1st, or you spend in bursts, expect it to be rough.
- **Context, today, 7 days:** parsed from Claude Code's local transcripts in `~\.claude\projects`. This covers this machine only. Cache reads are shown separately because they dominate the totals and are much cheaper than fresh input.
- **Estimated cost:** the status line logs Claude Code's own session cost estimate (list price), so it only counts sessions that ran with the status line installed. It is not your bill.
- **Colors:** green below 75% of the limit, yellow from 75%, red from 90% (the thresholds the endpoint reports).

## Troubleshooting

If there is no card on the screen, open `Claude usage widget` from the Start menu. If it is not listed there, or the card does not start at login, run `install.ps1` again to recreate the shortcuts.

| Card says | Meaning |
|---|---|
| `token expired` | Use Claude Code once; it refreshes the login. |
| `no credentials` | Claude Code is not signed in on this machine, or you use a custom `CLAUDE_CONFIG_DIR` that the overlay cannot see. |
| `offline` | The request did not get through, for example no network. The card keeps the last value and tries again in 5 minutes. |
| `rate limited` | The endpoint throttled the widget. It backs off to 15 minutes and keeps the last value. |
| `no monthly spend limit` | Your account has no spend limit to track. |
| `http 401` / `http 403` | The login lacks access to this endpoint, for example an API-key-only setup. |

Run `python ~\.claude\usage-widget\claude_spend.py` to make one request and see what the widget would show.

## Contributing

Changes are welcome and are designed to be made with Claude. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Files

- `src/claude_overlay.pyw`: the card
- `src/claude_spend.py`: the endpoint call and cache
- `src/claude_pace.py`: the month-end projection
- `src/claude_statusline.py`: the Claude Code status line
- `install.ps1`, `update.ps1`, `uninstall.ps1`
- `tests/`: unit tests (`python -m unittest discover tests`)
- `CLAUDE.md`: instructions Claude follows when installing or changing this repo

Not affiliated with or endorsed by Anthropic. Windows only for now: on macOS Claude Code stores its login in the system keychain, which this version does not read, and Linux is untested.
