"""Claude Code status line: model and current context size.

Claude Code pipes a JSON object to stdin after each response. The context size
is read from the last assistant usage block in the session transcript.
"""
import json
import os
import sys

TAIL_BYTES = 2_000_000
WINDOW_GUESS = 1_000_000  # only used if the input JSON has no window size


def fmt(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def last_context(path):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read().decode("utf-8", errors="ignore")
    except OSError:
        return None
    for line in reversed(data.splitlines()):
        if '"usage"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        m = d.get("message")
        if d.get("type") == "assistant" and isinstance(m, dict) and "usage" in m:
            if d.get("isSidechain"):
                continue
            u = m["usage"]
            return (u.get("input_tokens", 0)
                    + u.get("cache_creation_input_tokens", 0)
                    + u.get("cache_read_input_tokens", 0))
    return None


C = {"model": "\033[1;36m", "dim": "\033[2m", "ok": "\033[32m", "warn": "\033[33m",
     "bad": "\033[31m", "cost": "\033[35m", "end": "\033[0m"}
COSTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_costs.json")


def paint(kind, text):
    return f"{C[kind]}{text}{C['end']}"


def level(value, warn, bad, higher_is_worse=True):
    if higher_is_worse:
        return "bad" if value >= bad else "warn" if value >= warn else "ok"
    return "bad" if value <= bad else "warn" if value <= warn else "ok"


def log_cost(session, cost):
    """Record per-day cost deltas so the overlay can total today and the week."""
    from datetime import datetime
    try:
        try:
            with open(COSTS) as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        e = data.setdefault(session, {"last": 0.0, "days": {}})
        delta = cost - e["last"] if cost >= e["last"] else cost
        day = datetime.now().astimezone().date().isoformat()
        e["days"][day] = round(e["days"].get(day, 0.0) + delta, 6)
        e["last"] = cost
        tmp = COSTS + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, COSTS)
    except OSError:
        pass


def read_spend():
    """Monthly account spend, from the cache the overlay keeps fresh (no network here)."""
    import time
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "spend_cache.json")) as f:
            c = json.load(f)
        if "used" not in c:
            return None
        pct = c["pct"]
        kind = "bad" if pct >= c.get("crit", 90) else "warn" if pct >= c.get("warn", 75) else "ok"
        if time.time() - c.get("ts", 0) > 1800:
            kind = "dim"
        out = paint("dim", "month ") + paint(kind, f"${c['used']:.0f}/${c['limit']:.0f} ({pct:.0f}%)")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import claude_pace
        pc = claude_pace.pace(c["used"], c["limit"])
        if pc["proj"]:
            pk = "dim" if kind == "dim" else {"under": "ok", "at": "warn", "over": "bad"}[pc["verdict"]]
            word = {"under": "under pace", "at": "on pace", "over": "over pace"}[pc["verdict"]]
            out += paint("dim", " | ") + paint(pk, f"{word} ~${pc['proj']:.0f}")
        return out
    except (OSError, ValueError, KeyError):
        return None


def main():
    try:
        inp = json.load(sys.stdin)
    except ValueError:
        inp = {}
    model = (inp.get("model") or {}).get("display_name") or "Claude"
    parts = [paint("model", model)]
    cw = inp.get("context_window") or {}
    cu = cw.get("current_usage") or {}
    if cu:
        ctx = (cu.get("input_tokens", 0) + cu.get("cache_creation_input_tokens", 0)
               + cu.get("cache_read_input_tokens", 0))
    else:
        ctx = last_context(inp.get("transcript_path") or "")
    if ctx is not None:
        window = cw.get("context_window_size") or WINDOW_GUESS
        pct = ctx * 100 // window
        parts.append(paint("dim", "ctx ") + paint(level(pct, 25, 50), f"{fmt(ctx)} ({pct}%)"))
    pc = inp.get("prompt_cache") or {}
    if pc.get("hit_ratio") is not None:
        r = pc["hit_ratio"] * 100
        parts.append(paint("dim", "cache ") + paint(level(r, 90, 70, False), f"{r:.0f}%"))
    sp = read_spend()
    if sp:
        parts.append(sp)
    cost = (inp.get("cost") or {}).get("total_cost_usd")
    if cost is not None:
        parts.append(paint("cost", f"${cost:.2f}"))
        if inp.get("session_id"):
            log_cost(inp["session_id"], float(cost))
    sys.stdout.write(paint("dim", " | ").join(parts))


if __name__ == "__main__":
    main()
