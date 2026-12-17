"""V2 comparative report."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from nfl_pickem.backtest.metrics import binom_tail, wilson
from nfl_pickem.report import _md
from nfl_pickem.v2 import evaluate as V
from nfl_pickem.v2.run import DEV, OUT, VALID

NAMES = {"01_original_weighted": "1 Original weighted (V1 weights)", "02_optimised_weighted": "2 Optimised weighted (V2)",
         "03_elo": "3 Elo", "04_opp_adjusted_epa": "4 Opponent-adjusted EPA", "05_regularised_regression": "5 Regularised regression",
         "06_gradient_boosting": "6 Gradient-boosted trees", "07_random_forest": "7 Random forest",
         "08_bayesian_hierarchical": "8 Bayesian hierarchical", "09_market_adjusted_margin": "9 Market-adjusted margin",
         "10_ensemble": "10 Ensemble"}


def _rec(p):
    W, L, P = (p.result == "W").sum(), (p.result == "L").sum(), (p.result == "P").sum()
    return int(W), int(L), int(P)


def _recs(p):
    W, L, P = _rec(p)
    return f"{W}-{L}-{P}"


def _acc(p):
    W, L, _ = _rec(p)
    return W / (W + L) if W + L else np.nan


def engine_table(chosen: dict, seasons: list[int], label: str) -> pd.DataFrame:
    rows = []
    for name, c in chosen.items():
        d = c[c.season.isin(seasons)]
        picks = V.top_picks(d[d.week.between(1, 14)])
        m = V.season_metrics(d)
        W, L, P = _rec(picks)
        perf = picks.groupby(["season", "week"]).result.apply(lambda r: (r == "W").sum() == 5).sum()
        lo, hi = wilson(W, W + L)
        per_season_acc = picks.groupby("season").apply(_acc, include_groups=False)
        rows.append({"engine": NAMES[name], "period": label, "top5": f"{W}-{L}-{P}", "top5_acc": W / max(W + L, 1),
                     "wilson95": f"{lo:.3f}-{hi:.3f}", "p_vs_coin": binom_tail(W, W + L), "perfect_wks": int(perf),
                     "wins_per_70": 70 * W / max(len(picks), 1), "season_acc_sd": float(per_season_acc.std()) if len(per_season_acc) > 1 else np.nan,
                     "all_games_acc": float((m.acc_all * m.games).sum() / m.games.sum()),
                     "brier": float((m.brier * m.games).sum() / m.games.sum()), "logloss": float((m.logloss * m.games).sum() / m.games.sum()),
                     "mae_proj_spread": float(m.mae_proj_spread.mean()), "mae_market": float(m.mae_market.mean())})
    return pd.DataFrame(rows)


def season_grid(chosen: dict, seasons) -> pd.DataFrame:
    rows = []
    for name, c in chosen.items():
        r = {"engine": NAMES[name]}
        for s in seasons:
            p = V.top_picks(c[(c.season == s) & c.week.between(1, 14)])
            perf = p.groupby("week").result.apply(lambda x: (x == "W").sum() == 5).sum()
            r[str(s)] = f"{_recs(p)} ({perf})"
        rows.append(r)
    return pd.DataFrame(rows)


def breakdowns(chosen: dict, games: pd.DataFrame, seasons) -> dict:
    g = games.set_index("game_id")
    all_p = []
    for name, c in chosen.items():
        p = V.top_picks(c[c.season.isin(seasons) & c.week.between(1, 14)]).assign(engine=NAMES[name])
        all_p.append(p)
    P = pd.concat(all_p, ignore_index=True)
    P["pick_spread"] = np.where(P.pick_side == "home", -P.line, P.line)
    P["location"] = np.where(g.loc[P.game_id, "neutral"].to_numpy() == 1, "neutral", P.pick_side)
    P["role"] = np.where(P.pick_spread < 0, "favourite", np.where(P.pick_spread > 0, "underdog", "pick'em"))
    P["spread_size"] = pd.cut(P.pick_spread.abs(), [-0.1, 3, 6.5, 9.5, 40], labels=["0-3", "3.5-6.5", "7-9.5", "10+"]).astype(str)
    P["roof"] = g.loc[P.game_id, "roof_kind"].to_numpy()
    t = g.loc[P.game_id, "temp"].to_numpy(float)
    wd = g.loc[P.game_id, "wind"].to_numpy(float)
    P["observed_temp"] = np.where(P.roof != "outdoor", "indoor/roof", np.where(np.isnan(t), "outdoor, unrecorded",
                                  np.where(t <= 32, "<=32F", np.where(t <= 40, "33-40F", np.where(t <= 50, "41-50F", ">50F")))))
    P["observed_wind"] = np.where(P.roof != "outdoor", "indoor/roof", np.where(np.isnan(wd), "outdoor, unrecorded",
                                  np.where(wd < 10, "<10 mph", np.where(wd < 20, "10-19 mph", ">=20 mph"))))
    P["week_block"] = pd.cut(P.week, [0, 4, 8, 11, 14], labels=["W1-4", "W5-8", "W9-11", "W12-14"]).astype(str)
    out = {}
    for col in ["week_block", "spread_size", "location", "role", "roof", "observed_temp", "observed_wind", "rank"]:
        tab = P.groupby(["engine", col]).apply(lambda d: f"{_recs(d)} ({_acc(d):.0%})", include_groups=False).unstack(col)
        out[col] = tab.reset_index()
    return out, P


def reliability(c: pd.DataFrame) -> pd.DataFrame:
    d = c[c.cm.notna() & (c.cm != 0)].copy()
    d["p"] = d.p_home / (d.p_home + d.p_away)
    d["p_side"] = np.maximum(d.p, 1 - d.p)
    d["won"] = np.where(d.p >= 0.5, d.cm > 0, d.cm < 0)
    d["bin"] = pd.cut(d.p_side, [0.5, 0.51, 0.52, 0.53, 0.55, 0.6, 1.0], include_lowest=True).astype(str)
    return d.groupby("bin").agg(games=("won", "size"), mean_pred=("p_side", "mean"), observed=("won", "mean")).reset_index()


def write(chosen: dict, games: pd.DataFrame, extras: dict) -> str:
    dev = engine_table(chosen, DEV, "dev 2016-2024")
    v25 = engine_table(chosen, [2025], "valid 2025")
    v26 = engine_table(chosen, [2026], "valid 2026")
    allp = engine_table(chosen, DEV + VALID, "all 2016-2026")
    tbl = pd.concat([dev, v25, v26, allp], ignore_index=True)
    tbl.to_csv(OUT / "engine_comparison.csv", index=False)
    grid = season_grid(chosen, DEV + VALID)
    grid.to_csv(OUT / "engine_by_season.csv", index=False)
    bd, P = breakdowns(chosen, games, DEV + VALID)
    P.to_csv(OUT / "all_engine_picks_2016_2026.csv", index=False)
    ens = chosen["10_ensemble"]
    rel = reliability(ens[ens.season.isin(DEV + VALID)])
    # uncertainty usefulness: ensemble accuracy by disagreement tercile (all games)
    e = ens[ens.season.isin(DEV + VALID) & ens.cm.notna() & (ens.cm != 0)].copy()
    e["won"] = np.where(e.p_home >= e.p_away, e.cm > 0, e.cm < 0)
    e["disagreement"] = pd.qcut(e.model_disagreement_sd, 3, labels=["low", "mid", "high"]).astype(str)
    unc = e.groupby("disagreement").agg(games=("won", "size"), acc=("won", "mean"), mean_sd=("sd", "mean")).reset_index()
    best_dev = dev.sort_values("brier").iloc[0]
    ens_dev = dev[dev.engine == NAMES["10_ensemble"]].iloc[0]
    L = [f"# NFL Pick'em Engine V2.0 — comparative report", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Protocol: `docs/V2_EVALUATION_PLAN.md` (incl. amendments). "
         "Every number below comes from walk-forward predictions made with data available before each weekly lock; "
         "hyper-parameters, calibration and ensemble weights for season S were chosen from seasons before S.", "",
         "## Bottom line", "",
         f"* Best development-period Brier: **{best_dev.engine}** ({best_dev.brier:.5f}; coin = 0.25000). Ensemble: {ens_dev.brier:.5f}.",
         f"* Ensemble top-5 record — development 2016–2024: **{ens_dev.top5}** ({ens_dev.top5_acc:.1%}); "
         f"validation 2025: **{v25[v25.engine == NAMES['10_ensemble']].iloc[0].top5}**; validation 2026: "
         f"**{v26[v26.engine == NAMES['10_ensemble']].iloc[0].top5}**.",
         f"* Live-rule check: ensemble development Brier {'IS' if ens_dev.brier < 0.25 else 'is NOT'} below 0.25.",
         "* No engine reaches the 46/70 target on average. Engine-seasons that reached 46+ in Weeks 1–14 are listed below. "
         "With 11 seasons × 10 engines = 110 engine-seasons, a few 46+ seasons are expected by chance (P(≥46/70) = "
         f"{binom_tail(46, 70):.4f} each).", "",
         "## Engine comparison", "", _md(tbl.drop(columns=["p_vs_coin"]).assign(p_vs_coin=tbl.p_vs_coin.round(3)), ".4f"), "",
         "`wins_per_70` = average wins per 70 picks. `perfect_wks` = 5–0 weeks. MAE columns compare each engine's projected spread "
         "with the market's (lower is better; the market is the benchmark to beat).", "",
         "## Top-5 record by season (Weeks 1–14; perfect weeks in brackets)", "", _md(grid), ""]
    hits = []
    for name, c in chosen.items():
        for s in DEV + VALID:
            p = V.top_picks(c[(c.season == s) & c.week.between(1, 14)])
            W, L_, P_ = _rec(p)
            perf = p.groupby("week").result.apply(lambda x: (x == "W").sum() == 5).sum()
            if W >= 46 or perf >= 2:
                hits.append({"engine": NAMES[name], "season": s, "record": f"{W}-{L_}-{P_}", "perfect": int(perf),
                             "46+": W >= 46, "period": "validation" if s in VALID else "development"})
    L += ["### Engine-seasons reaching 46+ wins or ≥2 perfect weeks", "", _md(pd.DataFrame(hits)) if hits else "None.", ""]
    for k, title in [("week_block", "week of season"), ("spread_size", "spread size (picked side)"), ("location", "home/away"),
                     ("role", "favourite/underdog"), ("roof", "roof"), ("observed_temp", "observed kickoff temperature (descriptive only)"),
                     ("observed_wind", "observed wind (descriptive only)"), ("rank", "pick rank")]:
        L += [f"## Top-5 picks by {title}, 2016–2026", "", _md(bd[k]), ""]
    L += ["## Calibration (ensemble, all games 2016–2026)", "", _md(rel), "",
          "## Does the uncertainty estimate mean anything? (ensemble, all games, by engine-disagreement tercile)", "", _md(unc), ""]
    for k, v in extras.items():
        L += [f"## {k}", "", v if isinstance(v, str) else _md(v), ""]
    text = "\n".join(L)
    (OUT / "V2_COMPARATIVE_REPORT.md").write_text(text)
    return str(OUT / "V2_COMPARATIVE_REPORT.md")
