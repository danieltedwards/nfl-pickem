"""Build the V2 feature table for 2012-2026 (base V1 features + V2 groups)."""
from __future__ import annotations

import warnings

import pandas as pd

from nfl_pickem import data, paths
from nfl_pickem.features import builder
from nfl_pickem.v2 import features as f2
from nfl_pickem.v2 import stats
from nfl_pickem.v2.ingest import ingest_v2
from nfl_pickem.v2.stats import V2

warnings.filterwarnings("ignore")


def build(seasons: list[int], refresh_current: int | None = None) -> pd.DataFrame:
    V2.mkdir(parents=True, exist_ok=True)
    ingest_v2(list(range(2012, max(seasons) + 1)), refresh_current)
    g = data.build_games(data.load_raw_schedules())
    ts = pd.read_parquet(paths.PROCESSED / "team_game_stats.parquet")
    qs = pd.read_parquet(paths.PROCESSED / "qb_game_stats.parquet")
    stats.build(list(range(2010, max(seasons) + 1)))
    stats.snap_absences(list(range(2012, max(seasons) + 1)))
    base = builder.build_all(g, ts, qs, seasons, save=False)
    F = f2.build_v2(g, base, seasons, early_lines=f2.early_lines_table(g))
    g.to_parquet(V2 / "games.parquet", index=False)
    F.to_parquet(V2 / "features_v2.parquet", index=False)
    return F
