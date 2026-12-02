"""Model strength as a 0-100 score, with the source it came from and a live adjustment from recent calls."""

import json
import re
from pathlib import Path
from typing import Literal

GUESS: dict[str, int] = {"light": 30, "standard": 55, "strong": 75}
STANDARD_FROM = 40
STRONG_FROM = 70
SCORE_MIN, SCORE_MAX = 0, 100

LIVE_MIN_CALLS = 5
LIVE_NEUTRAL = 0.85
LIVE_GAIN = 60
LIVE_FLOOR, LIVE_CEILING = -15, 5

RANKINGS_PATH = Path(__file__).with_name("model_rankings.json")
_SUFFIX = re.compile(r"\[[^\]]*\]$")
_rankings: dict | None = None


def tier_for(score: int) -> Literal["light", "standard", "strong"]:
    """Tier name for a score."""
    if score >= STRONG_FROM:
        return "strong"
    return "standard" if score >= STANDARD_FROM else "light"


def live_adjustment(ok: int, failed: int) -> int:
    """Score change from the recent success rate; zero until enough calls have finished."""
    n = ok + failed
    if n < LIVE_MIN_CALLS:
        return 0
    adj = round((ok / n - LIVE_NEUTRAL) * LIVE_GAIN)
    return max(LIVE_FLOOR, min(LIVE_CEILING, adj))


def _load_rankings() -> dict:
    """Read the rankings file once; a missing or malformed file counts as empty."""
    global _rankings
    if _rankings is None:
        try:
            data = json.loads(RANKINGS_PATH.read_text())
        except (OSError, ValueError):
            data = {}
        _rankings = data if isinstance(data, dict) else {}
    return _rankings


def ranking_score(model_id: str) -> int | None:
    """Published ranking score for a model id, ignoring a trailing suffix like `[1m]`. The file's `_comment` key and any
    value that is not a whole number from 0 to 100 count as no ranking, rather than being clamped into range."""
    key = _SUFFIX.sub("", model_id or "")
    score = None if key.startswith("_") else _load_rankings().get(key)
    valid = isinstance(score, int) and not isinstance(score, bool) and SCORE_MIN <= score <= SCORE_MAX
    return score if valid else None


def effective_score(c: dict, skill: str | None = None) -> tuple[int, str]:
    """Score and source label for a connection, optionally for one skill."""
    measured = (c.get("skill_scores") or {}).get(skill) if skill else None
    if measured is None:
        measured = c.get("score_measured")
    if c.get("score_override") is not None:
        return c["score_override"], "override"
    if measured is not None:
        score, source = measured, "measured"
    elif (ranked := ranking_score(c.get("model", ""))) is not None:
        score, source = ranked, "ranking"
    else:
        score, source = GUESS.get(c.get("tier"), GUESS["standard"]), "guess"
    adj = live_adjustment(c.get("ok", 0), c.get("failed", 0))
    score = max(SCORE_MIN, min(SCORE_MAX, score + adj))
    return score, f"{source}+live" if adj else source
