"""ATS grading.

Convention (handoff §5): a side's spread is negative when it is favored.
cover_margin = side_points - opponent_points + side_spread; >0 win, <0 loss, ==0 push.
nflverse `spread_line` is the HOME team's expected margin (positive = home favored), so
home_spread = -spread_line.
"""
from __future__ import annotations

import numpy as np


def cover_margin(side_points, opp_points, side_spread):
    return np.asarray(side_points, float) - np.asarray(opp_points, float) + np.asarray(side_spread, float)


def grade(margin) -> np.ndarray:
    """Return array of 'W', 'L', 'P' (or '' for missing)."""
    m = np.asarray(margin, float)
    out = np.where(m > 0, "W", np.where(m < 0, "L", "P")).astype(object)
    out[np.isnan(m)] = ""
    return out


def grade_one(side_points: float, opp_points: float, side_spread: float) -> str:
    return str(grade([cover_margin(side_points, opp_points, side_spread)])[0])


def home_spread_from_nflverse(spread_line):
    return -np.asarray(spread_line, float)


def summarize(results) -> dict:
    r = list(results)
    w, l, p = r.count("W"), r.count("L"), r.count("P")
    dec = w + l
    return {"W": w, "L": l, "P": p, "picks": len(r), "acc_decided": (w / dec) if dec else float("nan"),
            "win_share_all": (w / len(r)) if r else float("nan")}
