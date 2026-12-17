"""Quarterback and injury verification.

For each team in a week, the expected starting QB used by the engines (as of the lock) is cross-checked
against every independent source available: the timestamped depth chart, the nflverse schedule's QB
listing, the current week's injury report and the team's most recent actual starter (most dropbacks).
Disagreements and QBs listed Out/Doubtful are flagged. A historical audit measures how often the
pre-lock expected QB was the QB who actually started (most dropbacks).
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import canon
from nfl_pickem.features.context import POS_W, STATUS_W
from nfl_pickem.ingest.sources import latest_cached

OUT = paths.ARTIFACTS / "app" / "verification"


@lru_cache(maxsize=4)
def _names(season: int) -> dict:
    names = {}
    g = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet")
    for side in ("home", "away"):
        for i, n in zip(g[f"{side}_qb_id"], g[f"{side}_qb_name"]):
            if isinstance(i, str):
                names[i] = n
    for kind, fname, col in (("depth_charts", f"depth_charts_{season}.parquet", "player_name"),
                             ("injuries", f"injuries_{season}.parquet", "full_name")):
        f = latest_cached(kind, fname)
        if f is not None:
            d = pd.read_parquet(f, columns=["gsis_id", col])
            names.update(dict(zip(d.gsis_id, d[col])))
    return names


def _injuries(season: int, week: int) -> pd.DataFrame:
    f = latest_cached("injuries", f"injuries_{season}.parquet")
    if f is None:
        return pd.DataFrame()
    d = pd.read_parquet(f)
    d = d[(d.week == week) & (d.season == season)].copy()
    d["team"] = d.team.map(canon)
    return d


def qb_report(season: int, week: int) -> dict:
    games = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet")
    wk = games[(games.season == season) & (games.week == week)]
    if wk.empty:
        return {"rows": [], "available": False}
    F = pd.read_parquet(paths.PROCESSED / "features.parquet").set_index("game_id")
    names = _names(season)
    from nfl_pickem.features.context import DepthCharts
    dc = DepthCharts([season]).qb1(pd.Timestamp.now(tz="UTC")) if season >= 2025 else {}
    inj = _injuries(season, week)
    q = pd.read_parquet(paths.PROCESSED / "v2" / "qb_game_v2.parquet")
    q = q[q.season == season].copy()
    q["week"] = q.game_id.str.split("_").str[1].astype(int)
    last = q[q.week < week].sort_values(["team", "week", "db"]).groupby("team").tail(1).set_index("team")
    rows = []
    for g in wk.itertuples():
        for side in ("home", "away"):
            team = getattr(g, f"{side}_team")
            exp = F[f"{side}_qb_exp"].get(g.game_id) if g.game_id in F.index else None
            src = F["qb_src"].get(g.game_id, "") if g.game_id in F.index else ""
            src = src.split("/")[0 if side == "home" else 1] if "/" in str(src) else src
            sched = getattr(g, f"{side}_qb_id")
            d = dc.get(team)
            lst = last.qb_id.get(team) if team in last.index else None
            st = inj[(inj.team == team) & (inj.gsis_id == exp)] if len(inj) and isinstance(exp, str) else pd.DataFrame()
            status = st.report_status.iloc[0] if len(st) and isinstance(st.report_status.iloc[0], str) else None
            practice = st.practice_status.iloc[0] if len(st) else None
            srcs = {"engine (as of lock)": exp, "depth chart": d[0] if d else None, "schedule listing": sched,
                    "last starter": lst}
            known = {k: v for k, v in srcs.items() if isinstance(v, str)}
            flags = []
            if len(set(known.values())) > 1:
                flags.append("sources disagree: " + ", ".join(f"{k}={names.get(v, v)}" for k, v in known.items()))
            if status in ("Out", "Doubtful"):
                flags.append(f"expected QB listed {status} on this week's report")
            elif status == "Questionable":
                flags.append("expected QB listed Questionable")
            rows.append({"game_id": g.game_id, "team": team, "side": side,
                         "expected_qb": names.get(exp, exp), "expected_src": src,
                         "depth_chart_qb": names.get(d[0], d[0]) if d else None,
                         "depth_chart_dt": str(d[2]) if d else None,
                         "schedule_qb": names.get(sched, sched) if isinstance(sched, str) else getattr(g, f"{side}_qb_name"),
                         "last_starter": names.get(lst, lst), "injury_status": status, "practice_status": practice,
                         "flags": flags, "verified": not flags})
    return {"rows": rows, "available": True, "accuracy": load_accuracy()}


def injury_report(season: int, week: int, team: str) -> list[dict]:
    """Players on this week's report with status, weighted by the engines' position weights."""
    d = _injuries(season, week)
    if d.empty:
        return []
    d = d[d.team == team].copy()
    d["status_w"] = d.report_status.map(STATUS_W).fillna(0.0)
    d["pos_w"] = d.position.map(POS_W).fillna(0.2)
    d["impact"] = np.where(d.position == "QB", np.nan, d.status_w * d.pos_w)
    d = d.sort_values(["status_w", "pos_w"], ascending=False)
    return [{"player": r.full_name, "position": r.position, "status": r.report_status if isinstance(r.report_status, str) else "",
             "practice": r.practice_status if isinstance(r.practice_status, str) else "",
             "injury": r.report_primary_injury if isinstance(r.report_primary_injury, str) else (r.practice_primary_injury or ""),
             "impact": None if np.isnan(r.impact) else float(r.impact)} for r in d.itertuples()]


def accuracy_audit() -> dict:
    """How often was the engines' pre-lock expected QB the actual starter (most dropbacks)?"""
    F = pd.read_parquet(paths.PROCESSED / "features.parquet")
    q = pd.read_parquet(paths.PROCESSED / "v2" / "qb_game_v2.parquet")
    actual = q.sort_values("db").groupby(["game_id", "team"]).tail(1).set_index(["game_id", "team"]).qb_id
    rows = []
    for side in ("home", "away"):
        a = F[["game_id", "season", f"{side}_team", f"{side}_qb_exp", "qb_src"]].copy()
        a.columns = ["game_id", "season", "team", "exp", "src"]
        a["src"] = a.src.str.split("/").str[0 if side == "home" else 1]
        a["actual"] = [actual.get((g, t)) for g, t in zip(a.game_id, a.team)]
        rows.append(a)
    a = pd.concat(rows)
    a = a[a.actual.notna() & a.exp.notna()]
    a["hit"] = a.exp == a.actual
    by_season = a.groupby("season").hit.agg(["mean", "size"]).reset_index()
    by_src = a.groupby("src").hit.agg(["mean", "size"]).reset_index()
    out = {"overall": float(a.hit.mean()), "n": int(len(a)),
           "by_season": [{"season": int(r.season), "accuracy": float(r["mean"]), "n": int(r["size"])} for _, r in by_season.iterrows()],
           "by_source": [{"source": r.src, "accuracy": float(r["mean"]), "n": int(r["size"])} for _, r in by_src.iterrows()],
           "misses_recent": a[~a.hit].sort_values("game_id").tail(15)[["game_id", "team", "exp", "actual", "src"]].to_dict("records")}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "qb_accuracy.json").write_text(json.dumps(out, indent=1))
    return out


def load_accuracy() -> dict | None:
    f = OUT / "qb_accuracy.json"
    return json.loads(f.read_text()) if f.exists() else None
