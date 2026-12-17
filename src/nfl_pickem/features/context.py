"""Injury burden, depth-chart QB1, climatology and travel helpers (all as-of safe)."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from nfl_pickem import venues
from nfl_pickem.data import canon
from nfl_pickem.ingest.sources import latest_cached

STATUS_W = {"Out": 1.0, "Doubtful": 0.75, "Questionable": 0.25}
POS_W = {"T": 0.6, "G": 0.5, "C": 0.5, "OT": 0.6, "OG": 0.5, "OL": 0.5, "WR": 0.5, "TE": 0.35, "RB": 0.3,
         "FB": 0.1, "DE": 0.5, "DT": 0.45, "NT": 0.4, "DL": 0.45, "LB": 0.4, "OLB": 0.4, "ILB": 0.4, "MLB": 0.4,
         "CB": 0.55, "S": 0.4, "FS": 0.4, "SS": 0.4, "DB": 0.45, "K": 0.3, "P": 0.1, "LS": 0.05}


def injury_table(seasons: list[int]) -> pd.DataFrame:
    """Per (season, week, team): weighted non-QB injury burden and QB-out flags from weekly reports.

    Reports carry no publication timestamp: consumers must lag by one week for honest use.
    """
    out = []
    for s in seasons:
        f = latest_cached("injuries", f"injuries_{s}.parquet")
        if f is None:
            continue
        d = pd.read_parquet(f)
        d = d[d.game_type == "REG"] if "game_type" in d else d
        d["team"] = d.team.map(canon)
        d["sw"] = d.report_status.map(STATUS_W).fillna(0.0)
        d["pw"] = d.position.map(POS_W).fillna(0.2)
        d["burden"] = np.where(d.position == "QB", 0.0, d.sw * d.pw)
        d["qb_out"] = ((d.position == "QB") & d.report_status.isin(["Out", "Doubtful"])).astype(float)
        g = d.groupby(["season", "week", "team"]).agg(inj_burden=("burden", "sum"), inj_qb_out=("qb_out", "max"))
        out.append(g.reset_index())
        # remember QB ids listed out (for expected-starter checks)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(
        columns=["season", "week", "team", "inj_burden", "inj_qb_out"])


def injured_qbs(seasons: list[int]) -> pd.DataFrame:
    out = []
    for s in seasons:
        f = latest_cached("injuries", f"injuries_{s}.parquet")
        if f is None:
            continue
        d = pd.read_parquet(f, columns=["season", "week", "team", "gsis_id", "position", "report_status", "game_type"])
        d = d[(d.position == "QB") & d.report_status.isin(["Out", "Doubtful"])]
        d["team"] = d.team.map(canon)
        out.append(d[["season", "week", "team", "gsis_id", "report_status"]])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


class DepthCharts:
    """Timestamped depth charts (2025+): QB1 per team as of a given UTC time."""

    def __init__(self, seasons: list[int]):
        frames = []
        for s in seasons:
            f = latest_cached("depth_charts", f"depth_charts_{s}.parquet")
            if f is None:
                continue
            d = pd.read_parquet(f)
            if "dt" not in d:
                continue
            d = d[(d.pos_abb == "QB") & (d.pos_rank == 1)][["dt", "team", "gsis_id", "player_name"]].copy()
            d["dt"] = pd.to_datetime(d.dt, utc=True)
            d["team"] = d.team.map(canon)
            frames.append(d)
        self.df = pd.concat(frames, ignore_index=True).sort_values("dt") if frames else None

    def qb1(self, at_utc: pd.Timestamp, min_dt: pd.Timestamp | None = None) -> dict:
        if self.df is None:
            return {}
        d = self.df[self.df.dt <= at_utc]
        if min_dt is not None:
            d = d[d.dt >= min_dt]
        if d.empty:
            return {}
        last = d.groupby("team").tail(1)
        return {r.team: (r.gsis_id, r.player_name, r.dt) for r in last.itertuples()}


def venue_climatology(games: pd.DataFrame, before_season: int) -> tuple[dict, dict]:
    """Mean observed kickoff temperature by (stadium_id, month) and by stadium, from seasons < before_season."""
    h = games[(games.season < before_season) & (games.season >= before_season - 10) & games.temp.notna()
              & (games.roof_kind == "outdoor")]
    by_sm = h.groupby(["stadium_id", "month"]).temp.mean().to_dict()
    by_s = h.groupby("stadium_id").temp.mean().to_dict()
    return by_sm, by_s


def tz_offset_hours(tz: str | None, when: pd.Timestamp) -> float:
    if not tz:
        return np.nan
    dt = when.to_pydatetime().astimezone(ZoneInfo(tz))
    return dt.utcoffset().total_seconds() / 3600.0


def travel(team: str, season: int, lat: float, lon: float, venue_tz: str | None, kickoff: pd.Timestamp):
    h = venues.team_home(team, season)
    if h is None or np.isnan(lat):
        return np.nan, np.nan
    km = venues.haversine_km(h[0], h[1], lat, lon)
    tzd = tz_offset_hours(venue_tz, kickoff) - tz_offset_hours(h[2], kickoff)
    return km, tzd
