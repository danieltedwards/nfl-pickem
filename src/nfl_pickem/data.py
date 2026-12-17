"""Canonical game and team-game tables built from nflverse schedules.

games: one row per game (home/away perspective), with kickoff/end times in UTC and the
       ATS conventions from grading.py.
team_games: two rows per game (team perspective), the basis for every as-of feature.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from nfl_pickem import paths, venues
from nfl_pickem.ingest.sources import latest_cached

ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
GAME_DURATION = pd.Timedelta(hours=4)  # results treated as available 4h after kickoff
DIVISIONS = {
    "AFC East": ["BUF", "MIA", "NE", "NYJ"], "AFC North": ["BAL", "CIN", "CLE", "PIT"],
    "AFC South": ["HOU", "IND", "JAX", "TEN"], "AFC West": ["DEN", "KC", "LV", "LAC"],
    "NFC East": ["DAL", "NYG", "PHI", "WAS"], "NFC North": ["CHI", "DET", "GB", "MIN"],
    "NFC South": ["ATL", "CAR", "NO", "TB"], "NFC West": ["ARI", "LA", "SF", "SEA"],
}
TEAM_DIV = {t: d for d, ts in DIVISIONS.items() for t in ts}


def canon(team: str) -> str:
    return ALIASES.get(team, team)


def load_raw_schedules(path=None) -> pd.DataFrame:
    path = path or latest_cached("schedules", "games.csv")
    if path is None:
        raise FileNotFoundError("No schedules cached; run `python -m nfl_pickem ingest` first")
    return pd.read_csv(path, low_memory=False)


def _venue_coords(g: pd.DataFrame) -> dict:
    """stadium_id -> (lat, lon, tz)."""
    out = {}
    home_use = g[g.location != "Neutral"].groupby("stadium_id")[["home_team", "season"]].last()
    for sid, row in home_use.iterrows():
        h = venues.team_home(row.home_team, int(row.season))
        if h:
            out[sid] = h
    for sid in g.stadium_id.dropna().unique():
        pre = str(sid)[:3]
        if pre in venues.NEUTRAL_SITES:
            out[sid] = venues.NEUTRAL_SITES[pre]
    return out


def build_games(raw: pd.DataFrame) -> pd.DataFrame:
    g = raw.copy()
    for c in ("home_team", "away_team"):
        g[c] = g[c].map(canon)
    g = g[g.game_type.notna()].copy()
    g["season_type"] = np.where(g.game_type == "REG", "REG", "POST")
    t = pd.to_datetime(g.gameday + " " + g.gametime.fillna("13:00"), format="%Y-%m-%d %H:%M")
    g["kickoff_utc"] = t.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="shift_forward").dt.tz_convert("UTC")
    g["end_utc"] = g.kickoff_utc + GAME_DURATION
    g["completed"] = g.home_score.notna() & g.away_score.notna()
    g["home_spread"] = -g.spread_line  # favorite negative
    g["home_margin"] = g.home_score - g.away_score
    g["home_cover_margin"] = g.home_margin + g.home_spread
    g["neutral"] = (g.location == "Neutral").astype(int)
    g["div_game"] = g.div_game.fillna(0).astype(int)
    g["roof_kind"] = g.roof.map({"dome": "indoor", "closed": "retractable", "open": "retractable",
                                 "outdoors": "outdoor"}).fillna("unknown")
    # Retractable roofs: open/closed decision is not reliably known at a Thursday lock.
    coords = _venue_coords(g)
    g["venue_lat"] = g.stadium_id.map(lambda s: coords.get(s, (np.nan,))[0])
    g["venue_lon"] = g.stadium_id.map(lambda s: coords.get(s, (np.nan, np.nan))[1])
    g["venue_tz"] = g.stadium_id.map(lambda s: coords.get(s, (None, None, None))[2])
    g["month"] = pd.to_datetime(g.gameday).dt.month
    keep = ["game_id", "season", "week", "season_type", "game_type", "gameday", "weekday", "gametime",
            "kickoff_utc", "end_utc", "home_team", "away_team", "home_score", "away_score", "completed",
            "spread_line", "home_spread", "total_line", "home_moneyline", "away_moneyline", "home_margin",
            "home_cover_margin", "neutral", "div_game", "roof", "roof_kind", "surface", "temp", "wind",
            "home_rest", "away_rest", "home_qb_id", "away_qb_id", "home_qb_name", "away_qb_name",
            "home_coach", "away_coach", "stadium_id", "stadium", "venue_lat", "venue_lon", "venue_tz", "month",
            "overtime"]
    return g[keep].sort_values(["kickoff_utc", "game_id"]).reset_index(drop=True)


def build_team_games(games: pd.DataFrame) -> pd.DataFrame:
    """Two rows per game from each team's perspective. Outcome columns are NaN until completed."""
    rows = []
    for side, opp in (("home", "away"), ("away", "home")):
        d = pd.DataFrame({
            "game_id": games.game_id, "season": games.season, "week": games.week,
            "season_type": games.season_type, "kickoff_utc": games.kickoff_utc, "end_utc": games.end_utc,
            "team": games[f"{side}_team"], "opp": games[f"{opp}_team"],
            "is_home": int(side == "home") * (1 - games.neutral),
            "is_away": int(side == "away") * (1 - games.neutral),
            "neutral": games.neutral, "div_game": games.div_game,
            "pf": games[f"{side}_score"], "pa": games[f"{opp}_score"],
            "spread": games.home_spread if side == "home" else -games.home_spread,
            "qb_id": games[f"{side}_qb_id"], "qb_name": games[f"{side}_qb_name"],
            "coach": games[f"{side}_coach"], "opp_coach": games[f"{opp}_coach"],
            "rest": games[f"{side}_rest"], "roof_kind": games.roof_kind, "temp": games.temp, "wind": games.wind,
            "stadium_id": games.stadium_id, "month": games.month, "completed": games.completed,
        })
        rows.append(d)
    tg = pd.concat(rows, ignore_index=True)
    tg["margin"] = tg.pf - tg.pa
    tg["cover_margin"] = tg.margin + tg.spread
    tg["cover"] = np.select([tg.cover_margin > 0, tg.cover_margin < 0, tg.cover_margin == 0], [1.0, 0.0, 0.5], np.nan)
    tg["su"] = np.select([tg.margin > 0, tg.margin < 0, tg.margin == 0], [1.0, 0.0, 0.5], np.nan)
    tg["favorite"] = (tg.spread < 0).astype(int)
    tg.loc[~tg.completed, ["cover", "su", "margin", "cover_margin"]] = np.nan
    return tg.sort_values(["kickoff_utc", "game_id", "is_home"]).reset_index(drop=True)


@lru_cache(maxsize=1)
def load_games() -> pd.DataFrame:
    p = paths.PROCESSED / "games.parquet"
    if p.exists():
        return pd.read_parquet(p)
    return build_games(load_raw_schedules())


def week_locks(games: pd.DataFrame) -> pd.DataFrame:
    """Weekly lock = first kickoff of each (season, week, season_type)."""
    return (games.groupby(["season", "season_type", "week"], as_index=False)
            .kickoff_utc.min().rename(columns={"kickoff_utc": "lock_utc"}))
