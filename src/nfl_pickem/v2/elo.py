"""Elo ratings (FiveThirtyEight-style margin-of-victory Elo), snapshotted at each weekly lock.

Ratings at a lock include ONLY games whose end time is <= the lock. Between seasons ratings
revert toward 1505 by `revert`. 25 Elo points ~= 1 point of spread.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

ELO_PER_POINT = 25.0


def elo_snapshots(games: pd.DataFrame, locks: pd.DataFrame, k: float = 20.0, hfa: float = 48.0,
                  revert: float = 1 / 3, start_season: int = 1999) -> dict:
    """Return {(season, week): {team: rating}} at each lock (REG weeks in `locks`)."""
    g = games[games.completed & (games.season >= start_season)].sort_values("end_utc")
    ends = g.end_utc.to_numpy()
    lk = locks.sort_values("lock_utc")
    R: dict[str, float] = {}
    cur_season = None
    out = {}
    i = 0
    rows = list(g[["season", "home_team", "away_team", "home_margin", "neutral"]].itertuples(index=False))

    def season_turn(s):
        for t in R:
            R[t] = R[t] * (1 - revert) + 1505 * revert

    for L in lk.itertuples():
        lock = L.lock_utc.to_datetime64() if hasattr(L.lock_utc, "to_datetime64") else L.lock_utc
        while i < len(rows) and ends[i] <= L.lock_utc:
            s, h, a, m, neu = rows[i]
            if cur_season is not None and s != cur_season:
                season_turn(s)
            cur_season = s
            rh, ra = R.get(h, 1505.0), R.get(a, 1505.0)
            diff = rh - ra + (0 if neu else hfa)
            exp_h = 1 / (1 + 10 ** (-diff / 400))
            res = 1.0 if m > 0 else 0.0 if m < 0 else 0.5
            mult = math.log(abs(m) + 1) * 2.2 / ((diff if m > 0 else -diff) * 0.001 + 2.2)
            delta = k * mult * (res - exp_h)
            R[h], R[a] = rh + delta, ra - delta
            i += 1
        if cur_season is not None and L.season != cur_season:
            # lock in a new season before any of its games finished: apply reversion on a copy
            snap = {t: v * (1 - revert) + 1505 * revert for t, v in R.items()}
        else:
            snap = dict(R)
        out[(L.season, L.week)] = snap
    return out


def elo_spread(snap: dict, home: str, away: str, neutral: int, hfa: float) -> float:
    """Projected home margin in points."""
    return (snap.get(home, 1505.0) - snap.get(away, 1505.0) + (0 if neutral else hfa)) / ELO_PER_POINT
