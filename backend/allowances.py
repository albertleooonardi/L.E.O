"""Shared allowance vocabulary and freshness rules."""
import math
import time

WINDOW_SECONDS = {"minute": 60, "hour": 3600, "5h": 18000, "day": 86400,
                  "week": 604800, "review_5h": 18000, "review_week": 604800, "month": 2592000, "unknown": 120, "key": 300}
SOURCE_RANK = {"counted": 0, "learned": 1, "headers": 2, "provider": 3}
STATES = ("blocked", "low", "ok", "unknown", "unlimited")


def number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def observation(unit, window, source, *, limit=None, left=None, used=None, resets_at=None, as_of=None):
    if left is None and limit is not None and used is not None:
        left = max(0, limit - used)
    if used is None and limit is not None and left is not None:
        used = max(0, limit - left)
    return dict(unit=unit, window=window, source=source, limit=limit, left=left, used=used,
                resets_at=resets_at, as_of=time.time() if as_of is None else as_of)


def fresh(row, now):
    reset = row["resets_at"]
    if reset is not None:
        return row["as_of"] <= now < reset
    return 0 <= now - row["as_of"] < WINDOW_SECONDS[row["window"]]


def state(row):
    left, limit = row["left"], row["limit"]
    if left is None:
        return "unknown"
    if left <= 0:
        return "blocked"
    return "low" if limit and left / limit <= .2 else "ok"


def display_row(rows, now, count, day_window=None):
    fresh_rows = [r for r in rows if fresh(r, now) and (r["left"] is not None or (r["unit"] == "dollars" and r["used"] is not None))]
    # A live rejection supersedes an earlier successful observation.
    newest_block = max((r["as_of"] for r in fresh_rows if r["source"] == "learned"), default=0)
    fresh_rows = [r for r in fresh_rows if r["as_of"] >= newest_block]
    if fresh_rows:
        chosen = max(fresh_rows, key=lambda r: (SOURCE_RANK[r["source"]], r["as_of"]))
        if chosen["limit"] is None and chosen["left"] is not None:
            # A rejection says "none left" without the size of the allowance; an earlier reading of the same window knows it.
            size = max((r for r in rows if r["limit"] is not None and r["unit"] == chosen["unit"] and r["window"] == chosen["window"]),
                       key=lambda r: r["as_of"], default=None)
            if size:
                chosen = dict(chosen, limit=size["limit"], used=max(0, size["limit"] - chosen["left"]))
        return chosen
    known = max((r for r in rows if r["limit"] is not None), key=lambda r: r["as_of"], default=None)
    if not known:
        return None
    if known["unit"] != "requests" or known["window"] not in ("day", "hour", "minute"):
        return dict(known, left=None, used=None, resets_at=None) if fresh(known, now) else None
    seconds = WINDOW_SECONDS[known["window"]]
    if known["window"] == "day":
        start, end = day_window or (now - now % seconds, now - now % seconds + seconds)
    else:
        start, end = now - seconds, None
    return observation("requests", known["window"], "counted", limit=known["limit"],
                       used=count(start), resets_at=end,
                       as_of=now)
