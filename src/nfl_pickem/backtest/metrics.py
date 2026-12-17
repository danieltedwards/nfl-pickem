"""Record keeping and uncertainty: Wilson interval, exact binomial tails, bootstrap."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import binom


def wilson(w: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def binom_tail(k: int, n: int, p: float = 0.5) -> float:
    """P(X >= k) for X ~ Binomial(n, p)."""
    return float(binom.sf(k - 1, n, p))


def weekly_table(picks: pd.DataFrame) -> pd.DataFrame:
    """picks: rows with season, week, result in W/L/P."""
    t = picks.groupby(["season", "week"]).result.agg(
        W=lambda r: (r == "W").sum(), L=lambda r: (r == "L").sum(), P=lambda r: (r == "P").sum()).reset_index()
    t["perfect"] = (t.W == 5) & (t.L == 0) & (t.P == 0)
    return t


def summary(picks: pd.DataFrame) -> dict:
    wt = weekly_table(picks)
    W, L, P = int(wt.W.sum()), int(wt.L.sum()), int(wt.P.sum())
    n = W + L
    lo, hi = wilson(W, n)
    return {"W": W, "L": L, "P": P, "picks": W + L + P, "weeks": len(wt),
            "acc_decided": W / n if n else float("nan"), "wilson_lo": lo, "wilson_hi": hi,
            "p_value_vs_coin": binom_tail(W, n) if n else float("nan"),
            "perfect_weeks": int(wt.perfect.sum()), "four_one_weeks": int(((wt.W == 4) & (wt.L == 1)).sum()),
            "mean_wins_week": float(wt.W.mean()) if len(wt) else float("nan")}


def week_block_bootstrap(picks: pd.DataFrame, n_boot: int = 5000, seed: int = 0) -> tuple[float, float]:
    wt = weekly_table(picks)
    rng = np.random.default_rng(seed)
    W, D = wt.W.to_numpy(), (wt.W + wt.L).to_numpy()
    idx = rng.integers(0, len(wt), size=(n_boot, len(wt)))
    acc = W[idx].sum(1) / np.maximum(D[idx].sum(1), 1)
    return float(np.quantile(acc, 0.025)), float(np.quantile(acc, 0.975))


def objective(wt: pd.DataFrame) -> float:
    """Pre-declared optimisation objective (docs/EVALUATION_PLAN.md)."""
    if wt.empty:
        return -1e9
    per_season = wt.groupby("season").W.mean()
    sd = float(per_season.std(ddof=0)) if len(per_season) > 1 else 0.0
    return float(wt.W.mean() - 0.25 * sd + 0.05 * wt.perfect.mean())
