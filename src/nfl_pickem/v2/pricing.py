"""Genuine re-pricing of any engine's prediction at a different (e.g. CBS contest) spread.

An engine's projected home margin `mu` and predictive SD `sd` do not depend on the line you grade at
(except through the market features, which use the consensus line available at the lock). What changes
is the cover probability. Each engine's probability is recomputed with exactly its own link:

* V2 engines 1-9 ("platt"): P(home covers | no push) = sigmoid(b_S * (mu - L) / max(sd, 1)), where b_S is
  that engine's forward-chained calibration slope for season S (fit on seasons [2014, S) of the
  hyper-parameter it used). Recovered here by re-running the same fit; verified to reproduce stored
  probabilities at the original line.
* V2 ensemble ("stack"): logit P = sum_i w_{i,S} * logit P_i(L) over member engines, each re-priced at L.
* V1 models ("normal"): normal approximation with the model's residual SD.

Push probability (integer lines only): P(-0.5 < margin - L < 0.5) under N(mu, sd).
Unconditional probabilities: P(win) = (1 - P(push)) * P(cover | no push).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

from nfl_pickem.v2 import evaluate as V


def push_prob(mu, sd, line):
    mu, sd, line = (np.asarray(x, float) for x in (mu, sd, line))
    ecm = mu - line
    integer = np.isclose(line % 1, 0)
    return np.where(integer, norm.cdf((0.5 - ecm) / sd) - norm.cdf((-0.5 - ecm) / sd), 0.0)


def platt_slopes(oos: pd.DataFrame) -> dict[int, float]:
    """Reproduce evaluate.calibrate's per-season slope for one candidate's out-of-sample predictions."""
    o = oos.copy()
    o["z"] = (o.mu - o.line) / o.sd.clip(lower=1.0)
    o["cm"] = o.margin - o.line
    out = {}
    for s in sorted(o.season.unique()):
        tr = o[(o.season < s) & (o.season >= V.FIRST_CAL) & o.cm.notna() & (o.cm != 0)]
        out[int(s)] = 1.0 if len(tr) < 150 else V._platt_fit(tr.z.to_numpy(), (tr.cm > 0).to_numpy(float))[1]
    return out


def cond_platt(mu, sd, line, b):
    z = (np.asarray(mu, float) - np.asarray(line, float)) / np.clip(np.asarray(sd, float), 1.0, None)
    return 1 / (1 + np.exp(-np.asarray(b, float) * z))


def price(t: pd.DataFrame, line, members: dict[str, pd.DataFrame] | None = None,
          weights: pd.DataFrame | None = None) -> pd.DataFrame:
    """t: standard prediction rows (mu, sd, link, cal_b, season, game_id). line: scalar or array (home
    'spread_line' convention: positive = home favoured by that many). Returns p_home, p_away, p_push, ecm."""
    t = t.copy()
    L = np.broadcast_to(np.asarray(line, float), (len(t),)).copy()
    pp = push_prob(t.mu, t.sd, L)
    link = t.link.iloc[0] if len(t) else "platt"
    if link == "platt":
        pc = cond_platt(t.mu, t.sd, L, t.cal_b)
    elif link == "normal":
        ecm = t.mu.to_numpy() - L
        integer = np.isclose(L % 1, 0)
        ph = np.where(integer, 1 - norm.cdf(0.5, ecm, t.sd), 1 - norm.cdf(0.0, ecm, t.sd))
        pa = np.where(integer, norm.cdf(-0.5, ecm, t.sd), norm.cdf(0.0, ecm, t.sd))
        t["p_home"], t["p_away"], t["p_push"], t["ecm"] = ph, pa, 1 - ph - pa, ecm
        t["conf"] = (t.p_home - t.p_away).abs()
        return t
    elif link == "stack":
        logit = np.zeros(len(t))
        for name, m in (members or {}).items():
            mm = m.set_index("game_id").reindex(t.game_id)
            pm = np.clip(cond_platt(mm.mu, mm.sd, L, mm.cal_b), 1e-4, 1 - 1e-4)
            w = t.season.map(weights.set_index("season")[f"w[{name}]"]).to_numpy(float)
            logit += np.nan_to_num(w) * np.log(pm / (1 - pm))
        pc = 1 / (1 + np.exp(-logit))
    else:
        raise ValueError(link)
    t["p_home"], t["p_away"], t["p_push"] = (1 - pp) * pc, (1 - pp) * (1 - pc), pp
    t["ecm"] = t.mu.to_numpy() - L
    t["conf"] = (t.p_home - t.p_away).abs()
    return t


def contest_line_to_spread_line(home_spread_contest: float) -> float:
    """Contest sites quote the home team's spread (home -3.5 = favoured). spread_line = -home_spread."""
    return -float(home_spread_contest)
