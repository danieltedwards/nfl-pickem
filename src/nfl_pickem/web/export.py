"""Export everything the static GRIDIRON OS site needs as JSON (GitHub Pages build).

The static site recomputes in the browser everything that is cheap and exact: pick selection, records,
contest-line re-pricing (same links as pricing.py), win distributions and parlays. Everything that
needs model fitting (refresh, custom backtests, studies, sensitivity) runs in GitHub Actions and is
exported here.

    PYTHONPATH=src python -m nfl_pickem.web export --out site
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.app import present, services as S, verify, weather
from nfl_pickem.v2 import investigate as I
from nfl_pickem.v2 import playoffs
from nfl_pickem.v2 import registry as R
from nfl_pickem.v2 import versions
from nfl_pickem.v2.custom import FAMILIES, SPEEDS
from nfl_pickem.v2.engines import V2_GROUPS

HERE = Path(__file__).parent
REPO = os.environ.get("GITHUB_REPOSITORY", "danieltedwards/nfl-pickem")
SENS = paths.ARTIFACTS / "app" / "sensitivity"


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if math.isnan(o) or math.isinf(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return None if pd.isna(o) else o.isoformat()
    if o is pd.NaT:
        return None
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    return o


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    s = json.dumps(_clean(obj), separators=(",", ":"), allow_nan=False)
    path.write_text(s)
    return len(s)


def _col(x: pd.Series, nd: int | None = None) -> list:
    out = []
    for v in x.tolist():
        if v is None or (isinstance(v, float) and math.isnan(v)):
            out.append(None)
        elif nd is not None and isinstance(v, float):
            out.append(round(v, nd))
        else:
            out.append(v)
    return out


def _git_sha() -> str | None:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.check_output(["git", "-C", str(paths.ROOT), "rev-parse", "HEAD"], text=True).strip()
    except Exception:  # noqa: BLE001
        return None


# ----------------------------------------------------------------------------- pieces

def export_games(out: Path) -> pd.DataFrame:
    g = S.games()
    g = g[g.season >= 2014].sort_values(["season", "week", "kickoff_utc", "game_id"]).reset_index(drop=True)
    cols = {
        "game_id": _col(g.game_id), "season": _col(g.season.astype(int)), "week": _col(g.week.astype(int)),
        "home": _col(g.home_team), "away": _col(g.away_team),
        "kickoff": [None if pd.isna(k) else k.isoformat() for k in g.kickoff_utc],
        "stadium": _col(g.stadium), "roof": _col(g.roof_kind), "div": [int(bool(x)) for x in g.div_game],
        "spread_line": _col(g.spread_line.astype(float)), "total": _col(g.total_line.astype(float)),
        "home_score": _col(g.home_score.astype(float)), "away_score": _col(g.away_score.astype(float)),
        "game_type": _col(g.game_type) if "game_type" in g else None,
    }
    _dump(out / "games.json", cols)
    return g


def export_predictions(out: Path, model_ids: list[str]) -> dict:
    sizes = {}
    for mid in model_ids:
        t = R.load(mid).sort_values(["season", "week", "game_id"])
        t = t[t.season >= 2014]
        d = {"id": mid, "link": t.link.iloc[0] if len(t) else None,
             "game_id": _col(t.game_id), "season": _col(t.season.astype(int)), "week": _col(t.week.astype(int)),
             "line": _col(t.line.astype(float)), "margin": _col(t.margin.astype(float)),
             "mu": _col(t.mu.astype(float), 10), "sd": _col(t.sd.astype(float), 10),
             "cal_b": _col(t.cal_b.astype(float), 12),
             "p_home": _col(t.p_home.astype(float), 12), "p_away": _col(t.p_away.astype(float), 12),
             "p_push": _col(t.p_push.astype(float), 12)}
        sizes[mid] = _dump(out / "pred" / f"{mid.replace(':', '__')}.json", d)
    return sizes


def export_studies(out: Path) -> list[dict]:
    idx = []
    for name, (title, _fn) in I.STUDIES.items():
        s = I.load_study(name)
        p = present.present(name, s) if s else {"headline": None, "tables": []}
        rec = {"name": name, "title": title, "created_utc": (s or {}).get("created_utc"),
               "args": (s or {}).get("args"), "available": bool(s)}
        _dump(out / "studies" / f"{name}.json", {**rec, **p, "note": (s or {}).get("note")})
        idx.append(rec)
    return idx


def _sens_for(gid: str) -> list[dict]:
    res = []
    if SENS.exists():
        for f in sorted(SENS.glob(f"{gid}__*.json")):
            res.append(json.loads(f.read_text()))
    return res


def export_week(out: Path, season: int, week: int) -> dict:
    """Per-game analysis that needs Python (features, playoff odds, QB/injury checks, weather)."""
    from nfl_pickem.app.matchup import KEY_FEATURES
    from nfl_pickem.app.sensitivity import qb_options
    g = S.week_games(season, week)
    F = pd.read_parquet(paths.PROCESSED / "v2" / "features_v2.parquet")
    hist = F[F.season.between(2016, 2025)]
    removed = set(json.loads((paths.CONFIGS / "v2_feature_set.json").read_text())["removed_groups"])
    po = playoffs.load()
    qb = verify.qb_report(season, week)
    wx = weather.load_week(season, week) or {}
    games = {}
    for r in g.itertuples():
        gid = r.game_id
        feats = []
        fr = F[F.game_id == gid]
        if len(fr):
            fr = fr.iloc[0]
            for col, grp, label in KEY_FEATURES:
                if col in F:
                    v = fr[col]
                    feats.append({"col": col, "group": grp, "label": label, "value": None if pd.isna(v) else float(v),
                                  "pctile": float((hist[col] < v).mean()) if pd.notna(v) else None,
                                  "in_engines": grp not in removed})
        pctx = po[po.game_id == gid].iloc[0].to_dict() if po is not None and gid in set(po.game_id) else None
        games[gid] = {
            "features": feats, "playoff": pctx,
            "qb": [x for x in qb.get("rows", []) if x["game_id"] == gid],
            "inj_home": verify.injury_report(season, week, r.home_team)[:15],
            "inj_away": verify.injury_report(season, week, r.away_team)[:15],
            "weather": (wx.get("by_game") or {}).get(gid),
            "clim_temp": None if not len(F[F.game_id == gid]) else F[F.game_id == gid].venue_clim_temp.iloc[0],
            "surface": getattr(r, "surface", None),
            "qb_opts": {"home": qb_options(r.home_team, season), "away": qb_options(r.away_team, season)},
            "sensitivity": _sens_for(gid),
        }
    rec = {"season": season, "week": week, "games": games, "weather_fetched": wx.get("fetched_utc"),
           "weather_source": wx.get("source"), "qb_accuracy": qb.get("accuracy")}
    _dump(out / "week" / f"{season}_w{week:02d}.json", rec)
    return {"season": season, "week": week}


def export_versions() -> list[dict]:
    out = []
    for s, w in S.tracked_weeks():
        vs = versions.list_versions(s, w)
        off = versions.official(s, w)
        for v in vs:
            v["official"] = v["version_id"] == off
            v["url"] = f"https://github.com/{REPO}/tree/main/artifacts/v2/live/versions/{s}_w{w:02d}/{v['version_id']}"
        out.append({"season": s, "week": w, "official": off, "versions": vs})
    return out


def export_meta(out: Path, model_ids: list[str], studies: list[dict], weeks: list[dict]) -> dict:
    season, week = S.current_week()
    models = []
    for m in R.list_models():
        if m["id"] not in model_ids:
            continue
        t = R.load(m["id"])
        models.append({k: v for k, v in m.items() if k in ("id", "name", "family", "kind", "honesty", "config")}
                      | {"link": t.link.iloc[0], "first_season": int(t.season.min()), "last_season": int(t.season.max()),
                         "hp": sorted(map(str, t.hp.dropna().unique()))[:12] if "hp" in t else []})
    w = R.ensemble_weights()
    ens = {int(r["season"]): {c[2:-1]: float(r[c]) for c in w.columns if c.startswith("w[") and pd.notna(r[c])}
           for _, r in w.iterrows()}
    tracker = {m: S.prospective(m) for m in model_ids}
    meta = {
        "app": "GRIDIRON OS", "mode": "static", "repo": REPO, "commit": _git_sha(),
        "generated_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "current": {"season": season, "week": week}, "models": models,
        "periods": {k: {"label": v["label"], "seasons": list(v["seasons"]), "max_week_2026": v.get("max_week_2026")}
                    for k, v in S.PERIODS.items()},
        "prospective_from": list(S.PROSPECTIVE_FROM), "ensemble_weights": ens,
        "families": {k: {"label": v["label"], "params": v["params"]} for k, v in FAMILIES.items()},
        "groups": {k: list(v) for k, v in V2_GROUPS.items()}, "speeds": list(SPEEDS),
        "studies": studies, "weeks_detail": weeks, "versions": export_versions(),
        "prov": S.provenance(), "qb_accuracy": verify.load_accuracy(), "tracker": tracker,
        "defaults": {"active_model": "v2:10_ensemble", "default_picks": 5, "contest_name": "CBS Sports pick'em",
                     "display_tz": "America/New_York", "parlay_push_rule": "reduce", "contest_weeks": [1, 14]},
    }
    _dump(out / "meta.json", meta)
    return meta


def export(out: str | Path = "site") -> dict:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(HERE / "static", out)
    shutil.copy(paths.ROOT / "src" / "nfl_pickem" / "app" / "static" / "app.css", out / "app.css")
    data = out / "data"
    model_ids = [m["id"] for m in R.list_models()]
    export_games(data)
    sizes = export_predictions(data, model_ids)
    studies = export_studies(data)
    season, week = S.current_week()
    detail = sorted({(season, week), *[x for x in S.tracked_weeks() if x >= (season, week - 1)]})
    weeks = [export_week(data, s, w) for s, w in detail]
    meta = export_meta(data, model_ids, studies, weeks)
    (out / ".nojekyll").write_text("")
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    return {"out": str(out), "models": len(model_ids), "bytes": total, "current": meta["current"],
            "pred_bytes": sum(sizes.values())}
