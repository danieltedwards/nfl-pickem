"""The static site's JavaScript core must reproduce the Python engine layer exactly."""
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import norm

os.environ.setdefault("GRIDIRON_NO_WORKER", "1")
os.environ.setdefault("GRIDIRON_NOW", "2026-12-17T15:00:00Z")  # before Week 15 kickoff: keeps "current week" fixed

from nfl_pickem.app import services as S  # noqa: E402
from nfl_pickem.v2 import registry as R  # noqa: E402
from nfl_pickem.v2.selection import SelectionSpec, select_picks  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "src" / "nfl_pickem" / "web" / "static" / "core.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    from nfl_pickem.web.export import export
    out = tmp_path_factory.mktemp("site") / "site"
    export(out)
    return out


def _run(site, task, tmp_path):
    f = tmp_path / "task.json"
    f.write_text(json.dumps(task))
    r = subprocess.run(["node", str(ROOT / "tests" / "web_harness.js"), str(CORE), str(site), str(f)],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_export_contents(site):
    meta = json.loads((site / "data" / "meta.json").read_text())
    assert meta["current"] == {"season": 2026, "week": 15}
    ids = {m["id"] for m in meta["models"]}
    assert {"v2:10_ensemble", "v2:09_market_adjusted_margin", "v1:champion", "v1:retro_50_20"} <= ids
    assert (site / "index.html").exists() and (site / "core.js").exists() and (site / "app.js").exists()
    wk = json.loads((site / "data" / "week" / "2026_w15.json").read_text())
    assert len(wk["games"]) == 16
    assert any(s["available"] for s in meta["studies"])


def test_js_core_matches_python(site, tmp_path):
    xs = list(np.linspace(-9, 9, 73)) + [-40, 40, 7.1, -7.1]
    rec_cases = [("v2:09_market_adjusted_margin", 5, [1, 14]), ("v2:10_ensemble", 5, [1, 14]),
                 ("v1:champion", 5, [1, 18]), ("v1:retro_50_20", 5, [1, 14]), ("v2:05_regularised_regression", 1, [1, 18]),
                 ("v2:03_elo", 16, [1, 14])]
    games15 = S.week_games(2026, 15).game_id.tolist()[:6]
    rep = []
    for mid in ("v2:01_original_weighted", "v2:10_ensemble", "v1:champion"):
        t = R.load(mid).set_index("game_id")
        for gid in games15:
            for d in (-3.0, 1.0, 0.5, 2.5):
                rep.append([mid, gid, float(t.loc[gid].line + d)])
    spec = {"n": 4, "locked": [games15[5]], "rejected": [games15[0]], "forced": {games15[2]: "home"}}
    pw = [0.55, 0.61, 0.48, 0.7]
    legs = [{"p_win": 0.5, "p_push": 0.05}, {"p_win": 0.6, "p_push": 0.0}, {"p_win": 0.45, "p_push": 0.08}]
    task = {"cdf": xs, "records": rec_cases, "reprice": rep, "select": [["v2:10_ensemble", 2026, 15, spec]],
            "dist": pw, "parlay": [[legs, "reduce"], [legs, "loss"]],
            "history": [["v2:09_market_adjusted_margin", 3, list(range(2016, 2027)), [1, 18]]]}
    js = _run(site, task, tmp_path)

    assert np.allclose(js["cdf"], norm.cdf(xs), atol=1e-13, rtol=0)

    for (mid, n, w), got in zip(rec_cases, js["records"]):
        py = S.records(mid, n=n, weeks=tuple(w))
        for per in ("historical", "validation"):
            for k in ("W", "L", "P", "perfect_weeks", "weeks"):
                assert got[per][k] == py[per][k], (mid, n, per, k)
            assert math.isclose(got[per]["brier"], py[per]["brier"], rel_tol=1e-9)
            assert [(s["season"], s["record"], s["perfect"]) for s in got[per]["by_season"]] == \
                   [(s["season"], s["record"], s["perfect"]) for s in py[per]["by_season"]]

    for (mid, gid, L), got in zip(rep, js["reprice"]):
        t = R.load(mid)
        row = t[t.game_id == gid]
        py = R.reprice(mid, row, np.array([L])).iloc[0]
        for k in ("p_home", "p_away", "p_push"):
            assert abs(got[k] - py[k]) < 1e-11, (mid, gid, L, k)

    t = R.load("v2:10_ensemble")
    b = t[(t.season == 2026) & (t.week == 15)]
    py = select_picks(b, SelectionSpec(n=4, locked=spec["locked"], rejected=spec["rejected"], forced_side=spec["forced"],
                                       exclude_started=False))
    assert js["select"][0] == [[r.game_id, r.pick_side, r.status, int(r.rank)] for r in py.itertuples()]

    assert np.allclose(js["dist"], S.win_distribution(np.array(pw), np.zeros(4)))
    for (lg, rule), got in zip(task["parlay"], js["parlay"]):
        py = S.parlay(lg, rule)
        for k in ("p_hit", "p_all_win", "fair_decimal_odds"):
            assert math.isclose(got[k], py[k], rel_tol=1e-12)
    ph = S.parlay_history("v2:09_market_adjusted_margin", 3, list(range(2016, 2027)), (1, 18))
    assert js["history"][0]["hits"] == ph["hits"] and js["history"][0]["weeks"] == ph["weeks"]
    assert math.isclose(js["history"][0]["mean_predicted"], ph["mean_predicted"], rel_tol=1e-9)
