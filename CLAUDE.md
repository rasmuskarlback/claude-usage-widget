# Instructions for Claude

This repo is a small Windows tool (an overlay card plus a Claude Code status line) that shows monthly Claude spend and pace. There are two jobs you may be asked to do:

- **A. Install it for a user** who gave you the repo link. Follow section A.
- **B. Change the code** because a colleague wants to fix or improve something. Follow section B.

## A. Installing this for a user

If the user asked you to install or set up this widget, follow these steps in order. Talk to the user in plain, non-technical language. They may not know what Python, PowerShell or a token is.

### 1. Check the basics

- This only supports Windows 10 and 11. On macOS or Linux, say so and stop.
- If the files are not on disk yet, get them first: `gh repo clone <repo>` if `gh` is signed in, otherwise `git clone <repo>`. If the repo is private and both fail, ask the user to download the ZIP from GitHub (Code, then Download ZIP), unzip it, and tell you where it is. Do not try to work around missing access.

### 2. Get the user's consent before installing

Explain, in two or three sentences, and wait for a clear yes:

- It adds a small card to the screen showing how much of their monthly Claude spend limit they have used, and whether they are on pace. It also adds a line to the bottom of Claude Code.
- To get that number it uses the Claude login already stored on their computer and asks Anthropic's servers for their usage every 5 minutes. The token is never shown, saved or sent anywhere else. Nothing else leaves their computer.
- It is an unofficial tool using an unpublished Anthropic endpoint, so it can stop working after an update.

If they hesitate, stop and let them decide.

### 3. Install

Run from the repo folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

- If it fails because Python is missing, tell the user you need to install Python 3 with winget, get a yes, then re-run with `-InstallPython`.
- If it says a status line already exists in their settings, ask before re-running with `-Force`. That replaces their current Claude Code status line (a backup is saved).
- Use `-SkipStartup` only if they do not want it to start at login.

### 4. Check it worked

- The installer ends with a line like `OK: $84 of $800 (10.5%)`. That means it is working.
- Confirm the card is running: a `pythonw.exe` process whose command line contains `claude_overlay.pyw`.
- If the check says something else, look it up in the Troubleshooting table in `README.md` and explain it simply. `token expired` is common and harmless: using Claude Code once fixes it. `no monthly spend limit` means their account has no limit to show, so the spend line will not work for them.

### 5. Tell the user what they got

- A dark card appeared near the top-left of the screen. Drag it to move it, double-click to expand it, or drag the grip in its bottom-right corner to resize it (smaller shows less, the smallest is just the amount). Right-click it (or click the `⋯` in its top-right corner) for a menu to change the bar style and colors or close it.
- The bar fills as spend grows. The faded part shows where the month is projected to end. Hover the bar for a short explanation.
- The new line at the bottom of Claude Code appears after their next message. Restarting Claude Code makes it show up straight away.
- It starts by itself at login. If they close it, or it does not start, they can open it from the Start menu: press the Windows key, type "Claude usage widget" and press Enter.
- To get the latest version later, run `.\update.ps1` from the same folder (or ask Claude to update the widget). To remove everything, run `.\uninstall.ps1`.

### Updating an existing install

If the user asks to update the widget, find the folder they installed from (the clone, not `~\.claude\usage-widget`) and run from there:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\update.ps1
```

- It pulls the latest `main` from GitHub, lists what changed, copies the new scripts in and restarts the card. It leaves their status line, login shortcut, card position and colors alone, and makes sure the Start menu shortcut exists. It ends with the same `OK: ...` check as the installer.
- If it says the folder has local changes or is on another branch, explain that and ask before changing anything in the folder.
- If it says the folder is not a git clone, they installed from a ZIP. Ask them to download the latest ZIP, unzip it, and run `install.ps1` from the new folder. Pass `-Force` only if they want the status line replaced.
- If they cannot find the folder, clone the repo again (step 1) and run `install.ps1` from the new clone.

### Rules

- Never read, print, copy or paste the contents of `.credentials.json`, and do not add code that sends the token or spend data anywhere except `api.anthropic.com`.
- Do not edit the scripts to change what they send or where. If the user wants a change, make it in the repo and say so.
- Do not commit, push or publish anything on the user's behalf.

## B. Changing the code (for contributors)

The people asking you are usually not developers. Work in plain language, keep each change small, and explain what you did when you finish.

### Workflow

1. Work on a branch (`git switch -c short-description`), never directly on `main`.
2. Try changes without installing: `pythonw src\claude_overlay.pyw` runs the card straight from the folder and keeps its cache files next to the scripts (they are git-ignored). Only one card can run at a time, so ask the user to right-click-close an installed copy first. Check the spend call with `python src\claude_spend.py`.
   - **Restart the card automatically after every change.** Whenever you have edited anything under `src/` that the card uses (`claude_overlay.pyw`, `claude_spend.py`, `claude_pace.py`), run `powershell -NoProfile -ExecutionPolicy Bypass -File .\dev-restart.ps1` before you report back, without asking. It stops the card started from this folder and starts it again, so the user always sees the latest code. Do it once at the end of a batch of edits, not after each single edit. If it says another copy is running, ask the user to right-click-close that one, then run it again. It never stops the installed copy.
3. Run the tests: `python -m unittest discover tests`. They use only the standard library and need no network or login. Add or update tests for any change in `src/claude_pace.py` or `src/claude_spend.py` (for example `parse_usage`).
4. For visual changes, look at the result: launch the card, wait about 5 seconds, then capture its window from PowerShell (call `SetProcessDPIAware`, take `GetWindowRect` of the `pythonw` process's `MainWindowHandle`, copy that rectangle from the screen). Hovering is simulated by moving the mouse over the card.
5. Commit with a clear message, push the branch, and open a pull request to `main` using the template. Only do this if the user asks you to.

### Rules that must not be broken

- **One network call only:** `GET https://api.anthropic.com/api/oauth/usage`, from `src/claude_spend.py`. No other hosts, no analytics, no telemetry.
- **The token is sacred:** never print, log, copy, cache or transmit it, and never refresh it (Claude Code does that). Do not put tokens or any `.credentials.json` content in code, tests, commits or chat.
- **No personal data in the repo:** no real spend figures, names, emails, screenshots of real spend or of other people's windows, and no cache files (`spend_cache.json`, `session_costs.json`, `overlay_pos.json`). Use made-up numbers in tests.
- **Standard library only.** Python 3.9 or newer. `install.ps1` must keep working on Windows PowerShell 5.1.
- **Stay compact.** The card starts small and expands on double-click. Do not add things to the compact view without removing something.
- **Keep docs in sync.** If you add a status message the card can show, add it to the Troubleshooting table in `README.md`. If you change install steps, update section A.
- One change per pull request.

### Where things are

- `src/claude_spend.py`: the endpoint call, `parse_usage`, and the spend cache
- `src/claude_pace.py`: the month-end projection and the under/at/over thresholds
- `src/claude_overlay.pyw`: the card (drawing, tooltip, polling, expand and collapse)
- `src/claude_statusline.py`: the Claude Code status line (reads the cache, makes no network calls)
- `install.ps1`, `uninstall.ps1`: installer and remover
- `update.ps1`: pulls `main` in the user's clone and re-runs the installer without touching settings or the login shortcut
- `dev-restart.ps1`: restarts the development copy of the card (never the installed one)
- `tests/test_widget.py`: unit tests

### Ideas people have asked for

A trailing 7-day pace instead of the month average (needs spend snapshots logged over time), a setting for the billing start day, showing the 5-hour and weekly windows that the endpoint returns for Pro and Max plans, notifications at 75% and 90%, and macOS or Linux support (the login lives in the keychain there).
