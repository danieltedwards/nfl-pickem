"""Download public nflverse data with an immutable, checksummed cache.

Every file is stored under data/raw/<kind>/<retrieved-date>/<name> and recorded in
artifacts/manifests/data_manifest.jsonl with URL, retrieval time, SHA256 and size.
Re-running reuses the newest cached copy unless --refresh is given (needed weekly for
the current season, whose files nflverse updates daily).
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from nfl_pickem import paths

RELEASE = "https://github.com/nflverse/nflverse-data/releases/download"
SOURCES = {
    "schedules": (f"{RELEASE}/schedules/games.csv", "games.csv"),
    "pbp": (f"{RELEASE}/pbp/play_by_play_{{season}}.parquet", "play_by_play_{season}.parquet"),
    "injuries": (f"{RELEASE}/injuries/injuries_{{season}}.parquet", "injuries_{season}.parquet"),
    "depth_charts": (f"{RELEASE}/depth_charts/depth_charts_{{season}}.parquet", "depth_charts_{season}.parquet"),
    # Earlier-in-the-week line snapshot 2013-2020, pinned to the nfldata commit used since V2 (sha256 384039e9...).
    "sc_lines": ("https://raw.githubusercontent.com/nflverse/nfldata/944afb15133f3921358af9887c0faff36ec1ba59/data/sc_lines.csv",
                 "sc_lines.csv"),
}
MANIFEST = "data_manifest.jsonl"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def latest_cached(kind: str, name: str) -> Path | None:
    base = paths.RAW / kind
    if not base.exists():
        return None
    hits = sorted(base.glob(f"*/{name}"))
    return hits[-1] if hits else None


def fetch(kind: str, season: int | None = None, refresh: bool = False, retries: int = 4) -> Path | None:
    """Fetch one source file. Returns the local path, or None if the source does not exist (404)."""
    url_t, name_t = SOURCES[kind]
    url = url_t.format(season=season)
    name = name_t.format(season=season)
    cached = latest_cached(kind, name)
    if cached is not None and not refresh:
        return cached
    now = datetime.now(timezone.utc)
    dest = paths.RAW / kind / now.strftime("%Y%m%dT%H%M%SZ") / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    delay = 2.0
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=120, stream=True)
            if r.status_code == 404:
                dest.parent.rmdir()
                return None
            r.raise_for_status()
            tmp = dest.with_suffix(dest.suffix + ".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            tmp.rename(dest)
            break
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay *= 2
    rec = {
        "kind": kind, "season": season, "url": url, "path": str(dest.relative_to(paths.ROOT)),
        "retrieved_at_utc": now.isoformat(), "sha256": _sha256(dest), "bytes": dest.stat().st_size,
        "last_modified": r.headers.get("Last-Modified"),
    }
    paths.MANIFESTS.mkdir(parents=True, exist_ok=True)
    with open(paths.MANIFESTS / MANIFEST, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return dest


def ingest(seasons: list[int], refresh: bool = False, current_season: int | None = None) -> dict:
    """Download schedules plus per-season pbp/injuries (and depth charts where published).

    Only files for `current_season` (and schedules) are re-downloaded on refresh; completed
    seasons are immutable once cached.
    """
    paths.ensure_dirs()
    out = {"schedules": str(fetch("schedules", refresh=refresh))}
    for s in seasons:
        is_current = current_season is not None and s == current_season
        for kind in ("pbp", "injuries"):
            p = fetch(kind, s, refresh=refresh and is_current)
            out[f"{kind}_{s}"] = str(p) if p else None
        if s >= 2025:
            p = fetch("depth_charts", s, refresh=refresh and is_current)
            out[f"depth_charts_{s}"] = str(p) if p else None
    return out


def manifest_hash() -> str:
    """Hash of the currently-used raw files (newest copy of each), for run provenance."""
    files = sorted(paths.RAW.glob("*/*/*"))
    newest: dict[tuple[str, str], Path] = {}
    for f in files:
        if f.suffix == ".part":
            continue
        newest[(f.parent.parent.name, f.name)] = f
    h = hashlib.sha256()
    for key in sorted(newest):
        h.update(f"{key}:{_sha256(newest[key])}".encode())
    return h.hexdigest()[:16]
