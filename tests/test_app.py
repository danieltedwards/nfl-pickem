"""GRIDIRON OS application tests (real prediction data, isolated app state)."""
import os

import numpy as np
import pandas as pd
import pytest

os.environ["GRIDIRON_NO_WORKER"] = "1"
os.environ.setdefault("GRIDIRON_NOW", "2026-12-17T15:00:00Z")  # before Week 15's first kickoff

from fastapi.testclient import TestClient  # noqa: E402

from nfl_pickem.app import services as S, store  # noqa: E402
from nfl_pickem.v2 import registry as R  # noqa: E402

pytestmark = pytest.mark.skipif(not (R.V2_OUT / "final_10_ensemble.parquet").exists(), reason="V2 outputs not built")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(store, "DB", tmp_path / "gridiron.db")
    from nfl_pickem.app.main import app
    return TestClient(app)


PAGES = ["/", "/board", "/matchup", "/pickem", "/parlay", "/engines", "/lab", "/tracker", "/data", "/settings",
         "/healthz", "/api/models", "/api/board", "/api/records"]


@pytest.mark.parametrize("url", PAGES)
def test_every_page_renders(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text[-500:]


def test_current_week_and_board_are_real():
    assert S.current_week() == (2026, 15)
    b = S.week_board("v2:10_ensemble", 2026, 15)
    assert len(b) == 16 and b.game_id.is_unique
    assert np.allclose(b.p_home + b.p_away + b.p_push, 1)
    assert not b.started.any()


def test_contest_line_reprices_and_persists(client):
    gid = "2026_15_MIA_GB"  # market GB -13.5
    base = S.week_board("v2:10_ensemble", 2026, 15).set_index("game_id").loc[gid]
    client.post("/board/lines", data={"season": 2026, "week": 15, f"line__{gid}": "-14.5"})
    assert store.get_contest_lines(2026, 15) == {gid: -14.5}
    moved = S.week_board("v2:10_ensemble", 2026, 15, store.get_contest_lines(2026, 15)).set_index("game_id").loc[gid]
    assert moved.line_source == "contest" and moved.p_home < base.p_home      # laying more points is harder
    client.post("/board/lines", data={"season": 2026, "week": 15, f"line__{gid}": ""})
    assert store.get_contest_lines(2026, 15) == {}
    assert len(store.contest_line_history(2026, 15)) == 2                   # history is append-only


def test_pickem_lock_reject_force_and_snapshots(client):
    data = {"model": "v2:10_ensemble", "season": "2026", "week": "15", "n": "5", "lock_2026_15_NO_TB": "1",
            "rej_2026_15_MIA_GB": "1", "side_2026_15_DAL_LA": "home", "action": "save", "name": "t"}
    r = client.post("/pickem", data=data, follow_redirects=False)
    bid = r.headers["location"].split("/")[3].split("?")[0]
    data["board_id"] = bid
    client.post("/pickem", data=data, follow_redirects=False)
    b = store.get_board(bid)
    assert len(b["snapshots"]) == 2
    picks = pd.DataFrame(b["snapshots"][0]["picks"])
    assert len(picks) == 5 and "2026_15_NO_TB" in set(picks.game_id) and "2026_15_MIA_GB" not in set(picks.game_id)
    assert picks.set_index("game_id").status["2026_15_NO_TB"] == "locked"


def test_parlay_math():
    legs = [{"p_win": 0.5, "p_push": 0.0}, {"p_win": 0.5, "p_push": 0.0}]
    assert S.parlay(legs)["p_hit"] == pytest.approx(0.25)
    assert S.parlay(legs)["fair_american_odds"] == pytest.approx(300)
    legs = [{"p_win": 0.45, "p_push": 0.1}, {"p_win": 0.5, "p_push": 0.0}]
    assert S.parlay(legs, "reduce")["p_hit"] == pytest.approx(0.55 * 0.5)
    assert S.parlay(legs, "loss")["p_hit"] == pytest.approx(0.45 * 0.5)
    assert S.american_to_decimal(-110) == pytest.approx(1 + 100 / 110)


def test_win_distribution_is_exact():
    d = S.win_distribution(np.array([0.6, 0.5]), np.zeros(2))
    assert d == pytest.approx([0.2, 0.5, 0.3])


def test_active_engine_is_a_setting(client):
    client.post("/settings/active", data={"model": "v2:09_market_adjusted_margin"})
    assert store.get_settings()["active_model"] == "v2:09_market_adjusted_margin"
    assert "Market-adjusted" in client.get("/").text
    assert client.post("/settings/active", data={"model": "nope"}).status_code == 404


def test_records_are_separated():
    r = S.records("v1:retro_50_20", n=5, weeks=(1, 14))
    v26 = [s for s in r["validation"]["by_season"] if s["season"] == 2026][0]
    assert v26["record"] == "50-20-0" and v26["perfect"] == 4      # reproduces the retrospective fit
    assert "IN-SAMPLE" in r["validation"]["warning"]
    assert set(r) == {"historical", "validation", "prospective"}


def test_jobs_run_and_persist(client, tmp_path, monkeypatch):
    from nfl_pickem.app import jobs
    from nfl_pickem.v2 import investigate
    monkeypatch.setattr(investigate, "OUT", tmp_path)   # keep committed study results untouched
    jid = jobs.submit("study", {"study": "splits", "args": {}})
    jobs.execute(jid)
    j = store.get_job(jid)
    assert j["status"] == "done" and j["progress"] == 1.0
    assert (tmp_path / "splits.json").exists()
    jid = jobs.submit("custom_backtest", {"config": {"name": "t", "engine": "weighted", "weights": {"qb_perf": 1.0}, "speed": "m"}})
    jobs.execute(jid)
    j = store.get_job(jid)
    assert j["status"] == "done", j["error"]
    mid = j["result"]["model_id"]
    assert mid in {m["id"] for m in R.list_models()}
    assert client.get(f"/board?model={mid}").status_code == 200
    import shutil
    for f in R.CUSTOM.glob(mid.split(":")[1] + ".*"):
        f.unlink()
    if not any(R.CUSTOM.iterdir()):
        shutil.rmtree(R.CUSTOM)


def test_failed_job_reports_error(client):
    from nfl_pickem.app import jobs
    jid = jobs.submit("study", {"study": "does_not_exist"})
    jobs.execute(jid)
    j = store.get_job(jid)
    assert j["status"] == "failed" and "KeyError" in j["error"]


def test_optional_password(client, monkeypatch):
    import base64
    monkeypatch.setenv("GRIDIRON_PASSWORD", "s3cret")
    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 401
    bad = base64.b64encode(b"gridiron:nope").decode()
    assert client.get("/", headers={"Authorization": f"Basic {bad}"}).status_code == 401
    good = base64.b64encode(b"gridiron:s3cret").decode()
    assert client.get("/", headers={"Authorization": f"Basic {good}"}).status_code == 200


def test_lab_run_validates_study_arguments(client, monkeypatch):
    from nfl_pickem.app import jobs
    seen = {}
    monkeypatch.setattr(jobs, "submit", lambda kind, p: seen.setdefault("p", p) and "x")
    assert client.post("/lab/run", data={"study": "nope"}, follow_redirects=False).status_code == 400
    client.post("/lab/run", data={"study": "rank_performance", "model": "v2:10_ensemble"}, follow_redirects=False)
    assert seen["p"] == {"study": "rank_performance", "args": {}}
