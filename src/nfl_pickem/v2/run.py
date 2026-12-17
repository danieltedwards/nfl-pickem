"""V2 orchestration: ablation -> frozen feature set -> 10 engines -> nested selection -> ensemble."""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import week_locks
from nfl_pickem.v2 import elo as elo_mod
from nfl_pickem.v2 import engines as E
from nfl_pickem.v2 import evaluate as V
from nfl_pickem.v2.stats import V2

OUT = paths.ARTIFACTS / "v2"
DEV = list(range(2016, 2025))
VALID = [2025, 2026]
ABLATION_SEASONS = list(range(2019, 2025))


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load(line_col: str = "spread_line", seasons=None) -> tuple[E.D, pd.DataFrame]:
    F = pd.read_parquet(V2 / "features_v2.parquet")
    g = pd.read_parquet(V2 / "games.parquet")
    F["home_ind"] = 1 - F.neutral
    if seasons is not None:
        F = F[F.season.isin(seasons)]
    if line_col != "spread_line":
        F = F[F[line_col].notna()]
    return E.D.make(F, g, line_col), g


def attach(d: E.D, oos: pd.DataFrame) -> pd.DataFrame:
    key = pd.DataFrame({"game_id": d.F.game_id, "line": d.line, "margin": d.margin})
    return oos.merge(key, on="game_id", how="left")


def run_cal(d, fit, seasons=E.OOS_SEASONS, refit_weeks=None):
    return V.calibrate(attach(d, E.walk_forward(d, fit, seasons, refit_weeks=refit_weeks)))


# ----------------------------------------------------------------------------- weighted engines

def weighted_optimised(d: E.D, groups: dict, trials: int = 1000, seed: int = 11, seasons=E.OOS_SEASONS):
    sig = E.SignalsV2(d, groups)
    F = d.F
    parts, wlog = [], []
    for S in seasons:
        inner = np.flatnonzero((F.season.between(max(2012, S - 8), S - 1)).to_numpy() & ~np.isnan(d.margin))
        if len(inner) < 400:
            w = {g: 1.0 for g in groups}  # no history to optimise on: equal weights
        else:
            w, _ = E.optimise_weights(sig, d, inner, F.season.to_numpy()[inner], trials, seed + S)
        idx = sig.index(w)
        parts.append(E.walk_forward(d, E.index_engine(d, idx), [S]))
        wlog.append({"season": S, **{f"w[{g}]": v for g, v in w.items()}})
    return V.calibrate(attach(d, pd.concat(parts, ignore_index=True))), pd.DataFrame(wlog)


# ----------------------------------------------------------------------------- ablation

def ablation(d: E.D) -> pd.DataFrame:
    from sklearn.linear_model import Ridge
    groups = [g for g in E.V2_GROUPS if g != "market"]
    seasons = list(range(2014, 2025))
    res = []

    def ridge_brier(excl):
        cols = E.feature_cols(exclude=excl)
        c = run_cal(d, E.linear_engine(d, cols, "cover", lambda: Ridge(alpha=1000.0)), seasons)
        return V.brier_by_season(c).reindex(ABLATION_SEASONS)

    def weighted_brier(excl):
        gs = {g: E.V2_GROUPS[g] for g in E.V2_GROUPS if g not in excl}
        c, _ = weighted_optimised(d, gs, trials=600, seed=5, seasons=seasons)
        return V.brier_by_season(c).reindex(ABLATION_SEASONS)

    base_r, base_w = ridge_brier(set()), weighted_brier(set())
    log(f"ablation baselines: ridge {base_r.mean():.5f} weighted {base_w.mean():.5f}")
    for g in groups:
        br, bw = ridge_brier({g}), weighted_brier({g})
        dr, dw = (br - base_r), (bw - base_w)  # negative = removing the group helped
        avg = (dr + dw) / 2
        res.append({"group": g, "ridge_delta_mean": dr.mean(), "weighted_delta_mean": dw.mean(),
                    "avg_delta_mean": avg.mean(), "seasons_improved_by_removal": int((avg < 0).sum()),
                    **{f"avg_delta_{s}": avg[s] for s in ABLATION_SEASONS}})
        log(f"ablation {g}: avg delta {avg.mean():+.5f}, removal helped in {(avg < 0).sum()}/6")
    t = pd.DataFrame(res)
    t["remove"] = (t.seasons_improved_by_removal >= 4) & (t.avg_delta_mean < 0)
    return t


# ----------------------------------------------------------------------------- engines

def elo_columns(d: E.D, games: pd.DataFrame, grid) -> list[str]:
    locks = week_locks(games)
    locks = locks[(locks.season_type == "REG") & locks.season.isin(d.F.season.unique())]
    cols = []
    for k, hfa, rv in grid:
        snaps = elo_mod.elo_snapshots(games, locks, k=k, hfa=hfa, revert=rv)
        name = f"elo_k{k:g}_h{hfa:g}_r{rv:g}"
        d.F[name] = [elo_mod.elo_spread(snaps[(r.season, r.week)], r.home_team, r.away_team, r.neutral, hfa)
                     for r in d.F[["season", "week", "home_team", "away_team", "neutral"]].itertuples()]
        cols.append(name)
    return cols


def run_engines(d: E.D, games: pd.DataFrame, removed: set, out: Path, quick: bool = False) -> dict:
    from sklearn.linear_model import ElasticNet, Ridge
    out.mkdir(parents=True, exist_ok=True)
    fs = E.feature_cols(exclude=removed)
    fs_nomkt = [c for c in fs if c not in E.V2_GROUPS["market"] and c != "x2_elo_edge"]
    engines: dict[str, dict] = {}
    t0 = time.time()

    def save(name, cands):
        engines[name] = cands
        for h, c in cands.items():
            c.to_parquet(out / f"oos_{name}__{h}.parquet", index=False)
        log(f"{name}: {len(cands)} config(s) done ({time.time() - t0:.0f}s)")

    save("01_original_weighted", {"v1_weights": run_cal(d, E.index_engine(d, E.original_index(d)))})
    gs = {g: E.V2_GROUPS[g] for g in E.V2_GROUPS if g not in removed}
    c, wlog = weighted_optimised(d, gs, trials=1000, seed=11)
    wlog.to_csv(out / "optimised_weights_by_season.csv", index=False)
    save("02_optimised_weighted", {"top2pct_mean": c})
    grid = [(16, 40, 0.33), (16, 55, 0.25), (24, 40, 0.25), (24, 55, 0.33), (20, 48, 0.33), (32, 48, 0.4)]
    ecols = elo_columns(d, games, grid)
    save("03_elo", {c_: run_cal(d, E.elo_engine(d, c_)) for c_ in ecols})
    oa = {}
    for sp in ("m", "s"):
        cols = [f"x2_sos_epa_{sp}", f"x2_sos_sr_{sp}", f"x2_sos_db_{sp}", f"x2_sos_rush_{sp}", f"x_st_{sp}", "home_ind"]
        for a in (1.0, 30.0):
            oa[f"speed{sp}_alpha{a:g}"] = run_cal(d, E.linear_engine(d, cols, "margin", lambda a=a: Ridge(alpha=a)))
    save("04_opp_adjusted_epa", oa)
    en = {}
    for a in (0.05, 0.2, 0.5):
        for l1 in (0.2, 0.7):
            en[f"a{a:g}_l1{l1:g}"] = run_cal(d, E.linear_engine(d, fs, "margin",
                                                                lambda a=a, l1=l1: ElasticNet(alpha=a, l1_ratio=l1, max_iter=5000)))
    save("05_regularised_regression", en)
    refit = {1, 5, 9, 13, 17}
    gb = {}
    for name, p in {"d2_lr05_i200": dict(max_depth=2, learning_rate=0.05, max_iter=200, min_samples_leaf=80),
                    "d3_lr03_i300": dict(max_depth=3, learning_rate=0.03, max_iter=300, min_samples_leaf=80)}.items():
        gb[name] = run_cal(d, E.tree_engine(d, fs, "gbdt", p), refit_weeks=refit)
    save("06_gradient_boosting", gb)
    rf = {}
    for leaf in (30, 80):
        rf[f"leaf{leaf}"] = run_cal(d, E.tree_engine(d, fs, "rf", {"min_samples_leaf": leaf}), refit_weeks=refit)
    save("07_random_forest", rf)
    save("08_bayesian_hierarchical", {f"decay{dc:g}": run_cal(d, E.bayes_engine(d, dc)) for dc in (0.97, 0.99)})
    ma = {}
    for a in (300.0, 3000.0):
        for sh in (0.5, 1.0):
            ma[f"alpha{a:g}_shrink{sh:g}"] = run_cal(d, E.linear_engine(d, fs, "cover", lambda a=a: Ridge(alpha=a), shrink=sh))
    save("09_market_adjusted_margin", ma)
    return engines


def nested_all(engines: dict, out: Path) -> tuple[dict, pd.DataFrame]:
    seasons = list(range(2016, 2027))
    chosen, logs = {}, []
    for name, cands in engines.items():
        c, lg = V.nested_select(cands, list(range(2015, 2027)))
        chosen[name] = c
        logs.append(lg.assign(engine=name)[["engine", "season", "selected"]])
    ens, wlog = V.stack(chosen, list(range(2016, 2027)))
    wlog.to_csv(out / "ensemble_weights_by_season.csv", index=False)
    chosen["10_ensemble"] = ens
    sel = pd.concat(logs, ignore_index=True)
    sel.to_csv(out / "nested_hp_selection.csv", index=False)
    for name, c in chosen.items():
        c[c.season.isin(seasons)].to_parquet(out / f"final_{name}.parquet", index=False)
    return {k: v[v.season.isin(seasons)] for k, v in chosen.items()}, sel


def early_line_experiment(games: pd.DataFrame, removed: set) -> tuple[pd.DataFrame, pd.DataFrame]:
    """2013-2020: the earlier sc_lines snapshot is the feature AND grading line. Reports closing-line
    value (CLV) of the top-5 picks: points the market moved toward the pick between snapshot and close."""
    from sklearn.linear_model import ElasticNet, Ridge
    d, _ = load("early_line")
    fs = E.feature_cols(exclude=removed)
    seasons = list(range(2015, 2021))
    runs = {
        "1 Original weighted": run_cal(d, E.index_engine(d, E.original_index(d)), seasons),
        "3 Elo": run_cal(d, E.elo_engine(d, "elo_spread"), seasons),
        "5 Regularised regression": run_cal(d, E.linear_engine(d, fs, "margin", lambda: ElasticNet(alpha=0.2, l1_ratio=0.2, max_iter=5000)), seasons),
        "9 Market-adjusted margin": run_cal(d, E.linear_engine(d, fs, "cover", lambda: Ridge(alpha=3000.0)), seasons),
    }
    close = d.F.set_index("game_id").spread_line
    rows, picks_all = [], []
    for name, c in runs.items():
        p = V.top_picks(c[c.season.between(2016, 2020) & c.week.between(1, 14)])
        move = p.game_id.map(close).to_numpy() - p.line.to_numpy()  # + = market moved toward home
        p["clv_points"] = np.where(p.pick_side == "home", move, -move)
        m = V.season_metrics(c[c.season.between(2016, 2020)])
        W, L, P = (p.result == "W").sum(), (p.result == "L").sum(), (p.result == "P").sum()
        rows.append({"engine": name, "top5_at_early_line": f"{W}-{L}-{P}", "acc": W / max(W + L, 1),
                     "brier_all_games": float((m.brier * m.games).sum() / m.games.sum()),
                     "mean_CLV_points": float(p.clv_points.mean()), "share_CLV_positive": float((p.clv_points > 0).mean()),
                     "share_CLV_negative": float((p.clv_points < 0).mean())})
        picks_all.append(p.assign(engine=name))
    return pd.DataFrame(rows), pd.concat(picks_all, ignore_index=True)


def run_all(early: bool = False) -> None:
    """Weekly/full refresh: frozen feature set -> 10 engines -> nested selection -> ensemble -> final_*.parquet.
    The ablation is NOT re-run (the feature set is frozen in configs/v2_feature_set.json)."""
    removed = set(json.loads((paths.ROOT / "configs" / "v2_feature_set.json").read_text())["removed_groups"])
    d, games = load()
    engines = run_engines(d, games, removed, OUT / "oos")
    nested_all(engines, OUT)
    if early:
        t, p = early_line_experiment(games, removed)
        t.to_csv(OUT / "early_line_experiment.csv", index=False)
        p.to_csv(OUT / "early_line_picks.csv", index=False)
