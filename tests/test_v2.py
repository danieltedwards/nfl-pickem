"""V2 leakage, calibration and selection tests (real cached data; skipped if not built)."""
import numpy as np
import pandas as pd
import pytest

from nfl_pickem import paths

V2 = paths.PROCESSED / "v2"
pytestmark = pytest.mark.skipif(not (V2 / "features_v2.parquet").exists(), reason="run the V2 build first")


def _week(g, season, week):
    from nfl_pickem.features import builder
    from nfl_pickem.v2 import features as f2
    ts = pd.read_parquet(paths.PROCESSED / "team_game_stats.parquet")
    qs = pd.read_parquet(paths.PROCESSED / "qb_game_stats.parquet")
    base = builder.build_all(g, ts, qs, [season], weeks=(week, week), save=False)
    return f2.build_v2(g, base, [season], only=(season, week)).set_index("game_id")


def test_v2_features_ignore_future_outcomes(monkeypatch):
    g = pd.read_parquet(V2 / "games.parquet")
    before = _week(g, 2023, 10)
    T = pd.read_parquet(V2 / "team_game_v2.parquet")
    fut = set(g[(g.season > 2023) | ((g.season == 2023) & (g.week >= 10))].game_id)
    T2 = T.copy()
    T2.loc[T2.game_id.isin(fut), ["o_epa_gt", "o_press", "o_third_rate"]] += 0.5
    g2 = g.copy()
    m = g2.game_id.isin(fut)
    g2.loc[m, "home_score"] += 21
    g2["home_margin"] = g2.home_score - g2.away_score
    real_read = pd.read_parquet

    def fake_read(p, *a, **k):
        if str(p).endswith("team_game_v2.parquet"):
            return T2
        return real_read(p, *a, **k)
    monkeypatch.setattr(pd, "read_parquet", fake_read)
    after = _week(g2, 2023, 10)
    cols = [c for c in before.columns if c.startswith(("x2_", "elo_"))]
    pd.testing.assert_frame_equal(before[cols], after[cols])


def test_symmetric_calibration_never_flips_sides():
    from nfl_pickem.v2.evaluate import calibrate
    rng = np.random.default_rng(0)
    n = 2000
    o = pd.DataFrame({"game_id": [f"g{i}" for i in range(n)], "season": np.repeat([2014, 2015, 2016, 2017], n // 4),
                      "week": 1, "mu": rng.normal(0, 3, n), "sd": 13.5, "line": 3.5})
    o["margin"] = 3.5 + rng.normal(0, 13.5, n) + 5  # all home covers more often: pure home bias
    c = calibrate(o)
    side_home = c.p_home >= c.p_away
    assert (side_home == (c.mu - c.line > 0)).all()


def test_probabilities_sum_to_one():
    from nfl_pickem.v2.evaluate import calibrate
    o = pd.DataFrame({"game_id": ["a", "b"], "season": 2014, "week": 1, "mu": [3.0, -1.0], "sd": 13.0,
                      "line": [3.0, 2.5], "margin": [3.0, 7.0]})
    c = calibrate(o)
    assert np.allclose(c.p_home + c.p_away + c.p_push, 1)
    assert c.p_push.iloc[0] > 0 and c.p_push.iloc[1] == 0


def test_top_picks_distinct_and_ranked():
    from nfl_pickem.v2.evaluate import top_picks
    c = pd.DataFrame({"game_id": list("abcdefg"), "season": 2020, "week": 3, "line": 3.5,
                      "conf": [.1, .5, .3, .3, .2, .05, .4], "p_home": .5, "p_away": .45, "cm": 1.0})
    p = top_picks(c)
    assert list(p.game_id) == ["b", "g", "c", "d", "e"] and p.game_id.is_unique


def test_live_settle_matches_backtest(tmp_path, monkeypatch):
    """Freeze a past week through the live path, settle it, and check it equals the walk-forward record."""
    import pandas as pd
    from nfl_pickem.v2 import live, evaluate as V
    if not (live.OUT / "final_10_ensemble.parquet").exists():
        import pytest
        pytest.skip("V2 outputs not built")
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "TRACKER", tmp_path / "t.csv")
    monkeypatch.setattr(live, "V1_LIVE", tmp_path / "none")
    live.predict(2026, 14, now=pd.Timestamp("2026-09-01", tz="UTC"))
    live.settle(2026, 14)
    t = pd.read_csv(tmp_path / "t.csv")
    c = pd.read_parquet(live.OUT / "final_10_ensemble.parquet")
    ref = V.top_picks(c[(c.season == 2026) & (c.week == 14)])
    got = t[t.engine == "10_ensemble"].sort_values("rank")
    assert list(got.game_id) == list(ref.game_id)
    assert list(got.result.fillna("")) == list(ref.result)
