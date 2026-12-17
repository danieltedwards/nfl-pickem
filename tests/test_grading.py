"""Grading conventions (handoff §5/§11). Synthetic numbers only."""
import numpy as np
import pandas as pd

from nfl_pickem.backtest.metrics import binom_tail, summary, wilson
from nfl_pickem.backtest.selection import grade_pick, p_cover_from_margin, select_week
from nfl_pickem.grading import cover_margin, grade, grade_one, home_spread_from_nflverse


def test_favorite_cover_by_one_and_half():
    assert cover_margin(27, 20, -5.5) == 1.5  # -5.5 favourite wins by 7
    assert grade_one(27, 20, -5.5) == "W"


def test_favorite_push_on_integer_line():
    assert grade_one(23, 20, -3) == "P"


def test_underdog_covers_losing_by_less():
    assert grade_one(20, 24, +7.5) == "W"
    assert grade_one(20, 28, +7.5) == "L"


def test_half_point_never_pushes():
    for a in range(0, 40):
        for b in range(0, 40, 3):
            assert grade_one(a, b, -2.5) in ("W", "L")


def test_tie_game():
    assert grade_one(20, 20, +1.5) == "W" and grade_one(20, 20, -1.5) == "L" and grade_one(20, 20, 0) == "P"


def test_nflverse_sign_convention():
    # nflverse spread_line = home expected margin (positive = home favoured)
    assert home_spread_from_nflverse(3.0) == -3.0


def test_grade_missing_is_blank():
    assert grade([np.nan])[0] == ""


def test_pick_grading_symmetry():
    assert grade_pick("home", 1.5) == "W" and grade_pick("away", 1.5) == "L"
    assert grade_pick("home", 0.0) == "P" and grade_pick("away", 0.0) == "P"
    assert grade_pick("home", float("nan")) == ""


def test_probability_coherence():
    mu = np.linspace(-10, 10, 21)
    for integer in (False, True):
        ph, pp, pa = p_cover_from_margin(mu, 13.5, np.full(21, integer))
        assert np.allclose(ph + pp + pa, 1)
        assert (pp >= -1e-12).all()
        if not integer:
            assert np.allclose(pp, 0)


def test_select_five_distinct_deterministic():
    b = pd.DataFrame({"game_id": [f"g{i}" for i in range(8)] + ["g0"], "pick_side": ["home"] * 9,
                      "confidence": [0.1, 0.3, 0.3, 0.2, 0.05, 0.4, 0.0, 0.25, 0.9]})
    s = select_week(b, 5)
    assert len(s) == 5 and s.game_id.is_unique
    assert list(s.game_id) == ["g0", "g5", "g1", "g2", "g7"]  # tie 0.3 broken by game_id
    s2 = select_week(b.sample(frac=1, random_state=3), 5)
    assert list(s2.game_id) == list(s.game_id)


def test_fewer_than_five_games_not_padded():
    b = pd.DataFrame({"game_id": ["a", "b"], "pick_side": ["home", "away"], "confidence": [0.1, 0.2]})
    assert len(select_week(b, 5)) == 2


def test_perfect_week_definition():
    picks = pd.DataFrame({"season": 1, "week": [1] * 5 + [2] * 5,
                          "result": ["W"] * 5 + ["W", "W", "W", "W", "P"]})
    s = summary(picks)
    assert s["perfect_weeks"] == 1 and s["W"] == 9 and s["P"] == 1


def test_stats_helpers():
    lo, hi = wilson(46, 70)
    assert 0.53 < lo < 0.55 and 0.75 < hi < 0.77
    assert abs(binom_tail(5, 5) - 1 / 32) < 1e-12


def test_reprice_moves_probability_with_contest_line():
    from nfl_pickem.predict import reprice
    b = pd.DataFrame({"game_id": ["g"], "home_team": ["H"], "away_team": ["A"], "home_spread": [10.5],
                      "spread_line": [-10.5], "exp_home_cover_margin": [-0.5]})
    worse = reprice(b, pd.DataFrame({"game_id": ["g"], "home_spread": [13.5]}))  # away now lays 13.5
    better = reprice(b, pd.DataFrame({"game_id": ["g"], "home_spread": [7.5]}))
    assert worse.p_away_cover[0] < better.p_away_cover[0]
    assert worse.exp_home_cover_margin[0] == 2.5 and worse.pick_side[0] == "home"
    same = reprice(b, pd.DataFrame({"game_id": ["g"], "home_spread": [10.0]}))
    assert same.p_push[0] > 0  # integer contest line carries push risk
