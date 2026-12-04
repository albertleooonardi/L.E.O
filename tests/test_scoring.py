import pytest

from backend import scoring
from backend.scoring import GUESS, effective_score, live_adjustment, ranking_score, tier_for

def test_tier_boundaries():
    assert [tier_for(s) for s in (0, 39, 40, 69, 70, 100)] == ["light", "light", "standard", "standard", "strong", "strong"]

def test_source_priority():
    base = {"model": "m", "tier": "standard"}
    assert effective_score(base) == (55, "guess")
    assert effective_score({**base, "score_measured": 62}) == (62, "measured")
    assert effective_score({**base, "score_measured": 62, "score_override": 90}) == (90, "override")

def test_skill_score_wins_over_overall_for_that_skill():
    c = {"model": "m", "tier": "strong", "score_measured": 80, "skill_scores": {"design": 45}}
    assert effective_score(c, "design") == (45, "measured")
    assert effective_score(c, "coding") == (80, "measured")

def test_unmeasured_skill_falls_back_to_overall():
    c = {"model": "m", "tier": "standard", "skill_scores": {"coding": 70}}
    assert effective_score(c, "design") == (55, "guess")

def test_live_adjustment_needs_five_calls_and_is_clamped():
    assert live_adjustment(4, 0) == 0
    assert live_adjustment(10, 0) == 5
    assert live_adjustment(5, 5) == -15
    assert live_adjustment(17, 3) == 0  # 0.85 success is neutral

def test_live_never_moves_an_override():
    c = {"model": "m", "tier": "standard", "score_override": 50, "ok": 0, "failed": 20}
    assert effective_score(c) == (50, "override")

def test_live_label_and_bounds():
    c = {"model": "m", "tier": "light", "ok": 0, "failed": 10}
    assert effective_score(c) == (15, "guess+live")
    c = {"model": "m", "tier": "strong", "score_measured": 98, "ok": 10, "failed": 0}
    assert effective_score(c) == (100, "measured+live")


@pytest.fixture
def rankings(tmp_path, monkeypatch):
    """Point the rankings file at a temp path and clear the module cache."""
    path = tmp_path / "model_rankings.json"
    monkeypatch.setattr(scoring, "RANKINGS_PATH", path)
    monkeypatch.setattr(scoring, "_rankings", None)
    return path

def test_ranking_sits_between_measured_and_guess(rankings):
    rankings.write_text('{"big-coder": 82}')
    c = {"model": "big-coder[1m]", "tier": "standard"}
    assert ranking_score("big-coder[1m]") == 82
    assert effective_score(c) == (82, "ranking")
    assert effective_score({**c, "score_measured": 60}) == (60, "measured")
    assert effective_score({**c, "model": "other"}) == (GUESS["standard"], "guess")

def test_rankings_skip_the_comment_and_values_that_are_not_scores(rankings):
    rankings.write_text('{"_comment": "format", "low": -1, "high": 101, "half": 80.5, "word": "82", "flag": true, "edge": 100}')
    assert ranking_score("_comment") is None
    for model in ("low", "high", "half", "word", "flag"):
        assert ranking_score(model) is None, model
        assert effective_score({"model": model, "tier": "light"}) == (GUESS["light"], "guess")
    assert ranking_score("edge") == 100


@pytest.mark.parametrize("content", [None, "{not json", "[1, 2]"])
def test_missing_or_malformed_rankings_give_none(rankings, content):
    if content is not None:
        rankings.write_text(content)
    assert ranking_score("big-coder") is None
