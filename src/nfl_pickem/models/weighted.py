"""Transparent weighted factor model (handoff §7B).

Each feature is robust-scaled with training-only median/IQR, squashed to [-1, 1] with tanh,
optionally residualised on the market spread (training-only slope), averaged within its
factor group and combined with non-negative group weights (optionally signed). The weighted
index lies in [-1, 1]; the display score is 50 + 50*index. A training-only linear calibration
maps the index to an expected home cover margin in points.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from nfl_pickem.models.groups import group_features


@dataclass
class Scaler:
    med: pd.Series
    iqr: pd.Series
    beta: pd.Series  # slope of feature on spread (for residualisation)

    @classmethod
    def fit(cls, X: pd.DataFrame, spread: pd.Series) -> "Scaler":
        med = X.median()
        iqr = (X.quantile(0.75) - X.quantile(0.25)).replace(0, np.nan)
        iqr = iqr.fillna(X.std().replace(0, 1.0)).fillna(1.0)
        s = spread.fillna(0)
        sv = ((s - s.mean()) ** 2).sum()
        beta = ((X.fillna(med) - X.fillna(med).mean()).mul(s - s.mean(), axis=0).sum() / sv) if sv > 0 else X.iloc[0] * 0
        return cls(med, iqr, beta)

    def signals(self, X: pd.DataFrame, spread: pd.Series, residualize: bool) -> pd.DataFrame:
        Z = X.fillna(self.med)
        if residualize:
            Z = Z - np.outer(spread.fillna(0) - 0.0, self.beta.reindex(Z.columns).to_numpy())
        Z = (Z - self.med) / (self.iqr / 1.349)
        return np.tanh(Z / 2.0)


@dataclass
class WeightedConfig:
    weights: dict
    speed: str = "m"
    residualize: bool = False
    signs: dict = field(default_factory=dict)
    late_info: bool = False
    name: str = "weighted"

    def columns(self) -> list[str]:
        cols = []
        for g, w in self.weights.items():
            if w > 0:
                cols += group_features(g, self.speed, self.late_info)
        return sorted(set(cols))


def group_signals(S: pd.DataFrame, cfg: WeightedConfig) -> pd.DataFrame:
    out = {}
    for g, w in cfg.weights.items():
        if w <= 0:
            continue
        cols = group_features(g, cfg.speed, cfg.late_info)
        out[g] = S[cols].mean(axis=1) * cfg.signs.get(g, 1.0)
    return pd.DataFrame(out, index=S.index)


def index_from_groups(G: pd.DataFrame, weights: dict) -> pd.Series:
    w = pd.Series({g: weights[g] for g in G.columns}, dtype=float)
    tot = w.sum()
    return (G * w).sum(axis=1) / (tot if tot > 0 else 1.0)


def calibrate_slope(index: np.ndarray, home_cover_margin: np.ndarray) -> tuple[float, float]:
    """OLS of cover margin on index (through origin); also residual SD."""
    m = ~np.isnan(index) & ~np.isnan(home_cover_margin)
    x, y = index[m], home_cover_margin[m]
    slope = float((x * y).sum() / max((x * x).sum(), 1e-9))
    sd = float(np.std(y - slope * x)) if len(y) > 10 else 13.5
    return slope, sd
