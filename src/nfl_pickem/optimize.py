"""Parameter search (handoff §8).

nested(): for each outer season S, search using ONLY seasons < S (inner objective on their
Weeks 1-14), freeze the champion, then evaluate S once -> honest held-out record.

insample_target_fit(): separately labelled search directly on the target season's outcomes,
with a best-of-N random-selection null to quantify selection bias. Never presented as a
deployable historical result.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict

import numpy as np
import optuna
import pandas as pd

from nfl_pickem.backtest import engine
from nfl_pickem.backtest.metrics import summary, weekly_table
from nfl_pickem.models.groups import ALL_GROUPS, GROUPS, ORIGINAL_WEIGHTS, group_features
from nfl_pickem.models.weighted import WeightedConfig

optuna.logging.set_verbosity(optuna.logging.WARNING)
import warnings
warnings.filterwarnings("ignore", category=FutureWarning)
SPARSITY = 0.25  # suggested weights below this are set to zero


# ----------------------------------------------------------------------------- weighted family

def cfg_from_params(p: dict) -> WeightedConfig:
    weights, signs = {}, {}
    for g in ALL_GROUPS:
        w = p.get(f"w_{g}", 0.0)
        weights[g] = w if w >= SPARSITY else 0.0
        if p.get("signed") == "signed":
            signs[g] = float(p.get(f"s_{g}", 1))
    if sum(weights.values()) == 0:
        weights["off_def_matchup"] = 1.0
    return WeightedConfig(weights=weights, speed=p["speed"], residualize=p["residualize"], signs=signs,
                          name="weighted_search")


def original_params() -> dict:
    mx = max(ORIGINAL_WEIGHTS.values())
    p = {"speed": "m", "residualize": False, "signed": "fixed"}
    for g in ALL_GROUPS:
        # scale to [0,1]; the smallest original weight (2/10) must survive sparsity -> map to [0.3, 1]
        p[f"w_{g}"] = 0.3 + 0.7 * (ORIGINAL_WEIGHTS[g] - 2) / (mx - 2) if g in ORIGINAL_WEIGHTS else 0.0
    return p


def weighted_search(cache: engine.SignalCache, fe: engine.FastEval, n_trials: int, seed: int,
                    label: str) -> tuple[pd.DataFrame, WeightedConfig]:
    def objective(trial: optuna.Trial):
        p = {"speed": trial.suggest_categorical("speed", ["f", "m", "s"]),
             "residualize": trial.suggest_categorical("residualize", [False, True]),
             "signed": trial.suggest_categorical("signed", ["fixed", "signed"])}
        for g in ALL_GROUPS:
            p[f"w_{g}"] = trial.suggest_float(f"w_{g}", 0.0, 1.0)
            if p["signed"] == "signed":
                p[f"s_{g}"] = trial.suggest_categorical(f"s_{g}", [1, -1])
        r = fe.score(cache.index(cfg_from_params(p)))
        for k, v in r.items():
            trial.set_user_attr(k, v)
        return r["objective"]

    sampler = optuna.samplers.TPESampler(seed=seed, n_startup_trials=min(300, n_trials // 4), multivariate=True)
    study = optuna.create_study(direction="maximize", sampler=sampler)
    study.enqueue_trial(original_params())
    study.optimize(objective, n_trials=n_trials)
    rows = []
    for t in study.trials:
        rows.append({"label": label, "family": "weighted", "trial": t.number, "value": t.value,
                     **{f"ua_{k}": v for k, v in t.user_attrs.items()},
                     "params": json.dumps(t.params, sort_keys=True)})
    best = cfg_from_params(study.best_trial.params)
    return pd.DataFrame(rows), best


# ----------------------------------------------------------------------------- regression families

def feature_set(name: str) -> list[str]:
    if name.startswith("all_"):
        k = name[-1]
        cols = []
        for g in ALL_GROUPS:
            cols += group_features(g, k)
        return sorted(set(cols)) + ["x_abs_spread"]
    if name == "core":
        cols = []
        for g in ["off_def_matchup", "special_teams", "qb_perf", "qb_avail", "rest_travel", "home_away_ats",
                  "market_favorite", "pass_matchup", "rush_matchup"]:
            cols += group_features(g, "s")
        return sorted(set(cols))
    raise ValueError(name)


def regression_configs(seed: int = 0) -> list[dict]:
    cfgs = []
    for fs in ["all_m", "all_s", "core"]:
        for a in [10.0, 100.0, 1000.0, 10000.0]:
            cfgs.append({"family": "ridge", "alpha": a, "fs": fs})
        for c in [1e-3, 1e-2, 1e-1]:
            cfgs.append({"family": "logistic", "C": c, "fs": fs})
    for fs in ["all_s", "core"]:
        for depth in [2, 3]:
            for lr in [0.03, 0.1]:
                cfgs.append({"family": "hgb", "depth": depth, "lr": lr, "iters": 150, "fs": fs})
    return cfgs


def make_model(cfg: dict):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import LogisticRegression, Ridge
    if cfg["family"] == "ridge":
        return lambda: Ridge(alpha=cfg["alpha"])
    if cfg["family"] == "logistic":
        return lambda: LogisticRegression(C=cfg["C"], max_iter=2000)
    if cfg["family"] == "hgb":
        return lambda: HistGradientBoostingRegressor(max_depth=cfg["depth"], learning_rate=cfg["lr"],
                                                     max_iter=cfg["iters"], min_samples_leaf=60,
                                                     l2_regularization=1.0, random_state=0)
    raise ValueError(cfg)


def run_regression(data: engine.Data, cfg: dict, seasons: list[int], weeks=(1, 14)):
    target = "binary" if cfg["family"] == "logistic" else "margin"
    refit = "season" if cfg["family"] == "hgb" else "weekly"
    return engine.walkforward_regression(data, feature_set(cfg["fs"]), make_model(cfg), seasons, weeks,
                                         target=target, refit=refit)


def picks_objective(picks: pd.DataFrame) -> dict:
    from nfl_pickem.backtest.metrics import objective
    wt = weekly_table(picks)
    s = summary(picks)
    return {"objective": objective(wt), "W": s["W"], "L": s["L"], "P": s["P"], "perfect": s["perfect_weeks"],
            "weeks": s["weeks"]}


def regression_search(data: engine.Data, inner: list[int], label: str) -> tuple[pd.DataFrame, dict]:
    rows = []
    best, best_v = None, -1e9
    for i, cfg in enumerate(regression_configs()):
        picks, _ = run_regression(data, cfg, inner)
        r = picks_objective(picks)
        rows.append({"label": label, "family": cfg["family"], "trial": i, "value": r["objective"],
                     **{f"ua_{k}": v for k, v in r.items()}, "params": json.dumps(cfg, sort_keys=True)})
        if r["objective"] > best_v:
            best, best_v = cfg, r["objective"]
    return pd.DataFrame(rows), best


# ----------------------------------------------------------------------------- nested protocol

def nested(data: engine.Data, cache: engine.SignalCache, outer: list[int], n_trials: int, seed: int,
           first_inner: int = 2016, weeks=(1, 14), log=print) -> dict:
    all_trials, folds, honest_picks = [], [], []
    for S in outer:
        t0 = time.time()
        inner = list(range(first_inner, S))
        fe = engine.FastEval(data, inner, weeks)
        wt, wbest = weighted_search(cache, fe, n_trials, seed + S, f"outer_{S}")
        rt, rbest = regression_search(data, inner, f"outer_{S}")
        all_trials += [wt, rt]
        w_inner = wt.value.max()
        r_inner = rt.value.max()
        # Champion = best inner objective across families (decided before looking at S)
        if w_inner >= r_inner:
            champ = {"family": "weighted", "config": asdict(wbest)}
            picks, board = engine.run_weighted(data, cache, wbest, [S], weeks)
        else:
            champ = {"family": rbest["family"], "config": rbest}
            picks, board = run_regression(data, rbest, [S], weeks)
        # Also record each family's own best (diagnostic, not used for selection)
        wp, _ = engine.run_weighted(data, cache, wbest, [S], weeks)
        rp, _ = run_regression(data, rbest, [S], weeks)
        s_ = summary(picks)
        folds.append({"outer_season": S, "inner_seasons": f"{inner[0]}-{inner[-1]}", "champion_family": champ["family"],
                      "inner_obj_weighted": w_inner, "inner_obj_regression": r_inner,
                      "W": s_["W"], "L": s_["L"], "P": s_["P"], "perfect": s_["perfect_weeks"],
                      "weighted_best_outer": f"{summary(wp)['W']}-{summary(wp)['L']}-{summary(wp)['P']}",
                      "regression_best_outer": f"{summary(rp)['W']}-{summary(rp)['L']}-{summary(rp)['P']}",
                      "champion": json.dumps(champ, default=str), "seconds": round(time.time() - t0, 1)})
        honest_picks.append(picks.assign(outer_fold=S, model=champ["family"]))
        log(f"outer {S}: champion={champ['family']} -> {s_['W']}-{s_['L']}-{s_['P']} perfect={s_['perfect_weeks']} "
            f"(inner obj w={w_inner:.3f} r={r_inner:.3f}, {time.time() - t0:.0f}s)")
    return {"trials": pd.concat(all_trials, ignore_index=True), "folds": pd.DataFrame(folds),
            "picks": pd.concat(honest_picks, ignore_index=True)}


def insample_target_fit(data: engine.Data, cache: engine.SignalCache, season: int, n_trials: int, seed: int,
                        weeks=(1, 14), null_sims: int = 5000) -> dict:
    """IN-SAMPLE exploration: optimise directly on the target season's outcomes."""
    fe = engine.FastEval(data, [season], weeks)
    trials, best = weighted_search(cache, fe, n_trials, seed, f"insample_{season}")
    picks, board = engine.run_weighted(data, cache, best, [season], weeks)
    # Best-of-N null: N random five-pick strategies on the same weeks (no information at all)
    wins, perf = engine.random_distribution(data, [season], weeks, sims=null_sims, seed=seed)
    # How the in-sample-fitted config does on other seasons (generalisation check)
    others = [s for s in range(2016, 2026)]
    op, _ = engine.run_weighted(data, cache, best, others, weeks)
    return {"trials": trials, "best": best, "picks": picks, "board": board, "null_wins": wins, "null_perfect": perf,
            "other_seasons": op}
