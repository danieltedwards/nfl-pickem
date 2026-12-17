"""V2 team-game and QB-game statistics from nflverse play-by-play (completed games only).

Garbage-time filter (`_gt` columns): plays with offense win probability in [0.10, 0.90].
Every row describes a finished game and is only used after that game's end time.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import canon
from nfl_pickem.ingest.sources import latest_cached

V2 = paths.PROCESSED / "v2"
COLS = ["game_id", "posteam", "defteam", "epa", "qb_epa", "success", "pass", "rush", "qb_dropback", "qb_scramble",
        "sack", "qb_hit", "interception", "fumble", "fumble_lost", "fumble_forced", "yards_gained", "wp",
        "third_down_converted", "third_down_failed", "down", "fixed_drive", "fixed_drive_result", "drive_inside20",
        "two_point_attempt", "passer_player_id", "special_teams_play"]


def _load(season: int) -> pd.DataFrame | None:
    f = latest_cached("pbp", f"play_by_play_{season}.parquet")
    if f is None:
        return None
    d = pd.read_parquet(f, columns=COLS)
    d["posteam"] = d.posteam.map(canon, na_action="ignore")
    d["defteam"] = d.defteam.map(canon, na_action="ignore")
    return d


def team_game(d: pd.DataFrame) -> pd.DataFrame:
    sc = d[((d["pass"] == 1) | (d["rush"] == 1)) & d.epa.notna() & d.posteam.notna() & (d.two_point_attempt != 1)].copy()
    sc["in_gt"] = sc.wp.between(0.10, 0.90)
    sc["db"] = sc.qb_dropback == 1
    sc["designed_rush"] = (sc["rush"] == 1) & ~sc.db
    sc["pressure"] = ((sc.sack == 1) | (sc.qb_hit == 1)).astype(float)
    sc["explosive"] = (((sc["pass"] == 1) & (sc.yards_gained >= 20)) | ((sc["rush"] == 1) & (sc.yards_gained >= 10))).astype(float)
    sc["epa_gt"] = sc.epa.where(sc["in_gt"])
    sc["sr_gt"] = sc.success.where(sc["in_gt"])
    sc["db_epa"] = sc.epa.where(sc.db & sc["in_gt"])
    sc["rush_epa"] = sc.epa.where(sc.designed_rush & sc["in_gt"])
    sc["press"] = sc.pressure.where(sc.db)
    sc["expl"] = sc.explosive.where(sc["in_gt"])
    third = d[d.down == 3]
    t3 = third.groupby(["game_id", "posteam"]).agg(c=("third_down_converted", "sum"), f=("third_down_failed", "sum"))
    t3["third_rate"] = t3.c / (t3.c + t3.f).replace(0, np.nan)
    drv = d[d.posteam.notna() & d.fixed_drive.notna()].groupby(["game_id", "posteam", "fixed_drive"]).agg(
        rz=("drive_inside20", "max"), res=("fixed_drive_result", "last"))
    drv = drv[drv.rz == 1]
    rz = drv.assign(td=(drv.res == "Touchdown").astype(float)).groupby(["game_id", "posteam"]).agg(rz_trips=("td", "size"), rz_td=("td", "sum"))
    fum = d[d.fumble == 1].groupby(["game_id", "posteam"]).agg(fumbles=("fumble", "sum"), fumbles_lost=("fumble_lost", "sum"))
    agg = dict(plays=("epa", "size"), epa=("epa", "mean"), epa_gt=("epa_gt", "mean"), sr_gt=("sr_gt", "mean"),
               db_epa=("db_epa", "mean"), rush_epa=("rush_epa", "mean"), press=("press", "mean"), expl=("expl", "mean"),
               ints=("interception", "sum"))
    off = sc.groupby(["game_id", "posteam"]).agg(**agg)
    off = off.join(t3[["third_rate"]]).join(rz).join(fum)
    off.index.names = ["game_id", "team"]
    dfn = sc.groupby(["game_id", "defteam"]).agg(**agg)
    dfn.index.names = ["game_id", "team"]
    # opponent offence's third-down / red-zone / fumble data, re-keyed by the defending team
    opp_map = sc.groupby(["game_id", "posteam"]).defteam.first()
    t3d = t3[["third_rate"]].copy()
    t3d.index = pd.MultiIndex.from_arrays([t3d.index.get_level_values(0), [opp_map.get(i) for i in t3d.index]], names=["game_id", "team"])
    dfn = dfn.join(t3d)
    rz_d = rz.copy()
    rz_d.index = pd.MultiIndex.from_arrays([rz_d.index.get_level_values(0), [opp_map.get(i) for i in rz_d.index]], names=["game_id", "team"])
    fum_d = fum.copy()
    fum_d.index = pd.MultiIndex.from_arrays([fum_d.index.get_level_values(0), [opp_map.get(i) for i in fum_d.index]], names=["game_id", "team"])
    dfn = dfn.join(rz_d).join(fum_d)
    off = off.add_prefix("o_")
    dfn = dfn.add_prefix("d_")
    out = off.join(dfn, how="outer").reset_index()
    for c in ("o_rz_trips", "o_rz_td", "o_fumbles", "o_fumbles_lost", "d_rz_trips", "d_rz_td", "d_fumbles", "d_fumbles_lost"):
        out[c] = out[c].fillna(0)
    return out


def qb_game(d: pd.DataFrame) -> pd.DataFrame:
    q = d[(d.qb_dropback == 1) & d.passer_player_id.notna() & d.qb_epa.notna()].copy()
    q["pressured"] = ((q.sack == 1) | (q.qb_hit == 1)).astype(float)
    q["epa_p"] = q.qb_epa * q.pressured
    q["epa_c"] = q.qb_epa * (1 - q.pressured)
    g = q.groupby(["game_id", "posteam", "passer_player_id"]).agg(
        db=("qb_epa", "size"), epa=("qb_epa", "mean"), n_press=("pressured", "sum"), sum_p=("epa_p", "sum"),
        sum_c=("epa_c", "sum")).reset_index()
    g["epa_press"] = g.sum_p / g.n_press.replace(0, np.nan)
    g["epa_clean"] = g.sum_c / (g.db - g.n_press).replace(0, np.nan)
    return g.drop(columns=["sum_p", "sum_c"]).rename(columns={"posteam": "team", "passer_player_id": "qb_id"})


def build(seasons: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    tg, qb = [], []
    for s in seasons:
        d = _load(s)
        if d is None:
            continue
        tg.append(team_game(d).assign(season=s))
        qb.append(qb_game(d).assign(season=s))
    T = pd.concat(tg, ignore_index=True)
    Q = pd.concat(qb, ignore_index=True)
    V2.mkdir(parents=True, exist_ok=True)
    T.to_parquet(V2 / "team_game_v2.parquet", index=False)
    Q.to_parquet(V2 / "qb_game_v2.parquet", index=False)
    return T, Q


def snap_absences(seasons: list[int]) -> pd.DataFrame:
    """Per (game_id, team) participation: player snap shares, used to detect key absences as of a lock."""
    out = []
    for s in seasons:
        f = latest_cached("snap_counts", f"snap_counts_{s}.parquet")
        if f is None:
            continue
        d = pd.read_parquet(f, columns=["game_id", "season", "week", "game_type", "pfr_player_id", "position", "team",
                                        "offense_pct", "defense_pct"])
        d["team"] = d.team.map(canon)
        out.append(d)
    S = pd.concat(out, ignore_index=True)
    S.to_parquet(V2 / "snaps.parquet", index=False)
    return S
