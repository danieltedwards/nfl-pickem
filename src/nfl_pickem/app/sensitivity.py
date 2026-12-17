"""Scenario sensitivity: change the starting QB, the game-time temperature or a player's injury status,
rebuild the affected features with the production feature code, re-fit every V2 engine on the data
available at the lock and re-predict the game. Line changes do not need a re-fit (see pricing.py).

The baseline is re-fitted the same way, so the reported effect isolates the scenario. Engines are
re-fitted once at the lock (the stored walk-forward for trees re-fits every 4 weeks), so the baseline
can differ slightly from the stored prediction; both are shown.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.features.context import POS_W, STATUS_W
from nfl_pickem.v2 import engines as E
from nfl_pickem.v2 import registry as R
from nfl_pickem.v2.pricing import cond_platt, push_prob

SC = "__scenario"


def _rebuild_week(season: int, week: int, scenario: dict) -> pd.DataFrame:
    from nfl_pickem.features import builder
    from nfl_pickem.v2 import features as f2
    from nfl_pickem.v2.live import latest_games
    from nfl_pickem import data as data_mod
    g = latest_games()
    ts = pd.read_parquet(paths.PROCESSED / "team_game_stats.parquet")
    qs = pd.read_parquet(paths.PROCESSED / "qb_game_stats.parquet")
    base = builder.build_all(g, ts, qs, [season], save=False, only=(season, week), scenario=scenario)
    return f2.build_v2(g, base, [season], only=(season, week))


def _fits(d: E.D, games: pd.DataFrame, season: int, hps: dict) -> dict:
    from sklearn.linear_model import ElasticNet, Ridge
    from nfl_pickem.v2.run import elo_columns
    removed = set(json.loads((paths.ROOT / "configs" / "v2_feature_set.json").read_text())["removed_groups"])
    fs = E.feature_cols(exclude=removed)
    out = {"01_original_weighted": E.index_engine(d, E.original_index(d))}
    w = pd.read_csv(R.V2_OUT / "oos" / "optimised_weights_by_season.csv").set_index("season").loc[season]
    gs = {g: E.V2_GROUPS[g] for g in E.V2_GROUPS if g not in removed}
    sig = E.SignalsV2(d, gs)
    out["02_optimised_weighted"] = E.index_engine(d, sig.index({k[2:-1]: float(v) for k, v in w.items() if pd.notna(v)}))
    k, h, r = hps["03_elo"].replace("elo_k", "").split("_h")[0], hps["03_elo"].split("_h")[1].split("_r")[0], hps["03_elo"].split("_r")[1]
    col = elo_columns(d, games, [(float(k), float(h), float(r))])[0]
    out["03_elo"] = E.elo_engine(d, col)
    hp = hps["04_opp_adjusted_epa"]
    sp, a = hp[5], float(hp.split("alpha")[1])
    cols = [f"x2_sos_epa_{sp}", f"x2_sos_sr_{sp}", f"x2_sos_db_{sp}", f"x2_sos_rush_{sp}", f"x_st_{sp}", "home_ind"]
    out["04_opp_adjusted_epa"] = E.linear_engine(d, cols, "margin", lambda a=a: Ridge(alpha=a))
    hp = hps["05_regularised_regression"]
    a, l1 = float(hp[1:].split("_l1")[0]), float(hp.split("_l1")[1])
    out["05_regularised_regression"] = E.linear_engine(d, fs, "margin", lambda a=a, l1=l1: ElasticNet(alpha=a, l1_ratio=l1, max_iter=5000))
    gb = {"d2_lr05_i200": dict(max_depth=2, learning_rate=0.05, max_iter=200, min_samples_leaf=80),
          "d3_lr03_i300": dict(max_depth=3, learning_rate=0.03, max_iter=300, min_samples_leaf=80)}[hps["06_gradient_boosting"]]
    out["06_gradient_boosting"] = E.tree_engine(d, fs, "gbdt", gb)
    out["07_random_forest"] = E.tree_engine(d, fs, "rf", {"min_samples_leaf": int(hps["07_random_forest"][4:])})
    out["08_bayesian_hierarchical"] = E.bayes_engine(d, float(hps["08_bayesian_hierarchical"][5:]))
    hp = hps["09_market_adjusted_margin"]
    a, sh = float(hp.split("alpha")[1].split("_")[0]), float(hp.split("shrink")[1])
    out["09_market_adjusted_margin"] = E.linear_engine(d, fs, "cover", lambda a=a: Ridge(alpha=a), shrink=sh)
    return out


def run(params: dict, progress=None) -> dict:
    from nfl_pickem.v2.run import load
    gid = params["game_id"]
    items = params.get("items", [])
    season, week = int(gid[:4]), int(gid[5:7])
    sc = {"qb": {}, "temp": {}}
    for it in items:
        if it["type"] == "qb":
            sc["qb"][it["team"]] = it["qb_id"]
        elif it["type"] == "temp":
            sc["temp"][gid] = float(it["temp_f"])
    prog = progress or (lambda f, m="": None)
    prog(0.02, "loading features")
    d0, games = load()
    F = d0.F.copy()
    row = F[F.game_id == gid].copy()
    if row.empty:
        raise ValueError(f"{gid} is not in the feature table")
    diag = {}
    if sc["qb"] or sc["temp"]:
        prog(0.08, "rebuilding features with the scenario (production feature code)")
        base_rb = _rebuild_week(season, week, None).set_index("game_id").loc[gid]
        scen_rb = _rebuild_week(season, week, sc).set_index("game_id").loc[gid]
        num = [c for c in row.columns if c in scen_rb.index and pd.api.types.is_numeric_dtype(row[c])]
        stored = row.iloc[0][num].astype(float)
        diag["rebuild_vs_stored_max_abs_diff"] = float(np.nanmax(np.abs(base_rb[num].astype(float).to_numpy() - stored.to_numpy())))
        changed = {c: (float(base_rb[c]), float(scen_rb[c])) for c in num
                   if not (pd.isna(base_rb[c]) and pd.isna(scen_rb[c])) and float(base_rb[c] if pd.notna(base_rb[c]) else 0) != float(scen_rb[c] if pd.notna(scen_rb[c]) else 0)}
        for c in num:
            row[c] = scen_rb[c]
        diag["changed_features"] = changed
        for side in ("home", "away"):
            row[f"{side}_qb_exp"] = scen_rb.get(f"{side}_qb_exp", row[f"{side}_qb_exp"].iloc[0])
    else:
        diag["changed_features"] = {}
    for it in items:
        if it["type"] == "injury":
            w = STATUS_W.get(it.get("status", "Out"), 1.0) * POS_W.get(it["position"], 0.2)
            sign = -1.0 if it["side"] == "home" else 1.0  # x_inj_prev = away burden - home burden
            before = float(row.x_inj_prev.iloc[0])
            row["x_inj_prev"] = before + sign * w
            diag["changed_features"]["x_inj_prev"] = (before, float(row.x_inj_prev.iloc[0]))
    row["game_id"] = gid + SC
    F2 = pd.concat([F, row], ignore_index=True)
    d = E.D.make(F2, games)
    hps = {}
    for k in R.MODELS:
        if k.startswith("v2:") and k != "v2:10_ensemble":
            t = R.load(k)
            hps[k[3:]] = t[t.season == season].hp.iloc[0]
    prog(0.2, "constructing engines")
    fits = _fits(d, games, season, hps)
    lock = pd.Timestamp(F[F.game_id == gid].lock_utc.iloc[0]).tz_convert(None)
    end = (d.F.kickoff_utc + E.END).dt.tz_convert(None).to_numpy()
    ok = ~np.isnan(d.margin) & ~np.isnan(d.line) & (d.F.season >= E.FIRST_TRAIN).to_numpy()
    tr = np.flatnonzero(ok & (end <= np.datetime64(lock)))
    ib = int(np.flatnonzero((d.F.game_id == gid).to_numpy())[0])
    isc = int(np.flatnonzero((d.F.game_id == gid + SC).to_numpy())[0])
    line = float(d.line[ib])
    rows, members = [], {}
    for i, (name, fit) in enumerate(fits.items()):
        prog(0.25 + 0.7 * i / len(fits), f"re-fitting {name}")
        pred = fit(tr)
        mu, sd = pred(np.array([ib, isc]))
        stored = R.load(f"v2:{name}").set_index("game_id").loc[gid]
        b = float(stored.cal_b)
        pc = cond_platt(mu, sd, [line, line], [b, b])
        pp = push_prob(mu, sd, [line, line])
        members[name] = (pc, b)
        rows.append({"engine": name, "stored_mu": float(stored.mu), "stored_p_home": float(stored.p_home),
                     "base_mu": float(mu[0]), "scen_mu": float(mu[1]), "base_sd": float(sd[0]), "scen_sd": float(sd[1]),
                     "base_p_home": float((1 - pp[0]) * pc[0]), "scen_p_home": float((1 - pp[1]) * pc[1]),
                     "base_p_push": float(pp[0]), "scen_p_push": float(pp[1])})
    wts = R.ensemble_weights().set_index("season").loc[season]
    logit = np.zeros(2)
    for name, (pc, _) in members.items():
        pcc = np.clip(pc, 1e-4, 1 - 1e-4)
        logit += float(wts.get(f"w[{name}]", 0.0)) * np.log(pcc / (1 - pcc))
    pe = 1 / (1 + np.exp(-logit))
    es = R.load("v2:10_ensemble").set_index("game_id").loc[gid]
    epp = push_prob([es.mu, es.mu], [es.sd, es.sd], [line, line])
    rows.append({"engine": "10_ensemble", "stored_mu": float(es.mu), "stored_p_home": float(es.p_home),
                 "base_p_home": float((1 - epp[0]) * pe[0]), "scen_p_home": float((1 - epp[1]) * pe[1]),
                 "base_mu": float("nan"), "scen_mu": float("nan")})
    prog(1.0, "done")
    return {"game_id": gid, "items": items, "line": line, "rows": rows, "diagnostics": diag,
            "note": "p_home = unconditional P(home covers) at the market line. Ensemble re-combines the re-fitted "
                    "members' probabilities with that season's stacking weights (its mu/SD are not re-fitted)."}


def qb_options(team: str, season: int) -> list[dict]:
    """QBs who have taken dropbacks for `team` in this or last season, plus the current depth chart."""
    q = pd.read_parquet(paths.PROCESSED / "v2" / "qb_game_v2.parquet")
    q = q[(q.team == team) & q.season.isin([season, season - 1])]
    from nfl_pickem.app.verify import _names
    names = _names(season)
    agg = q.groupby("qb_id").db.sum().sort_values(ascending=False)
    return [{"qb_id": k, "name": names.get(k, k), "dropbacks": int(v)} for k, v in agg.items() if v >= 5]
