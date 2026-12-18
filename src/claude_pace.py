"""Linear month-end projection of spend against the monthly limit (calendar month, local time)."""
from datetime import datetime, timedelta


def pace(used, limit, now=None):
    now = now or datetime.now().astimezone()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    elapsed = (now - start).total_seconds()
    frac = elapsed / (nxt - start).total_seconds()
    out = {"frac": frac, "proj": None, "verdict": None, "hit": None}
    if elapsed < 2 * 86400 or used <= 0 or limit <= 0:  # too early in the month to say anything useful
        return out
    proj = used / frac
    ratio = proj / limit
    out.update(proj=proj, ratio=ratio, verdict="under" if ratio < 0.85 else "at" if ratio <= 1.05 else "over")
    if proj > limit:
        out["hit"] = start + timedelta(seconds=elapsed * limit / used)
    return out
