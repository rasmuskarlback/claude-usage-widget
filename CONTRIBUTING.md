# Contributing

This repo is meant to be changed with Claude. You do not need to be a developer.

## The short version

1. Clone the repo and open Claude Code in the folder.
2. Describe the change in plain words, for example:
   - "The compact card should also show the date the limit resets."
   - "Add a notification when I pass 75% of my limit."
   - "The tooltip text is confusing, make it clearer."
3. Claude reads `CLAUDE.md`, makes the change on a branch, runs the tests, and shows you the result on screen.
4. If you are happy, ask Claude to push the branch and open a pull request. Someone reviews it before it is merged into `main`.

After a change is merged, everyone gets it by running `update.ps1` from their clone (or asking Claude to update the widget).

## Trying a change before you install it

`pythonw src\claude_overlay.pyw` runs the card straight from the folder. Close any installed copy first (right-click the card), since only one can run at a time. `.\dev-restart.ps1` stops that development copy and starts it again with your latest changes, and Claude runs it for you after each change. `python -m unittest discover tests` runs the tests. They need no network or login.

## Ground rules

These keep the tool safe to hand around inside a company. Claude is told to follow them too.

- The only network call is the usage request to `api.anthropic.com`. No other servers, no telemetry.
- The login token is never printed, logged, stored or sent anywhere else, and never refreshed.
- No personal data in the repo: no real spend numbers, names, emails, or screenshots showing them.
- Python standard library only. The installer has to work on Windows PowerShell 5.1.
- Keep the compact card compact.
- One change per pull request, and update the README if you add something users will see.

## Ideas that would be welcome

- A pace based on the last 7 days instead of the whole month
- A setting for the billing start day
- Showing the 5-hour and weekly windows for Pro and Max accounts
- Notifications at 75% and 90% of the limit
- macOS or Linux support
