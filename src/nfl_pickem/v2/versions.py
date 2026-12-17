"""Immutable, timestamped prediction versions (replaces the destructive --refreeze).

Every `predict` call writes a NEW directory  artifacts/v2/live/versions/<season>_w<WW>/<UTC stamp>/
containing board.csv, picks.csv, meta.json, board.md and SHA256SUMS. Directories are created with
exist_ok=False and files are made read-only; nothing is ever overwritten.

Which version counts for the prospective record ("official"):
* default: the latest version generated BEFORE the week's first kickoff (lock);
  if every version was generated after the lock, the earliest one;
* a user may designate another version, but only one generated before the lock, and only while the
  designation itself is made before the lock (no hindsight promotion).
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

import pandas as pd

from nfl_pickem.v2.run import OUT

ROOT = OUT / "live" / "versions"


def week_dir(season: int, week: int) -> Path:
    return ROOT / f"{season}_w{week:02d}"


def _stamp(ts: pd.Timestamp) -> str:
    return ts.tz_convert("UTC").strftime("%Y%m%dT%H%M%S%fZ")


def write_version(season: int, week: int, files: dict[str, str | bytes], generated: pd.Timestamp,
                  meta: dict) -> str:
    d = week_dir(season, week)
    d.mkdir(parents=True, exist_ok=True)
    vid = _stamp(generated)
    vd = d / vid
    vd.mkdir(exist_ok=False)  # never overwrite
    meta = {**meta, "version_id": vid, "generated_utc": generated.isoformat()}
    files = {**files, "meta.json": json.dumps(meta, indent=1, default=str)}
    sums = []
    for name, content in files.items():
        b = content.encode() if isinstance(content, str) else content
        (vd / name).write_bytes(b)
        sums.append(f"{hashlib.sha256(b).hexdigest()}  {name}")
    (vd / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    for f in vd.iterdir():
        os.chmod(f, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return vid


def list_versions(season: int, week: int) -> list[dict]:
    d = week_dir(season, week)
    if not d.exists():
        return []
    out = []
    for vd in sorted(p for p in d.iterdir() if p.is_dir()):
        m = json.loads((vd / "meta.json").read_text())
        out.append({"version_id": vd.name, "generated_utc": m.get("generated_utc"), "source": m.get("source", "predict"),
                    "lock_utc": m.get("lock_utc"), "note": m.get("note", ""), "verified": verify(season, week, vd.name)})
    return out


def verify(season: int, week: int, vid: str) -> bool:
    vd = week_dir(season, week) / vid
    for line in (vd / "SHA256SUMS").read_text().splitlines():
        h, name = line.split("  ", 1)
        if hashlib.sha256((vd / name).read_bytes()).hexdigest() != h:
            return False
    return True


def read(season: int, week: int, vid: str, name: str = "picks.csv") -> pd.DataFrame:
    return pd.read_csv(week_dir(season, week) / vid / name)


def official(season: int, week: int) -> str | None:
    vs = list_versions(season, week)
    if not vs:
        return None
    f = week_dir(season, week) / "official.json"
    if f.exists():
        return json.loads(f.read_text())["version_id"]
    lock = vs[0].get("lock_utc")
    if lock:
        pre = [v for v in vs if pd.Timestamp(v["generated_utc"]) < pd.Timestamp(lock)]
        if pre:
            return pre[-1]["version_id"]
    return vs[0]["version_id"]


def designate(season: int, week: int, vid: str, now: pd.Timestamp | None = None) -> str:
    now = now or pd.Timestamp.now(tz="UTC")
    vs = {v["version_id"]: v for v in list_versions(season, week)}
    if vid not in vs:
        raise ValueError(f"unknown version {vid}")
    lock = pd.Timestamp(vs[vid]["lock_utc"]) if vs[vid].get("lock_utc") else None
    if lock is not None and (now >= lock or pd.Timestamp(vs[vid]["generated_utc"]) >= lock):
        raise ValueError("official version can only be designated before the lock, from a pre-lock version")
    f = week_dir(season, week) / "official.json"
    f.write_text(json.dumps({"version_id": vid, "designated_utc": now.isoformat()}))
    return vid
