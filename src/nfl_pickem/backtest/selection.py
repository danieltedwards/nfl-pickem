"""Side choice, cover probabilities and five-pick selection (handoff §7E)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

SIGMA_DEFAULT = 13.5


def p_cover_from_margin(exp_home_cover_margin, sigma=SIGMA_DEFAULT, line_is_integer=None):
    """Return (p_home_cover, p_push, p_away_cover) for expected home cover margin vs the line.

    Discrete approximation: the margin is integer, so for an integer line a push occupies
    the interval (-0.5, 0.5) of the continuous approximation.
    """
    mu = np.asarray(exp_home_cover_margin, float)
    if line_is_integer is None:
        line_is_integer = np.zeros_like(mu, dtype=bool)
    integer = np.asarray(line_is_integer, bool)
    p_home = np.where(integer, 1 - norm.cdf(0.5, mu, sigma), 1 - norm.cdf(0.0, mu, sigma))
    p_away = np.where(integer, norm.cdf(-0.5, mu, sigma), norm.cdf(0.0, mu, sigma))
    p_push = 1 - p_home - p_away
    return p_home, p_push, p_away


def select_week(board: pd.DataFrame, n: int = 5, conf_col: str = "confidence") -> pd.DataFrame:
    """board: one row per game with columns game_id, pick_side ('home'/'away'), confidence.

    Returns the top-n distinct games (deterministic tie-break by game_id)."""
    b = board.dropna(subset=[conf_col]).sort_values([conf_col, "game_id"], ascending=[False, True])
    b = b.drop_duplicates("game_id")
    return b.head(n).assign(rank=lambda d: np.arange(1, len(d) + 1))


def grade_pick(pick_side: str, home_cover_margin: float) -> str:
    if pd.isna(home_cover_margin):
        return ""
    m = home_cover_margin if pick_side == "home" else -home_cover_margin
    return "W" if m > 0 else "L" if m < 0 else "P"
