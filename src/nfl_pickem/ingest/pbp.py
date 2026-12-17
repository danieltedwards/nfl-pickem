"""Aggregate nflverse play-by-play to team-game and QB-game statistics.

Outputs (data/processed): team_game_stats.parquet, qb_game_stats.parquet.
All stats describe a completed game; they become available at that game's end_utc.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import canon
from nfl_pickem.ingest.sources import latest_cached

COLS = ["game_id", "season", "week", "posteam", "defteam", "play_type", "epa", "qb_epa", "success", "pass",
        "rush", "qb_dropback", "sack", "interception", "fumble_lost", "cpoe", "passer_player_id",
        "special_teams_play", "field_goal_attempt", "field_goal_result", "kick_distance", "yards_gained",
        "two_point_attempt", "qb_kneel", "qb_spike", "red_zone_flag" if False else "yardline_100"]


def _load(season: int) -> pd.DataFrame | None:
    f = latest_cached("pbp", f"play_by_play_{season}.parquet")
    if f is None:
        return None
    df = pd.read_parquet(f, columns=COLS)
    df["posteam"] = df.posteam.map(canon, na_action="ignore")
    df["defteam"] = df.defteam.map(canon, na_action="ignore")
    return df


def team_game(df: pd.DataFrame) -> pd.DataFrame:
    d = df[df.posteam.notna() & df.epa.notna()].copy()
    scrimmage = d[(d["pass"] == 1) | (d["rush"] == 1)]
    scrimmage = scrimmage[(scrimmage.two_point_attempt != 1)]
    sc = scrimmage.assign(
        explosive=((scrimmage["pass"] == 1) & (scrimmage.yards_gained >= 20)) | ((scrimmage["rush"] == 1) & (scrimmage.yards_gained >= 10)),
        turnover=(scrimmage.interception.fillna(0) + scrimmage.fumble_lost.fillna(0)).clip(0, 1),
        pass_epa=np.where(scrimmage["pass"] == 1, scrimmage.epa, np.nan),
        rush_epa=np.where(scrimmage["rush"] == 1, scrimmage.epa, np.nan),
        pass_sr=np.where(scrimmage["pass"] == 1, scrimmage.success, np.nan),
        rush_sr=np.where(scrimmage["rush"] == 1, scrimmage.success, np.nan),
        rz=(scrimmage.yardline_100 <= 20).astype(float),
        rz_epa=np.where(scrimmage.yardline_100 <= 20, scrimmage.epa, np.nan),
    )
    agg = dict(plays=("epa", "size"), epa=("epa", "mean"), sr=("success", "mean"), pass_epa=("pass_epa", "mean"),
               rush_epa=("rush_epa", "mean"), pass_sr=("pass_sr", "mean"), rush_sr=("rush_sr", "mean"),
               dropbacks=("qb_dropback", "sum"), sacks=("sack", "sum"), explosive=("explosive", "mean"),
               turnovers=("turnover", "sum"), rz_epa=("rz_epa", "mean"))
    off = sc.groupby(["game_id", "posteam"]).agg(**agg).reset_index().rename(columns={"posteam": "team"})
    off["sack_rate"] = off.sacks / off.dropbacks.replace(0, np.nan)
    dfn = sc.groupby(["game_id", "defteam"]).agg(**agg).reset_index().rename(columns={"defteam": "team"})
    dfn["sack_rate"] = dfn.sacks / dfn.dropbacks.replace(0, np.nan)
    off = off.add_prefix("off_").rename(columns={"off_game_id": "game_id", "off_team": "team"})
    dfn = dfn.add_prefix("def_").rename(columns={"def_game_id": "game_id", "def_team": "team"})
    # Special teams: EPA on ST plays credited to posteam, debited to defteam.
    st = d[d.special_teams_play == 1]
    st_for = st.groupby(["game_id", "posteam"]).epa.sum().rename("st_for")
    st_against = st.groupby(["game_id", "defteam"]).epa.sum().rename("st_against")
    st_for.index.names = st_against.index.names = ["game_id", "team"]
    stx = pd.concat([st_for, st_against], axis=1).fillna(0)
    stx["st_epa"] = stx.st_for - stx.st_against
    fg = d[d.field_goal_attempt == 1].assign(made=lambda x: (x.field_goal_result == "made").astype(float))
    fgx = fg.groupby(["game_id", "posteam"]).agg(fga=("made", "size"), fgm=("made", "sum"),
                                                 fg_long_att=("kick_distance", lambda s: (s >= 45).sum()))
    fgx.index.names = ["game_id", "team"]
    out = off.merge(dfn, on=["game_id", "team"], how="outer")
    out = out.merge(stx[["st_epa"]].reset_index(), on=["game_id", "team"], how="left")
    out = out.merge(fgx.reset_index(), on=["game_id", "team"], how="left")
    return out


def qb_game(df: pd.DataFrame) -> pd.DataFrame:
    d = df[(df.qb_dropback == 1) & df.passer_player_id.notna() & df.qb_epa.notna()]
    g = d.groupby(["game_id", "posteam", "passer_player_id"]).agg(
        dropbacks=("qb_epa", "size"), qb_epa=("qb_epa", "mean"), cpoe=("cpoe", "mean"), sacks=("sack", "sum"),
        ints=("interception", "sum"), sr=("success", "mean")).reset_index()
    return g.rename(columns={"posteam": "team", "passer_player_id": "qb_id"})


def build(seasons: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    tgs, qbs = [], []
    for s in seasons:
        df = _load(s)
        if df is None:
            continue
        tgs.append(team_game(df).assign(season=s))
        qbs.append(qb_game(df).assign(season=s))
    tg = pd.concat(tgs, ignore_index=True)
    qb = pd.concat(qbs, ignore_index=True)
    paths.PROCESSED.mkdir(parents=True, exist_ok=True)
    tg.to_parquet(paths.PROCESSED / "team_game_stats.parquet", index=False)
    qb.to_parquet(paths.PROCESSED / "qb_game_stats.parquet", index=False)
    return tg, qb
