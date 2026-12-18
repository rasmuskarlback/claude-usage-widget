"""Fetch the account's monthly spend (the figure /usage shows) and cache it.

Uses the OAuth access token Claude Code already keeps in ~/.claude/.credentials.json
and the same undocumented endpoint /usage uses. Read-only: it never refreshes the
token (Claude Code does that itself) and never writes the token anywhere.
"""
import json
import os
import time
import urllib.error
import urllib.request

CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
CREDS = os.path.join(CLAUDE_DIR, ".credentials.json")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spend_cache.json")
URL = "https://api.anthropic.com/api/oauth/usage"


def read_cache():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_cache(c):
    tmp = CACHE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f)
    os.replace(tmp, CACHE)


def _money(block):
    return block["amount_minor"] / (10 ** block.get("exponent", 2))


def parse_usage(data):
    """Turn the endpoint's JSON into {used, limit, pct, warn, crit, currency}, or None if there is no limit."""
    sp = data.get("spend") or {}
    if sp.get("used") and sp.get("limit"):
        used, limit = _money(sp["used"]), _money(sp["limit"])
        pct = used / limit * 100 if limit else 0.0
    else:
        ex = data.get("extra_usage") or {}
        used = (ex.get("used_credits") or 0) / 100
        limit = (ex.get("monthly_limit") or 0) / 100
        pct = ex.get("utilization") or 0.0
    if limit <= 0:
        return None
    meter = data.get("meter") or {}
    return {"used": used, "limit": limit, "pct": pct,
            "warn": meter.get("warning", 75.0), "crit": meter.get("critical", 90.0),
            "currency": (sp.get("used") or {}).get("currency", "USD")}


def fetch():
    """One request. Returns the cache dict (updated on success, annotated on failure)."""
    old = read_cache() or {}
    now = time.time()
    attempt = {"attempt_ts": now}
    try:
        with open(CREDS) as f:
            oauth = json.load(f)["claudeAiOauth"]
    except (OSError, ValueError, KeyError):
        old.update(attempt, status="no credentials")
        _write_cache(old)
        return old
    if oauth.get("expiresAt", 0) / 1000 < now + 30:
        old.update(attempt, status="token expired")
        _write_cache(old)
        return old
    req = urllib.request.Request(URL, headers={
        "Authorization": "Bearer " + oauth["accessToken"],
        "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json",
        "User-Agent": "claude-usage-widget/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r)
        parsed = parse_usage(data)
        if parsed is None:  # no monthly spend limit on this account: nothing to track against
            old.pop("used", None)
            old.update(attempt, status="no monthly spend limit")
            _write_cache(old)
            return old
        c = {"ts": now, "attempt_ts": now, "status": "ok", **parsed}
        _write_cache(c)
        return c
    except urllib.error.HTTPError as e:
        old.update(attempt, status="rate limited" if e.code == 429 else f"http {e.code}")
    except Exception as e:  # network down, timeout, bad JSON
        old.update(attempt, status="offline")
    _write_cache(old)
    return old


if __name__ == "__main__":
    # Dry run: one request, prints what the widget would show.
    r = fetch()
    if r.get("status") == "ok":
        print(f"OK: ${r['used']:.2f} of ${r['limit']:.2f} ({r['pct']:.1f}%)")
    else:
        print("Not OK:", r.get("status"))
