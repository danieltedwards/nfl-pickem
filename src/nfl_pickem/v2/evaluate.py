"""Forward-chained calibration, metrics, nested hyper-parameter selection, stacking and selection.

Everything for season S uses only seasons < S:
* calibration (Platt on z = (mu - line)/sd) fit on seasons [2014, S)
* hyper-parameter choice: lowest mean Brier on inner seasons [2015, S)
* ensemble weights: non-negative logistic stacking on seasons [2015, S) among models whose inner
  Brier beats 0.25 (coin)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

FIRST_CAL = 2014
FIRST_INNER = 2015


def _platt_fit(z, y):
    """Symmetric Platt scaling p = sigmoid(b*z), b in [0.02, 5]. No intercept, so calibration can
    shrink confidence toward 50% but can never flip every game to one side (a home/away bias the
    engine itself did not express). The floor keeps the engine's own ranking."""
    def nll(p):
        q = 1 / (1 + np.exp(-(p[0] * z)))
        q = np.clip(q, 1e-6, 1 - 1e-6)
        return -(y * np.log(q) + (1 - y) * np.log(1 - q)).sum()
    r = minimize(nll, [1.0], method="L-BFGS-B", bounds=[(0.02, 5)])
    return 0.0, float(r.x[0])


def calibrate(oos: pd.DataFrame) -> pd.DataFrame:
    """oos: game_id, season, week, mu, sd, line, margin. Adds ecm, z, p_home, p_push, p_away, conf."""
    o = oos.copy()
    o["ecm"] = o.mu - o.line  # expected home cover margin (points)
    o["z"] = o.ecm / o.sd.clip(lower=1.0)
    o["cm"] = o.margin - o.line
    integer = (o.line % 1 == 0)
    pp = np.where(integer, norm.cdf((0.5 - o.ecm) / o.sd) - norm.cdf((-0.5 - o.ecm) / o.sd), 0.0)
    pcond = np.full(len(o), np.nan)
    params = {}
    for s in sorted(o.season.unique()):
        tr = o[(o.season < s) & (o.season >= FIRST_CAL) & o.cm.notna() & (o.cm != 0)]
        m = (o.season == s).to_numpy()
        if len(tr) < 150:
            pcond[m] = norm.cdf(o.z[m])
            params[int(s)] = (0.0, 1.0)
            continue
        a, b = _platt_fit(tr.z.to_numpy(), (tr.cm > 0).to_numpy(float))
        params[int(s)] = (a, b)
        pcond[m] = 1 / (1 + np.exp(-(a + b * o.z[m])))
    o["p_home"] = (1 - pp) * pcond
    o["p_away"] = (1 - pp) * (1 - pcond)
    o["p_push"] = pp
    o["conf"] = (o.p_home - o.p_away).abs()
    o.attrs["platt"] = params
    return o


def season_metrics(c: pd.DataFrame, weeks_top=(1, 14), n=5) -> pd.DataFrame:
    """Per-season metrics on calibrated predictions."""
    rows = []
    for s, d in c.groupby("season"):
        done = d[d.cm.notna()]
        dec = done[done.cm != 0]
        y = (dec.cm > 0).astype(float)
        pc = dec.p_home / (dec.p_home + dec.p_away)
        brier = float(((pc - y) ** 2).mean()) if len(dec) else np.nan
        ll = float(-(y * np.log(pc.clip(1e-6)) + (1 - y) * np.log((1 - pc).clip(1e-6))).mean()) if len(dec) else np.nan
        side_home = dec.p_home >= dec.p_away
        acc_all = float(((side_home & (dec.cm > 0)) | (~side_home & (dec.cm < 0))).mean()) if len(dec) else np.nan
        mae = float((done.mu - done.margin).abs().mean())
        mae_mkt = float((done.line - done.margin).abs().mean())
        picks = top_picks(d[d.week.between(*weeks_top)], n)
        W, L, P = (picks.result == "W").sum(), (picks.result == "L").sum(), (picks.result == "P").sum()
        wk = picks.groupby("week").result.apply(lambda r: (r == "W").sum() == n)
        rows.append({"season": s, "games": len(dec), "brier": brier, "logloss": ll, "acc_all": acc_all,
                     "mae_proj_spread": mae, "mae_market": mae_mkt, "top5_W": int(W), "top5_L": int(L), "top5_P": int(P),
                     "perfect": int(wk.sum())})
    return pd.DataFrame(rows)


def top_picks(c: pd.DataFrame, n: int = 5) -> pd.DataFrame:
    """Five distinct games per week, ranked by P(win) - P(loss); tie-break by game_id."""
    c = c.dropna(subset=["conf", "line"])
    out = []
    for (s, w), d in c.groupby(["season", "week"], sort=True):
        t = d.sort_values(["conf", "game_id"], ascending=[False, True]).head(n).copy()
        t["rank"] = np.arange(1, len(t) + 1)
        out.append(t)
    if not out:
        return c.head(0).assign(rank=[], pick_side=[], result=[])
    p = pd.concat(out, ignore_index=True)
    p["pick_side"] = np.where(p.p_home >= p.p_away, "home", "away")
    m = np.where(p.pick_side == "home", p.cm, -p.cm)
    p["pick_cover_margin"] = m
    p["result"] = np.where(np.isnan(m), "", np.where(m > 0, "W", np.where(m < 0, "L", "P")))
    p["p_cover"] = np.where(p.pick_side == "home", p.p_home, p.p_away)
    return p


def brier_by_season(c: pd.DataFrame) -> pd.Series:
    dec = c[c.cm.notna() & (c.cm != 0)]
    pc = dec.p_home / (dec.p_home + dec.p_away)
    return ((pc - (dec.cm > 0)) ** 2).groupby(dec.season).mean()


def nested_select(cands: dict[str, pd.DataFrame], seasons: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """cands: hp_name -> calibrated predictions. For each season S choose the hp with the lowest mean
    inner Brier on [FIRST_INNER, S). Returns (combined predictions, selection log)."""
    briers = {h: brier_by_season(c) for h, c in cands.items()}
    parts, log = [], []
    hps = list(cands)
    for S in seasons:
        inner = [s for s in range(FIRST_INNER, S)]
        scores = {h: float(briers[h].reindex(inner).mean()) for h in hps}
        best = min(hps, key=lambda h: (scores[h] if not np.isnan(scores[h]) else 9, hps.index(h)))
        parts.append(cands[best][cands[best].season == S].assign(hp=best))
        log.append({"season": S, "selected": best, **{f"inner_brier[{h}]": v for h, v in scores.items()}})
    return pd.concat(parts, ignore_index=True), pd.DataFrame(log)


def stack(models: dict[str, pd.DataFrame], seasons: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ensemble of independently validated engines (non-negative logistic stacking, forward-chained)."""
    names = list(models)
    base = models[names[0]][["game_id", "season", "week", "line", "margin", "cm"]].copy()
    P, MU, SD = {}, {}, {}
    for nme, c in models.items():
        c = c.set_index("game_id").reindex(base.game_id)
        P[nme] = (c.p_home / (c.p_home + c.p_away)).clip(1e-4, 1 - 1e-4).to_numpy()
        MU[nme], SD[nme] = c.mu.to_numpy(), c.sd.to_numpy()
    L = np.column_stack([np.log(P[n] / (1 - P[n])) for n in names])
    briers = {n: brier_by_season(models[n]) for n in names}
    out, log = [], []
    for S in seasons:
        inner = list(range(FIRST_INNER, S))
        elig = [n for n in names if briers[n].reindex(inner).mean() < 0.25]
        m = (base.season == S).to_numpy()
        tr = (base.season.isin(inner) & base.cm.notna() & (base.cm != 0)).to_numpy()
        if not elig or tr.sum() < 200:
            w = np.zeros(len(names))
        else:
            ji = [names.index(n) for n in elig]
            X, y = L[tr][:, ji], (base.cm[tr] > 0).to_numpy(float)

            def nll(wv):
                q = 1 / (1 + np.exp(-(X @ wv)))
                q = np.clip(q, 1e-6, 1 - 1e-6)
                return -(y * np.log(q) + (1 - y) * np.log(1 - q)).mean()
            r = minimize(nll, np.full(len(ji), 1.0 / len(ji)), method="L-BFGS-B", bounds=[(0, 3)] * len(ji))
            w = np.zeros(len(names))
            w[ji] = r.x
        logit = L[m] @ w
        pcond = 1 / (1 + np.exp(-logit))
        wsum = w.sum()
        if wsum > 0:
            mu = sum(w[i] * MU[n][m] for i, n in enumerate(names)) / wsum
        else:
            mu = base.line.to_numpy()[m]
        mus = np.column_stack([MU[n][m] for n in names])
        sd = np.sqrt(np.nanmean(np.column_stack([SD[n][m] for n in names]) ** 2, axis=1) + np.nanvar(mus, axis=1))
        d = base[m].copy()
        d["mu"], d["sd"], d["ecm"] = mu, sd, mu - d.line
        integer = (d.line % 1 == 0)
        pp = np.where(integer, norm.cdf((0.5 - d.ecm) / d.sd) - norm.cdf((-0.5 - d.ecm) / d.sd), 0.0)
        d["p_home"], d["p_away"], d["p_push"] = (1 - pp) * pcond, (1 - pp) * (1 - pcond), pp
        d["conf"] = (d.p_home - d.p_away).abs()
        d["model_disagreement_sd"] = np.nanstd(mus, axis=1)
        out.append(d)
        log.append({"season": S, "eligible": ",".join(elig), **{f"w[{n}]": float(w[i]) for i, n in enumerate(names)}})
    return pd.concat(out, ignore_index=True), pd.DataFrame(log)
