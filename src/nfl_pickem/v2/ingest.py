"""V2 extra sources, using V1's immutable cache/manifest machinery."""
from __future__ import annotations

from nfl_pickem.ingest import sources

sources.SOURCES.setdefault("snap_counts", (f"{sources.RELEASE}/snap_counts/snap_counts_{{season}}.parquet",
                                           "snap_counts_{season}.parquet"))


def ingest_v2(seasons: list[int], refresh_current: int | None = None) -> dict:
    out = {}
    for s in seasons:
        p = sources.fetch("snap_counts", s, refresh=(refresh_current == s))
        out[f"snap_counts_{s}"] = str(p) if p else None
    return out
