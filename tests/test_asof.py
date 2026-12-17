"""As-of / leakage tests on real cached data: changing future outcomes must not change
earlier features or picks. Skipped if data has not been ingested."""
import numpy as np
import pandas as pd
import pytest

from nfl_pickem import paths

pytestmark = pytest.mark.skipif(not (paths.PROCESSED / "games.parquet").exists(), reason="run ingest first")


@pytest.fixture(scope="module")
def frames():
    g = pd.read_parquet(paths.PROCESSED / "games.parquet")
    ts = pd.read_parquet(paths.PROCESSED / "team_game_stats.parquet")
    qs = pd.read_parquet(paths.PROCESSED / "qb_game_stats.parquet")
    return g, ts, qs


def _build(g, ts, qs, season, week):
    from nfl_pickem.features import builder
    return builder.build_all(g, ts, qs, [season], weeks=(week, week), save=False).set_index("game_id")


def test_future_scores_do_not_change_features(frames):
    g, ts, qs = frames
    base = _build(g, ts, qs, 2024, 9)
    g2 = g.copy()
    fut = (g2.season == 2024) & (g2.week >= 9) | (g2.season > 2024)
    g2.loc[fut, "home_score"] = g2.loc[fut, "home_score"] + 17  # scramble future outcomes
    g2["home_margin"] = g2.home_score - g2.away_score
    g2["home_cover_margin"] = g2.home_margin + g2.home_spread
    ts2 = ts.copy()
    fut_ids = set(g2.loc[fut, "game_id"])
    ts2.loc[ts2.game_id.isin(fut_ids), "off_epa"] += 1.0
    qs2 = qs.copy()
    qs2.loc[qs2.game_id.isin(fut_ids), "qb_epa"] -= 1.0
    after = _build(g2, ts2, qs2, 2024, 9)
    xcols = [c for c in base.columns if c.startswith("x_") and c != "x_inj_late"]
    pd.testing.assert_frame_equal(base[xcols], after[xcols])


def test_lock_precedes_every_kickoff_and_history_precedes_lock(frames):
    g, ts, qs = frames
    F = _build(g, ts, qs, 2026, 14)
    assert (F.lock_utc <= F.kickoff_utc).all()
    wk = g[(g.season == 2026) & (g.week == 14)]
    assert F.lock_utc.iloc[0] == wk.kickoff_utc.min()


def test_week1_uses_only_prior_seasons(frames):
    g, ts, qs = frames
    F = _build(g, ts, qs, 2025, 1)
    assert (F.season_games_min == 0).all()  # no current-season games known at Week 1 lock


def test_spread_sign_against_known_2026_games(frames):
    g, _, _ = frames
    x = g.set_index("game_id")
    # Bills were 2.5-point road favourites at Green Bay and won 40-37 (nflverse).
    r = x.loc["2026_14_BUF_GB"]
    assert r.spread_line == -2.5 and r.home_cover_margin == -0.5
    # Lions 9.5-point home favourites beat Titans 31-24: home failed to cover.
    r = x.loc["2026_14_TEN_DET"]
    assert r.home_spread == -9.5 and r.home_cover_margin == -2.5


def test_no_duplicate_games(frames):
    g, _, _ = frames
    assert g.game_id.is_unique
