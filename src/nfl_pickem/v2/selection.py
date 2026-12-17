"""Generalised pick selection: any number of distinct games, with locks, rejections, forced sides.

`evaluate.top_picks` (five per week) is the special case `select_picks(board, n=5)` and is kept as a thin
wrapper so every historical number is reproduced exactly.

Ranking rule (unchanged from V2): score = |P(home covers) - P(away covers)| for the engine's favoured side;
ties are broken by game_id. When a side is forced, that side's own edge P(side wins) - P(side loses) is
used as its score (it can be negative: the engine disagrees with you).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class SelectionSpec:
    n: int | None = 5                        # None = every eligible game
    locked: list[str] = field(default_factory=list)      # game_ids kept regardless of rank (count toward n)
    rejected: list[str] = field(default_factory=list)    # game_ids never selected (replacements fill in)
    forced_side: dict[str, str] = field(default_factory=dict)  # game_id -> 'home' | 'away'
    exclude_started: bool = True
    min_edge: float | None = None            # abstain from games whose edge is below this (P(win)-P(loss))


def side_columns(b: pd.DataFrame, forced: dict[str, str] | None = None) -> pd.DataFrame:
    """Adds pick_side, p_win, p_loss, edge (= P(win) - P(loss)) for the engine's side or a forced side."""
    b = b.copy()
    engine_side = np.where(b.p_home >= b.p_away, "home", "away")
    forced = forced or {}
    side = np.array([forced.get(g, s) for g, s in zip(b.game_id, engine_side)], dtype=object)
    b["engine_side"] = engine_side
    b["pick_side"] = side
    b["forced"] = [g in forced and forced[g] != s for g, s in zip(b.game_id, engine_side)]
    home = side == "home"
    b["p_win"] = np.where(home, b.p_home, b.p_away)
    b["p_loss"] = np.where(home, b.p_away, b.p_home)
    b["edge"] = b.p_win - b.p_loss
    return b


def select_picks(board: pd.DataFrame, spec: SelectionSpec | None = None, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """One week's board (one row per game, columns game_id, p_home, p_away, p_push[, kickoff_utc, cm]).
    Returns the selected rows with rank, status ('locked' | 'model'), pick_side, p_win, edge and result."""
    spec = spec or SelectionSpec()
    b = side_columns(board.dropna(subset=["p_home", "p_away"]), spec.forced_side)
    if spec.exclude_started and now is not None and "kickoff_utc" in b:
        started = pd.to_datetime(b.kickoff_utc, utc=True) <= now
        b = b[~started | b.game_id.isin(spec.locked)]
    b = b[~b.game_id.isin(spec.rejected)]
    locked = b[b.game_id.isin(spec.locked)].assign(status="locked")
    pool = b[~b.game_id.isin(spec.locked)]
    if spec.min_edge is not None:
        pool = pool[pool.edge >= spec.min_edge]
    pool = pool.sort_values(["edge", "game_id"], ascending=[False, True]).assign(status="model")
    n = len(b) if spec.n is None else spec.n
    k = max(n - len(locked), 0)
    out = pd.concat([locked.sort_values(["edge", "game_id"], ascending=[False, True]), pool.head(k)])
    out = out.sort_values(["edge", "game_id"], ascending=[False, True]).reset_index(drop=True)
    out["rank"] = np.arange(1, len(out) + 1)
    return _grade(out)


def _grade(out: pd.DataFrame) -> pd.DataFrame:
    if "cm" in out:
        m = np.where(out.pick_side == "home", out.cm, -out.cm).astype(float)
        out["pick_cover_margin"] = m
        out["result"] = np.where(np.isnan(m), "", np.where(m > 0, "W", np.where(m < 0, "L", "P")))
    return out


def select_all_weeks(c: pd.DataFrame, n: int | None = 5, min_edge: float | None = None) -> pd.DataFrame:
    """Historical selection for every (season, week) in c with the same rule as `select_picks`
    (no locks, rejections or forced sides). Vectorised; identical to looping select_picks per week."""
    b = c.dropna(subset=["conf", "line"]).dropna(subset=["p_home", "p_away"])
    if b.empty:
        return c.head(0)
    b = side_columns(b)
    if min_edge is not None:
        b = b[b.edge >= min_edge]
    b = b.assign(status="model").sort_values(["season", "week", "edge", "game_id"],
                                              ascending=[True, True, False, True], kind="mergesort")
    rank = b.groupby(["season", "week"], sort=False).cumcount().to_numpy() + 1
    b["rank"] = rank
    if n is not None:
        b = b[b["rank"] <= n]
    return _grade(b.reset_index(drop=True))


def _select_all_weeks_loop(c: pd.DataFrame, n: int | None = 5, min_edge: float | None = None) -> pd.DataFrame:
    """Reference implementation (per-week loop), kept for the equivalence test."""
    parts = []
    for (s, w), d in c.dropna(subset=["conf", "line"]).groupby(["season", "week"], sort=True):
        parts.append(select_picks(d, SelectionSpec(n=n, min_edge=min_edge, exclude_started=False)))
    return pd.concat(parts, ignore_index=True) if parts else c.head(0)
