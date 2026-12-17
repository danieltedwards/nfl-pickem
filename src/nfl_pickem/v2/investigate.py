"""Statistical investigations requested in the GRIDIRON OS assignment.

Every study uses the stored out-of-sample predictions (no re-fitting on outcomes) and reports the
development period (2016-2024) separately from validation (2025, 2026 W1-14). Studies that SELECT a
rule (thresholds, specialists) choose it on an earlier block and report it on a later block only.
Results are written to artifacts/app/studies/<study>.json.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from nfl_pickem import paths
from nfl_pickem.v2 import registry as R
from nfl_pickem.v2.selection import select_all_weeks

OUT = paths.ARTIFACTS / "app" / "studies"
DEV = list(range(2016, 2025))
VALID = [2025, 2026]
CONTEST_WEEKS = (1, 14)
V2_MODELS = [m for m in R.MODELS if m.startswith("v2:")]


def _rec(p: pd.DataFrame) -> dict:
    W, L, P = int((p.result == "W").sum()), int((p.result == "L").sum()), int((p.result == "P").sum())
    pv = float(binomtest(W, W + L, 0.5, alternative="greater").pvalue) if W + L else float("nan")
    return {"W": W, "L": L, "P": P, "n": W + L + P, "pct": W / (W + L) if W + L else float("nan"),
            "p_one_sided": pv, "record": f"{W}-{L}-{P}"}


def _period(t: pd.DataFrame, per: str, weeks=CONTEST_WEEKS) -> pd.DataFrame:
    t = t[t.week.between(*weeks)]
    if per == "development":
        return t[t.season.isin(DEV)]
    if per == "validation":
        return t[t.season.isin(VALID) & ((t.season < 2026) | (t.week <= 14))]
    if per == "all":
        return t[t.season.isin(DEV + VALID) & ((t.season < 2026) | (t.week <= 14))]
    raise ValueError(per)


def _graded(t: pd.DataFrame) -> pd.DataFrame:
    return t[t.cm.notna()]


# ----------------------------------------------------------------------------- 1. selection counts

def selection_counts(model: str = "v2:10_ensemble", weeks=CONTEST_WEEKS, progress=None) -> dict:
    t = _graded(R.load(model))
    maxn = int(t[t.week.between(*weeks)].groupby(["season", "week"]).size().max())
    rows = []
    for n in range(1, maxn + 1):
        if progress:
            progress(n / maxn, f"n={n}")
        for per in ("development", "validation"):
            p = select_all_weeks(_period(t, per, weeks), n=n)
            perfect = int(p.groupby(["season", "week"]).result.apply(lambda r: (r == "W").sum() == n and len(r) == n).sum())
            rows.append({"n": n, "period": per, **_rec(p), "perfect_weeks": perfect})
    return {"model": model, "weeks": list(weeks), "rows": rows,
            "note": "n = number of distinct games picked each week (top-n by the model's edge). Weeks with fewer "
                    "than n games contribute all their games."}


# ----------------------------------------------------------------------------- 2. per-rank performance

def rank_performance(models=None, weeks=CONTEST_WEEKS, progress=None) -> dict:
    models = models or V2_MODELS + ["v1:champion"]
    rows = []
    for i, m in enumerate(models):
        if progress:
            progress(i / len(models), m)
        t = _graded(R.load(m))
        for per in ("development", "validation"):
            p = select_all_weeks(_period(t, per, weeks), n=None)
            for k, d in p.groupby("rank"):
                if k <= 16:
                    rows.append({"model": m, "period": per, "rank": int(k), **_rec(d)})
    return {"rows": rows, "weeks": list(weeks),
            "note": "Each rank evaluated on its own (rank 1 = the model's single strongest game that week)."}


# ----------------------------------------------------------------------------- 3. market model ranks 1-2

def _ranks(t, ranks, weeks=CONTEST_WEEKS):
    p = select_all_weeks(t[t.week.between(*weeks)], n=max(ranks))
    return p[p["rank"].isin(ranks)]


def market_rank12(progress=None, n_null: int = 2000, seed: int = 0) -> dict:
    """Is the market-adjusted engine's 178-122-8 on ranks 1-2 (2016-2026 W1-14) real?"""
    m = "v2:09_market_adjusted_margin"
    t = _graded(R.load(m))
    out = {"claim": "Market-adjusted engine, ranks 1-2, 2016-2026 Weeks 1-14", "sections": []}
    allp = _ranks(_period(t, "all"), [1, 2])
    out["reproduced"] = _rec(allp)
    by_season = [{"season": int(s), **_rec(d)} for s, d in allp.groupby("season")]
    out["by_season"] = by_season
    out["seasons_above_50"] = int(sum(r["pct"] > 0.5 for r in by_season))
    for per in ("development", "validation"):
        out["sections"].append({"test": f"{per} period", **_rec(_ranks(_period(t, per), [1, 2]))})
    # (a) seasons never examined for this pattern: 2014-2015 out-of-sample predictions of the same engine
    oos = []
    for hp in ("alpha300_shrink0.5",):
        o = pd.read_parquet(R.V2_OUT / "oos" / f"oos_09_market_adjusted_margin__{hp}.parquet")
        oos.append(o[o.season.isin([2014, 2015])])
    early = _graded(pd.concat(oos))
    out["sections"].append({"test": "untouched seasons 2014-2015 (same engine, hyper-parameter chosen most often)",
                            **_rec(_ranks(early, [1, 2]))})
    # (b) robustness: a different regularisation strength (never selected) on 2016-2026. The shrink setting only
    # rescales predictions, so it cannot change the ranking and is not an independent check.
    o = _graded(pd.read_parquet(R.V2_OUT / "oos" / "oos_09_market_adjusted_margin__alpha3000_shrink0.5.parquet"))
    out["sections"].append({"test": "alternative regularisation alpha=3000 (not selected), 2016-2026",
                            **_rec(_ranks(_period(o, "all"), [1, 2]))})
    # (c) early-line experiment (2016-2020, graded at the earlier snapshot line)
    f = R.V2_OUT / "early_line_picks.csv"
    if f.exists():
        e = pd.read_csv(f)
        e = e[(e.engine == "9 Market-adjusted margin") & e["rank"].isin([1, 2])]
        out["sections"].append({"test": "early-week line snapshot 2016-2020 (different line, same engine family)", **_rec(e)})
    # (d) multiple comparisons: how often does SOME engine x rank-window look this good by chance?
    windows = [[1], [2], [3], [4], [5], [1, 2], [1, 2, 3], [2, 3], [1, 2, 3, 4], [4, 5], [3, 4, 5]]
    obs_best, cells = [], []
    for mm in V2_MODELS:
        tt = _graded(R.load(mm))
        p = select_all_weeks(_period(tt, "all"), n=5)
        p = p[p.result.isin(["W", "L"])]
        for w in windows:
            d = p[p["rank"].isin(w)]
            cells.append(len(d))
            obs_best.append(2 * ((d.result == "W").mean() - 0.5) * np.sqrt(len(d)))
    rng = np.random.default_rng(seed)
    null_max = np.array([max(2 * ((rng.random(n) < 0.5).mean() - 0.5) * np.sqrt(n) for n in cells) for _ in range(n_null)])
    obs = out["reproduced"]
    obs_z = 2 * (obs["pct"] - 0.5) * np.sqrt(obs["W"] + obs["L"])  # z vs a fair coin
    out["multiple_comparisons"] = {
        "searched_cells": len(cells), "observed_z": float(obs_z), "best_z_any_cell": float(max(obs_best)),
        "p_value_corrected": float((null_max >= obs_z).mean()),
        "note": "Null = every pick a fair coin, independent across cells (conservative: the cells overlap, so the "
                "true correction is somewhat smaller). Corrected p = chance that the best of all searched "
                "engine x rank-window cells reaches the observed z by luck."}
    out["verdict"] = _verdict_rank12(out)
    return out


def _verdict_rank12(o) -> str:
    ut = next(s for s in o["sections"] if s["test"].startswith("untouched"))
    val = next(s for s in o["sections"] if s["test"] == "validation period")
    mc = o["multiple_comparisons"]["p_value_corrected"]
    parts = [f"Reproduced: {o['reproduced']['record']} ({o['reproduced']['pct']:.1%})."]
    parts.append(f"Untouched 2014-2015: {ut['record']} ({ut['pct']:.1%}).")
    parts.append(f"Validation 2025-26: {val['record']} ({val['pct']:.1%}).")
    parts.append(f"Corrected for searching {o['multiple_comparisons']['searched_cells']} engine x rank cells, p = {mc:.3f}.")
    ok = ut["pct"] > 0.55 and val["pct"] > 0.55 and mc < 0.05
    parts.append("Survives independent checks." if ok else
                 "Does NOT clearly survive: treat the 178-122-8 as partly a selection effect until the prospective record confirms it.")
    return " ".join(parts)


# ----------------------------------------------------------------------------- 4. splits

def _context() -> pd.DataFrame:
    g = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet").set_index("game_id")
    F = pd.read_parquet(paths.PROCESSED / "v2" / "features_v2.parquet").set_index("game_id")
    c = pd.DataFrame(index=g.index)
    c["roof_kind"] = g.roof_kind.fillna("unknown")
    c["div_game"] = g.div_game.fillna(0).astype(int).map({1: "divisional", 0: "non-divisional"})
    c["home_qb_change"] = F.home_qb_change.reindex(c.index)
    c["away_qb_change"] = F.away_qb_change.reindex(c.index)
    pf = paths.PROCESSED / "v2" / "playoff_odds.parquet"
    if pf.exists():
        po = pd.read_parquet(pf).set_index("game_id")
        c = c.join(po[["home_status", "away_status"]], how="left")
    return c


def _phase(w):
    return "W1-4" if w <= 4 else "W5-8" if w <= 8 else "W9-13" if w <= 13 else "W14-18"


def splits(model: str = "v2:10_ensemble", n: int = 5, progress=None) -> dict:
    t = _graded(R.load(model))
    ctx = _context()
    rows = []
    for per in ("development", "validation"):
        p = select_all_weeks(_period(t, per, (1, 18)), n=n).join(ctx, on="game_id")
        p["phase"] = p.week.map(_phase)
        home = p.pick_side == "home"
        p["picked_qb"] = np.where(home, p.home_qb_change, p.away_qb_change)
        p["opp_qb"] = np.where(home, p.away_qb_change, p.home_qb_change)
        p["qb_availability"] = np.select([p.picked_qb == 1, p.opp_qb == 1], ["picked team QB change", "opponent QB change"],
                                         "both regular starters")
        p["role"] = np.where(np.where(home, -p.line, p.line) < 0, "favourite", np.where(np.where(home, -p.line, p.line) > 0, "underdog", "pick'em"))
        dims = ["roof_kind", "div_game", "phase", "qb_availability", "role"]
        if "home_status" in p:
            p["picked_playoff_status"] = np.where(home, p.home_status, p.away_status)
            p["opponent_playoff_status"] = np.where(home, p.away_status, p.home_status)
            dims += ["picked_playoff_status", "opponent_playoff_status"]
        for dim in dims:
            for v, d in p.groupby(dim):
                rows.append({"period": per, "dimension": dim, "value": str(v), **_rec(d)})
    return {"model": model, "n": n, "weeks": [1, 18], "rows": rows,
            "note": "Descriptive. Many cells are small; a cell's p-value is not corrected for the number of cells."}


# ----------------------------------------------------------------------------- 5. abstention thresholds

def thresholds(model: str = "v2:10_ensemble", n: int = 5, progress=None) -> dict:
    """Pick up to n games but only those with edge >= t. t is chosen on 2016-2021 and tested on 2022-2024
    and validation; every t is also reported for transparency."""
    t = _graded(R.load(model))
    grid = [0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.10, 0.12, 0.15]
    blocks = {"select 2016-2021": list(range(2016, 2022)), "test 2022-2024": [2022, 2023, 2024],
              "validation 2025-26": VALID}
    rows = []
    for th in grid:
        for b, ss in blocks.items():
            tt = t[t.season.isin(ss) & t.week.between(*CONTEST_WEEKS) & ((t.season < 2026) | (t.week <= 14))]
            p = select_all_weeks(tt, n=n, min_edge=th)
            weeks = tt.groupby(["season", "week"]).ngroups
            rows.append({"threshold": th, "block": b, **_rec(p), "picks_per_week": len(p) / max(weeks, 1)})
    df = pd.DataFrame(rows)
    sel = df[(df.block == "select 2016-2021") & (df.W + df.L >= 100)]
    best = float(sel.sort_values(["pct", "threshold"], ascending=[False, True]).threshold.iloc[0]) if len(sel) else 0.0
    return {"model": model, "n": n, "rows": rows, "chosen_threshold": best,
            "chosen_out_of_sample": df[(df.threshold == best) & (df.block != "select 2016-2021")].to_dict("records"),
            "note": "Threshold chosen on 2016-2021 only (minimum 100 graded picks); its later-block rows are the honest result."}


# ----------------------------------------------------------------------------- 6. specialist engines

SPECIALISTS = {
    "market ranks 1-2": ("v2:09_market_adjusted_margin", lambda p: p["rank"] <= 2),
    "regression ranks 1-2": ("v2:05_regularised_regression", lambda p: p["rank"] <= 2),
    "ensemble ranks 1-2": ("v2:10_ensemble", lambda p: p["rank"] <= 2),
    "ensemble underdogs": ("v2:10_ensemble", lambda p: _dog(p)),
    "ensemble favourites": ("v2:10_ensemble", lambda p: ~_dog(p)),
    "market underdogs": ("v2:09_market_adjusted_margin", lambda p: _dog(p)),
    "elo divisional": ("v2:03_elo", lambda p: p.div_game == "divisional"),
    "ensemble divisional": ("v2:10_ensemble", lambda p: p.div_game == "divisional"),
    "ensemble outdoor": ("v2:10_ensemble", lambda p: p.roof_kind == "outdoor"),
    "ensemble indoor/retractable": ("v2:10_ensemble", lambda p: p.roof_kind.isin(["indoor", "retractable"])),
    "rf late season W9+": ("v2:07_random_forest", lambda p: p.week >= 9),
    "gbdt early season W1-8": ("v2:06_gradient_boosting", lambda p: p.week <= 8),
}


def _dog(p):
    home = p.pick_side == "home"
    return np.where(home, -p.line, p.line) > 0


def specialists(progress=None) -> dict:
    """Each specialist = (engine, subset of its top-5 picks). Ranked on 2016-2020; the top 3 are then judged
    on 2021-2024 and on validation. All candidates are listed so nothing is hidden."""
    ctx = _context()
    rows = []
    blocks = {"select 2016-2020": list(range(2016, 2021)), "test 2021-2024": list(range(2021, 2025)), "validation 2025-26": VALID}
    for i, (name, (m, rule)) in enumerate(SPECIALISTS.items()):
        if progress:
            progress(i / len(SPECIALISTS), name)
        t = _graded(R.load(m))
        for b, ss in blocks.items():
            tt = t[t.season.isin(ss) & t.week.between(*CONTEST_WEEKS) & ((t.season < 2026) | (t.week <= 14))]
            p = select_all_weeks(tt, n=5).join(ctx, on="game_id")
            d = p[np.asarray(rule(p), bool)]
            rows.append({"specialist": name, "model": m, "block": b, **_rec(d)})
    df = pd.DataFrame(rows)
    sel = df[df.block == "select 2016-2020"].sort_values("pct", ascending=False)
    top = list(sel.specialist.head(3))
    later = df[df.specialist.isin(top) & (df.block != "select 2016-2020")]
    return {"rows": rows, "selected_on_2016_2020": top, "selected_later_blocks": later.to_dict("records"),
            "note": f"{len(SPECIALISTS)} specialist rules were defined before looking at results. Selection uses "
                    "2016-2020 only; 2021-2024 and 2025-26 are the honest test."}


def playoff_div_features(progress=None) -> dict:
    """Do the new playoff-scenario and divisional features improve out-of-sample prediction?
    Market-ridge engine (engine 9's selected setting) with and without the x3 features, walk-forward,
    per-season Brier on development seasons; also the playoff-odds calibration check."""
    from sklearn.linear_model import Ridge
    from nfl_pickem.v2 import engines as E, evaluate as V, playoffs as P
    from nfl_pickem.v2.run import attach, load
    po = P.load() if P.load() is not None else P.build()
    d, games = load()
    x3 = ["x3_leverage_diff", "x3_p_playoff_diff", "x3_elim_diff", "x3_div_rematch", "x3_div_first_margin"]
    d.F = d.F.merge(po[["game_id"] + x3], on="game_id", how="left")
    removed = set(json.loads((paths.ROOT / "configs" / "v2_feature_set.json").read_text())["removed_groups"])
    base = E.feature_cols(exclude=removed)
    res = {}
    for i, (name, cols) in enumerate((("baseline", base), ("+ playoff/div x3", base + x3))):
        fit = E.linear_engine(d, cols, "cover", lambda: Ridge(alpha=300.0), shrink=0.5)
        sub = (lambda f, m: progress((i + f) / 2, m)) if progress else None
        c = V.calibrate(attach(d, E.walk_forward(d, fit, E.OOS_SEASONS, progress=sub)))
        res[name] = V.brier_by_season(c)
    df = pd.DataFrame(res)
    df["delta"] = df["+ playoff/div x3"] - df["baseline"]
    dev = df.loc[[s for s in DEV if s in df.index]]
    t = float(dev.delta.mean() / (dev.delta.std(ddof=1) / np.sqrt(len(dev)))) if len(dev) > 2 else float("nan")
    cal = P.calibration_check()
    return {"by_season": [{"season": int(s), **{k: float(v) for k, v in r.items()}} for s, r in df.iterrows()],
            "dev_mean_delta": float(dev.delta.mean()), "dev_t": t, "dev_seasons_improved": int((dev.delta < 0).sum()),
            "adopt": bool(dev.delta.mean() < 0 and (dev.delta < 0).sum() >= 6 and t < -2),
            "playoff_odds_calibration": cal.round(4).to_dict("records"),
            "note": "Negative delta = the new features lowered (improved) Brier. Adoption rule set in advance: mean improvement, "
                    ">=6 of 9 development seasons improved and t < -2. Playoff odds calibration: Brier of the as-of-lock "
                    "playoff probability against actual qualification, by week."}


STUDIES = {
    "selection_counts": ("Selection counts 1..all games", selection_counts),
    "rank_performance": ("Performance of each prediction rank", rank_performance),
    "market_rank12": ("Validate market model ranks 1-2 (178-122-8)", market_rank12),
    "splits": ("Stadium / divisional / phase / playoff / QB splits", splits),
    "thresholds": ("Confidence thresholds with abstention", thresholds),
    "specialists": ("Specialist engines, independently validated", specialists),
    "playoff_div_features": ("New playoff-scenario + divisional features: do they help?", playoff_div_features),
}


def run_study(name: str, args: dict | None = None, progress=None) -> dict:
    fn = STUDIES[name][1]
    res = fn(progress=progress, **(args or {}))
    res = json.loads(json.dumps(res, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    res["study"], res["created_utc"] = name, pd.Timestamp.now(tz="UTC").isoformat()
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = "__" + "_".join(f"{v}" for v in (args or {}).values()) if args else ""
    (OUT / f"{name}{suffix.replace(':', '-')}.json").write_text(json.dumps(res, indent=1))
    return res


def load_study(name: str) -> dict | None:
    f = OUT / f"{name}.json"
    return json.loads(f.read_text()) if f.exists() else None
