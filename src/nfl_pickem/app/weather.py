"""Game-time weather forecasts (Open-Meteo, free, no key) with stored provenance.

Each fetch is saved append-only to data/weather/<season>_w<WW>/<fetch UTC>.json: the forecast for the
kickoff hour at the stadium coordinates, the model run time reported by the API and the fetch time.
Domes are marked as such (weather does not apply). Forecasts are NOT engine features: no archive of
historical forecasts exists, so the engines were trained on venue climatology. They are used for display
and for the weather sensitivity scenario (forecast temperature substituted for climatology).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import requests

from nfl_pickem import paths

API = "https://api.open-meteo.com/v1/forecast"
DIR = paths.DATA / "weather"
UA = {"User-Agent": "gridiron-os/1.0 (nfl pick'em research)"}


def _game_rows(season: int, week: int) -> pd.DataFrame:
    g = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet")
    return g[(g.season == season) & (g.week == week)]


def fetch_game(r, session=None) -> dict:
    ko = pd.Timestamp(r.kickoff_utc).tz_convert("UTC")
    base = {"game_id": r.game_id, "stadium": r.stadium, "roof": r.roof, "kickoff_utc": ko.isoformat()}
    if r.roof_kind == "indoor":
        return {**base, "status": "dome", "note": "fixed roof: weather not applicable"}
    if pd.isna(r.venue_lat):
        return {**base, "status": "no_coordinates"}
    hours_ahead = (ko - pd.Timestamp.now(tz="UTC")).total_seconds() / 3600
    if hours_ahead > 15 * 24:
        return {**base, "status": "beyond_horizon", "note": "forecasts available within ~16 days of kickoff"}
    if hours_ahead < -3:
        return {**base, "status": "past", "note": "game already played"}
    params = {"latitude": r.venue_lat, "longitude": r.venue_lon,
              "hourly": "temperature_2m,apparent_temperature,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m",
              "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch",
              "timezone": "UTC", "start_date": ko.strftime("%Y-%m-%d"), "end_date": ko.strftime("%Y-%m-%d")}
    resp = (session or requests).get(API, params=params, headers=UA, timeout=20)
    resp.raise_for_status()
    js = resp.json()
    h = pd.DataFrame(js["hourly"])
    h["time"] = pd.to_datetime(h.time, utc=True)
    i = (h.time - ko.floor("h")).abs().idxmin()
    x = h.loc[i]
    return {**base, "status": "ok", "temp_f": float(x.temperature_2m), "feels_like_f": float(x.apparent_temperature),
            "wind_mph": float(x.wind_speed_10m), "gust_mph": float(x.wind_gusts_10m),
            "precip_prob": float(x.precipitation_probability) if pd.notna(x.precipitation_probability) else None,
            "precip_in": float(x.precipitation), "forecast_hour_utc": x.time.isoformat(),
            "retractable": r.roof_kind == "retractable", "source": "Open-Meteo forecast API (best-match model)",
            "elevation_m": js.get("elevation")}


def fetch_week(season: int, week: int, progress=None) -> dict:
    g = _game_rows(season, week)
    fetched = pd.Timestamp.now(tz="UTC")
    out, errors = [], []
    with requests.Session() as s:
        for i, r in enumerate(g.itertuples()):
            if progress:
                progress(i / max(len(g), 1), r.game_id)
            try:
                out.append(fetch_game(r, s))
            except Exception as e:  # noqa: BLE001
                out.append({"game_id": r.game_id, "status": "error", "error": f"{type(e).__name__}: {e}"[:300]})
                errors.append(r.game_id)
    rec = {"season": season, "week": week, "fetched_utc": fetched.isoformat(), "source": API, "games": out}
    d = DIR / f"{season}_w{week:02d}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{fetched.strftime('%Y%m%dT%H%M%SZ')}.json").write_text(json.dumps(rec, indent=1))
    return {"games": len(out), "ok": sum(x["status"] == "ok" for x in out), "errors": errors, "fetched_utc": rec["fetched_utc"]}


def load_week(season: int, week: int) -> dict | None:
    d = DIR / f"{season}_w{week:02d}"
    if not d.exists():
        return None
    files = sorted(d.glob("*.json"))
    if not files:
        return None
    rec = json.loads(files[-1].read_text())
    rec["history"] = [f.stem for f in files]
    rec["by_game"] = {x["game_id"]: x for x in rec["games"]}
    return rec
