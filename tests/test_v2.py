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
                      "conf": [.1, .5, .3, .3, .2, .05, .4], "cm": 1.0})
    c["p_home"], c["p_away"] = .5 + c.conf / 2, .5 - c.conf / 2  # conf is defined as |p_home - p_away|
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
    from nfl_pickem.v2 import versions
    monkeypatch.setattr(versions, "ROOT", tmp_path / "versions")
    live.predict(2026, 14, now=pd.Timestamp("2026-09-01", tz="UTC"))
    live.settle(2026, 14)
    t = pd.read_csv(tmp_path / "t.csv")
    c = pd.read_parquet(live.OUT / "final_10_ensemble.parquet")
    ref = V.top_picks(c[(c.season == 2026) & (c.week == 14)])
    got = t[t.engine == "10_ensemble"].sort_values("rank")
    assert list(got.game_id) == list(ref.game_id)
    assert list(got.result.fillna("")) == list(ref.result)


def test_versions_are_immutable(tmp_path, monkeypatch):
    import pandas as pd
    import pytest
    from nfl_pickem.v2 import versions
    monkeypatch.setattr(versions, "ROOT", tmp_path)
    t = pd.Timestamp("2026-12-01T12:00:00Z")
    meta = {"lock_utc": "2026-12-04T01:15:00+00:00"}
    v1 = versions.write_version(2026, 14, {"picks.csv": "a\n1\n"}, t, meta)
    with pytest.raises(FileExistsError):
        versions.write_version(2026, 14, {"picks.csv": "a\n2\n"}, t, meta)
    v2 = versions.write_version(2026, 14, {"picks.csv": "a\n3\n"}, t + pd.Timedelta(hours=1), meta)
    v3 = versions.write_version(2026, 14, {"picks.csv": "a\n4\n"}, pd.Timestamp("2026-12-05T00:00:00Z"), meta)
    assert versions.official(2026, 14) == v2          # latest pre-lock version
    assert versions.read(2026, 14, v1).a.iloc[0] == 1  # first version untouched
    with pytest.raises(ValueError):                   # post-lock version cannot be made official
        versions.designate(2026, 14, v3, now=pd.Timestamp("2026-12-02T00:00:00Z"))
    with pytest.raises(ValueError):                   # no designation after the lock
        versions.designate(2026, 14, v1, now=pd.Timestamp("2026-12-06T00:00:00Z"))
    versions.designate(2026, 14, v1, now=pd.Timestamp("2026-12-02T00:00:00Z"))
    assert versions.official(2026, 14) == v1
    assert all(v["verified"] for v in versions.list_versions(2026, 14))


def test_reprice_reproduces_every_model_and_moves_correctly():
    import numpy as np
    import pytest
    from nfl_pickem.v2 import registry as R
    if not (R.V2_OUT / "final_10_ensemble.parquet").exists():
        pytest.skip("V2 outputs not built")
    for m in ["v2:09_market_adjusted_margin", "v2:10_ensemble", "v1:champion"]:
        t = R.load(m).dropna(subset=["p_home"]).tail(300)
        r = R.reprice(m, t, t.line.to_numpy())
        assert np.nanmax(np.abs(r.p_home - t.p_home)) < 1e-9
        worse = R.reprice(m, t, t.line.to_numpy() + 3.0)   # home must win by 3 more
        assert (worse.p_home <= r.p_home + 1e-12).all()
        assert np.allclose(worse.p_home + worse.p_away + worse.p_push, 1)


def test_select_picks_lock_reject_force():
    import pandas as pd
    from nfl_pickem.v2.selection import SelectionSpec, select_picks
    b = pd.DataFrame({"game_id": list("abcdefg"), "p_home": [.60, .40, .55, .52, .50, .45, .58],
                      "p_away": [.40, .60, .45, .48, .50, .55, .42], "p_push": 0.0})
    base = select_picks(b, SelectionSpec(n=3))
    assert list(base.game_id) == ["a", "b", "g"]
    r = select_picks(b, SelectionSpec(n=3, rejected=["a"]))            # replacement fills in
    assert list(r.game_id) == ["b", "g", "c"]
    r = select_picks(b, SelectionSpec(n=3, locked=["e"]))              # lock a weak game
    assert set(r.game_id) == {"a", "b", "e"} and r.set_index("game_id").status["e"] == "locked"
    r = select_picks(b, SelectionSpec(n=2, locked=["a"], forced_side={"a": "away"}))
    ra = r.set_index("game_id").loc["a"]
    assert ra.pick_side == "away" and abs(ra.edge + 0.2) < 1e-12 and bool(ra.forced)
    assert len(select_picks(b, SelectionSpec(n=None))) == 7
    assert list(select_picks(b, SelectionSpec(n=None, min_edge=0.11)).game_id) == ["a", "b", "g"]


def test_vectorised_selection_matches_loop():
    from nfl_pickem.v2 import registry as R
    from nfl_pickem.v2.selection import _select_all_weeks_loop, select_all_weeks
    for mid in ("v2:09_market_adjusted_margin", "v2:10_ensemble", "v1:champion"):
        t = R.load(mid)
        for n, me in [(5, None), (1, None), (None, None), (3, 0.05)]:
            a, b = select_all_weeks(t, n, me), _select_all_weeks_loop(t, n, me)
            assert a[list(b.columns)].equals(b)
