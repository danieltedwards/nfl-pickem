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
    # Core nflverse files (schedules/scores, play-by-play, injuries, depth charts) and the early-line
    # snapshot: cached seasons are immutable; the current season and schedules are re-downloaded when
    # refresh_current is given. (Previously only `python -m nfl_pickem ingest` fetched these.)
    from nfl_pickem.ingest import sources
    sources.ingest(list(range(2010, max(seasons) + 1)), refresh=refresh_current is not None, current_season=refresh_current)
    sources.fetch("sc_lines")
    ingest_v2(list(range(2012, max(seasons) + 1)), refresh_current)
    g = data.build_games(data.load_raw_schedules())
    # V1 per-game team/QB stats feed the shared base features: rebuild them from play-by-play so new
    # weeks are included (previously only `python -m nfl_pickem build` refreshed these files).
    from nfl_pickem.ingest import pbp
    ts, qs = pbp.build(list(range(2010, max(seasons) + 1)))
    stats.build(list(range(2010, max(seasons) + 1)))
    stats.snap_absences(list(range(2012, max(seasons) + 1)))
    base = builder.build_all(g, ts, qs, seasons, save=False)
    F = f2.build_v2(g, base, seasons, early_lines=f2.early_lines_table(g))
    g.to_parquet(V2 / "games.parquet", index=False)
    F.to_parquet(V2 / "features_v2.parquet", index=False)
    # Keep the V1 engine's inputs current too (identical to `python -m nfl_pickem build`; V1 uses 2015+),
    # so the frozen V1 champion and the 50-20 configuration predict new weeks after a refresh.
    g.to_parquet(paths.PROCESSED / "games.parquet", index=False)
    base[base.season >= 2015].reset_index(drop=True).to_parquet(paths.PROCESSED / "features.parquet", index=False)
    return F
