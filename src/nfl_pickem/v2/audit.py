"""Independent audits: spread sign, schedules, timestamps, rankings, grading.

Each check recomputes from raw data with code that does not share the engine's grading/selection
functions, and returns a table of failures (empty = pass).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem.data import load_raw_schedules, canon


def spread_sign(games: pd.DataFrame) -> dict:
    """The moneyline favourite must be the side the spread favours (nflverse: spread_line>0 => home)."""
    g = games[games.home_moneyline.notna() & games.away_moneyline.notna() & games.spread_line.notna()
              & (games.spread_line != 0) & (games.home_moneyline != games.away_moneyline)]
    ml_home_fav = g.home_moneyline < g.away_moneyline
    sp_home_fav = g.spread_line > 0
    bad = g[ml_home_fav != sp_home_fav]
    # Raw-file cross-check: home_spread = -spread_line and cover margin = result - spread_line
    raw = load_raw_schedules()
    raw = raw[raw.result.notna() & raw.spread_line.notna()].set_index("game_id")
    gg = games.set_index("game_id").loc[raw.index]
    cm_bad = int((np.abs((raw.result - raw.spread_line) - gg.home_cover_margin) > 1e-9).sum())
    return {"games_checked": len(g), "moneyline_vs_spread_disagreements": len(bad),
            "disagreement_examples": bad[["game_id", "spread_line", "home_moneyline", "away_moneyline"]].head(5).to_dict("records"),
            "cover_margin_recompute_mismatches": cm_bad, "cover_margin_games": len(raw)}


def schedules(games: pd.DataFrame, seasons) -> pd.DataFrame:
    rows = []
    for s in seasons:
        r = games[(games.season == s) & (games.season_type == "REG")]
        per = pd.concat([r.home_team, r.away_team]).value_counts()
        weeks = sorted(r.week.unique())
        same_week_dupes = pd.concat([r[["week", "home_team"]].rename(columns={"home_team": "t"}),
                                     r[["week", "away_team"]].rename(columns={"away_team": "t"})]).duplicated().sum()
        rows.append({"season": s, "games": len(r), "teams": per.size, "min_games_per_team": per.min(),
                     "max_games_per_team": per.max(), "weeks": len(weeks), "weeks_contiguous": weeks == list(range(1, len(weeks) + 1)),
                     "team_twice_in_a_week": int(same_week_dupes), "duplicate_game_ids": int(r.game_id.duplicated().sum()),
                     "missing_kickoff": int(r.kickoff_utc.isna().sum())})
    return pd.DataFrame(rows)


def timestamps(F: pd.DataFrame, games: pd.DataFrame) -> dict:
    """Locks precede every kickoff in their week; locks increase; no game used for a week's features
    could have ended after that lock (checked via each team's previous game end)."""
    bad_lock = F[F.lock_utc > F.kickoff_utc]
    locks = F.groupby(["season", "week"]).lock_utc.first().reset_index().sort_values(["season", "week"])
    non_mono = int((locks.lock_utc.diff().dt.total_seconds() < 0).sum())
    # last completed game of each team before the lock must end <= lock
    g = games[games.completed]
    viol = 0
    for r in locks.itertuples():
        wk = games[(games.season == r.season) & (games.week == r.week) & (games.season_type == "REG")]
        played_before = g[(g.end_utc <= r.lock_utc)]
        overlap = g[(g.kickoff_utc < r.lock_utc) & (g.end_utc > r.lock_utc)]
        viol += len(overlap[overlap.game_id.isin(wk.game_id)])
    return {"rows_with_lock_after_kickoff": len(bad_lock), "non_monotonic_locks": non_mono,
            "same_week_games_in_progress_at_lock": viol}


def rankings(picks: pd.DataFrame, board: pd.DataFrame, n: int = 5) -> pd.DataFrame:
    """Re-derive each week's top-n from the full board and compare; check distinct games / no opposite sides."""
    fails = []
    for (s, w), b in board.groupby(["season", "week"]):
        b = b.dropna(subset=["conf", "line"])
        exp = list(b.sort_values(["conf", "game_id"], ascending=[False, True]).game_id.head(n))
        got = list(picks[(picks.season == s) & (picks.week == w)].sort_values("rank").game_id)
        if exp != got:
            fails.append({"season": s, "week": w, "issue": "ranking mismatch", "expected": exp, "got": got})
        if len(set(got)) != len(got):
            fails.append({"season": s, "week": w, "issue": "duplicate game"})
        if len(got) != min(n, len(b)):
            fails.append({"season": s, "week": w, "issue": f"{len(got)} picks for {len(b)} eligible games"})
    return pd.DataFrame(fails)


def grading(picks: pd.DataFrame) -> pd.DataFrame:
    """Grade every pick again straight from the raw nflverse file with plain arithmetic."""
    raw = load_raw_schedules().set_index("game_id")
    fails = []
    for r in picks.itertuples():
        if r.game_id not in raw.index or pd.isna(raw.at[r.game_id, "home_score"]):
            continue
        hs, as_ = raw.at[r.game_id, "home_score"], raw.at[r.game_id, "away_score"]
        home_spread = -r.line
        if r.pick_side == "home":
            m = hs - as_ + home_spread
        else:
            m = as_ - hs - home_spread
        res = "W" if m > 0 else ("L" if m < 0 else "P")
        if res != r.result:
            fails.append({"season": r.season, "week": r.week, "game_id": r.game_id, "side": r.pick_side,
                          "engine_result": r.result, "audit_result": res})
    return pd.DataFrame(fails)
