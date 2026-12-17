"""Matchup Analyzer: everything known about one game, from real model outputs and source data."""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.app import services as S
from nfl_pickem.app import store, verify, weather
from nfl_pickem.v2 import engines as E
from nfl_pickem.v2 import playoffs
from nfl_pickem.v2 import registry as R

KEY_FEATURES = [
    ("x_spread", "market", "Market line (home expected margin)"),
    ("x2_elo_edge", "elo", "Elo spread minus market line"),
    ("x_qb_epa", "qb_perf", "QB EPA/play difference (home - away)"),
    ("x_qb_avail", "qb_avail", "QB availability (expected starter vs regular)"),
    ("x2_sos_epa_m", "sos_epa_sr", "Opponent-adjusted EPA/play edge"),
    ("x2_sos_db_m", "dropback_rush", "Opponent-adjusted dropback EPA edge"),
    ("x2_sos_rush_m", "dropback_rush", "Opponent-adjusted rush EPA edge"),
    ("x2_sos_press_m", "pressure", "Pressure vs protection edge"),
    ("x2_sos_expl_m", "explosive", "Explosive-play edge"),
    ("x2_sos_rz_m", "red_zone_third", "Red-zone TD rate edge"),
    ("x2_sos_third_m", "red_zone_third", "Third-down conversion edge"),
    ("x2_to_margin", "turnover_regression", "Turnover margin per game (regresses)"),
    ("x2_pyth_luck", "pyth_luck", "Wins above Pythagorean expectation"),
    ("x_inj_prev", "other_injuries", "Injury burden (last report, away - home)"),
    ("x2_inj_snap", "injury_snaps", "Snap-weighted absences"),
    ("x_rest", "rest_travel", "Rest days (home - away)"),
    ("x_travel", "rest_travel", "Travel distance edge (1000 km)"),
    ("x_st_m", "special_teams", "Special-teams EPA edge"),
    ("x_coach_cr", "coaching_matchups", "Coach career ATS edge"),
    ("venue_clim_temp", "climate", "Venue climatology temperature (deg F)"),
]


def analyze(gid: str, model: str, tz: str, line_override: float | None = None) -> dict:
    g = S.games().set_index("game_id").loc[gid]
    season, week = int(g.season), int(g.week)
    contest = store.get_contest_lines(season, week)
    cl = contest.get(gid)
    if line_override is not None:
        cl = line_override
    # every model at the line in use
    models = []
    for m in R.list_models():
        b = S.week_board(m["id"], season, week, {gid: cl} if cl is not None else None)
        if b.empty or gid not in set(b.game_id):
            continue
        r = b[b.game_id == gid].iloc[0]
        models.append({"id": m["id"], "name": m["name"], "family": m["family"], "mu": r.mu, "sd": r.sd,
                       "proj_home_spread": -r.mu, "p_home": r.p_home, "p_away": r.p_away, "p_push": r.p_push,
                       "p_home_cond": r.p_home_cond, "side": r.pick_team, "edge": r.edge, "ecm": r.ecm})
    sel = next((x for x in models if x["id"] == model), None)
    market_home = -float(g.spread_line) if pd.notna(g.spread_line) else None
    sweep = []
    t = R.load(model)
    row = t[t.game_id == gid]
    if len(row) and market_home is not None:
        hs = np.arange(market_home - 10, market_home + 10.01, 0.5)
        rr = pd.concat([row] * len(hs), ignore_index=True)
        rp = R.reprice(model, rr, -hs)
        sweep = [{"home_spread": float(h), "p_home": float(a), "p_away": float(b), "p_push": float(c)}
                 for h, a, b, c in zip(hs, rp.p_home, rp.p_away, rp.p_push)]
    F = pd.read_parquet(paths.PROCESSED / "v2" / "features_v2.parquet")
    feats = []
    fr = F[F.game_id == gid]
    removed = set(__import__("json").loads((paths.ROOT / "configs" / "v2_feature_set.json").read_text())["removed_groups"])
    if len(fr):
        fr = fr.iloc[0]
        hist = F[F.season.between(2016, 2025)]
        for col, grp, label in KEY_FEATURES:
            if col in F:
                v = fr[col]
                pctl = float((hist[col] < v).mean()) if pd.notna(v) else None
                feats.append({"col": col, "group": grp, "label": label, "value": None if pd.isna(v) else float(v),
                              "pctile": pctl, "in_engines": grp not in removed})
    po = playoffs.load()
    pctx = None
    if po is not None and gid in set(po.game_id):
        pctx = po[po.game_id == gid].iloc[0].to_dict()
    qb = [r for r in verify.qb_report(season, week)["rows"] if r["game_id"] == gid]
    wx = weather.load_week(season, week)
    explainer = None
    if sel:
        explainer = {"line_home": cl if cl is not None else market_home, "p_push": sel["p_push"],
                     "p_home": sel["p_home"], "p_away": sel["p_away"], "p_home_cond": sel["p_home_cond"],
                     "integer": abs(((cl if cl is not None else market_home) or 0.5) % 1) < 1e-9}
    from nfl_pickem.app.sensitivity import qb_options
    return {"game_id": gid, "season": season, "week": week, "home": g.home_team, "away": g.away_team,
            "kickoff": S.fmt_kick(g.kickoff_utc, tz), "kickoff_utc": str(g.kickoff_utc), "stadium": g.stadium,
            "roof": g.roof, "surface": g.surface, "div_game": bool(g.div_game), "total": g.total_line,
            "market_line_home": market_home, "contest_line_home": cl, "models": models, "sel": sel, "sweep": sweep,
            "features": feats, "playoff": pctx, "qb": qb,
            "inj_home": verify.injury_report(season, week, g.home_team)[:12],
            "inj_away": verify.injury_report(season, week, g.away_team)[:12],
            "weather": (wx or {}).get("by_game", {}).get(gid), "weather_fetched": (wx or {}).get("fetched_utc"),
            "clim_temp": None if not len(F[F.game_id == gid]) else F[F.game_id == gid].venue_clim_temp.iloc[0],
            "explainer": explainer, "result": None if pd.isna(g.home_score) else f"{g.away_team} {int(g.away_score)} - {g.home_team} {int(g.home_score)}",
            "qb_opts": {"home": qb_options(g.home_team, season), "away": qb_options(g.away_team, season)}}
