"""GRIDIRON OS static-site tasks (run by GitHub Actions; also usable locally).

    python -m nfl_pickem.web export [--out site]
    python -m nfl_pickem.web refresh [--season 2026] [--offline]
    python -m nfl_pickem.web custom --config '{"name": ..., "engine": "ridge", ...}'
    python -m nfl_pickem.web study --name thresholds [--model v2:09_market_adjusted_margin]
    python -m nfl_pickem.web sensitivity --game 2026_15_NO_TB [--qb-team NO --qb-id ...] [--temp 31]
                                         [--inj-side home --inj-pos WR --inj-status Out]
    python -m nfl_pickem.web scenarios       # automatic QB scenarios for flagged/injured starters
    python -m nfl_pickem.web designate --season 2026 --week 15 --version <id>
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
import time

import pandas as pd

from nfl_pickem import paths

SENS = paths.ARTIFACTS / "app" / "sensitivity"


def _log(f, m=""):
    print(f"[{time.strftime('%H:%M:%S')}] {100 * f:5.1f}% {m}", flush=True)


def validate_custom(cfg: dict) -> dict:
    """Workflow inputs are typed by a person: check them strictly before running anything."""
    from nfl_pickem.v2.custom import FAMILIES, SPEEDS
    from nfl_pickem.v2.engines import V2_GROUPS
    fam = cfg.get("engine")
    if fam not in FAMILIES:
        raise SystemExit(f"engine must be one of {sorted(FAMILIES)}")
    params = {}
    for k, default in FAMILIES[fam]["params"].items():
        v = cfg.get("params", {}).get(k, default)
        if isinstance(default, str):
            if k == "target" and v not in ("cover", "margin"):
                raise SystemExit("target must be 'cover' or 'margin'")
            params[k] = str(v)
        else:
            params[k] = float(v)
    out = {"name": str(cfg.get("name") or f"custom {fam}")[:80], "engine": fam, "params": params,
           "speed": cfg.get("speed", "both"), "lookback_seasons": int(cfg.get("lookback_seasons") or 0)}
    if out["speed"] not in SPEEDS:
        raise SystemExit(f"speed must be one of {list(SPEEDS)}")
    if fam == "weighted":
        w = {g: float(v) for g, v in (cfg.get("weights") or {}).items() if float(v) != 0}
        bad = set(w) - set(V2_GROUPS)
        if bad or not w:
            raise SystemExit(f"weights need at least one known group; unknown: {sorted(bad)}")
        out["weights"] = w
    else:
        gs = list(cfg.get("groups") or [])
        bad = set(gs) - set(V2_GROUPS)
        if bad:
            raise SystemExit(f"unknown feature groups: {sorted(bad)}")
        if fam not in ("elo", "bayes") and not gs:
            raise SystemExit("select at least one feature group")
        out["groups"] = [g for g in V2_GROUPS if g in gs]
    return out


def save_sensitivity(res: dict, params: dict) -> str:
    SENS.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:10]
    res = {**res, "params": params, "created_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
    f = SENS / f"{params['game_id']}__{key}.json"
    from nfl_pickem.web.export import _clean
    f.write_text(json.dumps(_clean(res), indent=1, allow_nan=False))
    return str(f)


def auto_scenarios(season: int | None = None, week: int | None = None, limit: int = 8) -> list[str]:
    """Pre-compute the QB scenarios that matter this week: teams whose QB sources disagree or whose
    expected starter is on the injury report. The alternative is the other QB the sources name, else the
    team's most-used other QB."""
    from nfl_pickem.app import services as S, verify
    from nfl_pickem.app.sensitivity import qb_options, run
    if season is None:
        season, week = S.current_week()
    rows = verify.qb_report(season, week).get("rows", [])
    now = S.utcnow()
    kick = S.week_games(season, week).set_index("game_id").kickoff_utc
    done = []
    for r in rows:
        if kick.get(r["game_id"]) is not None and kick[r["game_id"]] <= now:
            continue
        injured = (r.get("injury_status") or "") in ("Questionable", "Doubtful", "Out")
        if not (r.get("flags") or injured):
            continue
        opts = qb_options(r["team"], season)
        named = {r.get("depth_chart_qb"), r.get("schedule_qb"), r.get("last_starter")} - {r.get("expected_qb"), None}
        alt = next((o for o in opts if o["name"] in named), None) or next((o for o in opts if o["name"] != r.get("expected_qb")), None)
        if alt is None:
            continue
        params = {"game_id": r["game_id"], "items": [{"type": "qb", "team": r["team"], "qb_id": alt["qb_id"]}],
                  "label": f"{r['team']} starts {alt['name']} instead of {r.get('expected_qb')}",
                  "reason": "; ".join(r.get("flags") or []) or f"{r.get('expected_qb')} listed {r.get('injury_status')}"}
        res = run({"game_id": params["game_id"], "items": params["items"]}, progress=_log)
        done.append(save_sensitivity(res, params))
        if len(done) >= limit:
            break
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m nfl_pickem.web")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--out", default="site")
    r = sub.add_parser("refresh"); r.add_argument("--season", type=int, default=None)
    r.add_argument("--offline", action="store_true", help="use cached raw data (no download)")
    c = sub.add_parser("custom"); c.add_argument("--config", required=True)
    s = sub.add_parser("study"); s.add_argument("--name", required=True); s.add_argument("--model", default="")
    t = sub.add_parser("sensitivity"); t.add_argument("--game", required=True)
    t.add_argument("--qb-team", default=""); t.add_argument("--qb-id", default=""); t.add_argument("--temp", default="")
    t.add_argument("--inj-side", default=""); t.add_argument("--inj-pos", default="WR"); t.add_argument("--inj-status", default="Out")
    sub.add_parser("scenarios")
    d = sub.add_parser("designate"); d.add_argument("--season", type=int, required=True)
    d.add_argument("--week", type=int, required=True); d.add_argument("--version", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "export":
        from nfl_pickem.web.export import export
        print(json.dumps(export(a.out), indent=1))
    elif a.cmd == "refresh":
        from nfl_pickem.app import services as S
        from nfl_pickem.app.jobs import refresh_pipeline
        from nfl_pickem.app import weather
        from nfl_pickem.v2 import live
        season = a.season or S.current_week()[0]
        if a.offline:
            from nfl_pickem.v2 import build, registry, run as runmod
            build.build(list(range(2012, season + 1)), None)
            runmod.run_all()
            registry.rebuild(verbose=False)
        else:
            refresh_pipeline({"season": season}, _log)
        S._games.cache_clear()
        cs, cw = S.current_week()
        md, vid = live.predict(cs, cw, note="scheduled refresh (GitHub Actions)")
        print("version", vid)
        for (s_, w_) in S.tracked_weeks():
            if (s_, w_) < (cs, cw):
                try:
                    live.settle(s_, w_)
                except Exception as ex:  # noqa: BLE001
                    print(f"settle {s_} w{w_}: {ex}")
        try:
            print("weather", weather.fetch_week(cs, cw))
        except Exception as ex:  # noqa: BLE001
            print("weather failed:", ex)
    elif a.cmd == "custom":
        from nfl_pickem.v2 import custom
        cfg = validate_custom(json.loads(a.config))
        res = custom.run(cfg, progress=_log)
        print(json.dumps({k: v for k, v in res.items() if k != "season_metrics"}, default=str, indent=1))
    elif a.cmd == "study":
        from nfl_pickem.v2 import investigate as I
        if a.name not in I.STUDIES:
            raise SystemExit(f"study must be one of {sorted(I.STUDIES)}")
        args = {}
        if a.model and "model" in inspect.signature(I.STUDIES[a.name][1]).parameters:
            from nfl_pickem.v2 import registry as R
            if a.model not in {m["id"] for m in R.list_models()}:
                raise SystemExit(f"unknown model {a.model}")
            args["model"] = a.model
        I.run_study(a.name, args, progress=_log)
        print("saved study", a.name, args)
    elif a.cmd == "sensitivity":
        from nfl_pickem.app.sensitivity import run
        items = []
        if a.qb_team and a.qb_id:
            items.append({"type": "qb", "team": a.qb_team, "qb_id": a.qb_id})
        if str(a.temp).strip():
            items.append({"type": "temp", "temp_f": float(a.temp)})
        if a.inj_side:
            items.append({"type": "injury", "side": a.inj_side, "position": a.inj_pos, "status": a.inj_status})
        if not items:
            raise SystemExit("give at least one scenario change")
        params = {"game_id": a.game, "items": items, "label": "manual scenario"}
        print("saved", save_sensitivity(run({"game_id": a.game, "items": items}, progress=_log), params))
    elif a.cmd == "scenarios":
        print("saved", auto_scenarios())
    elif a.cmd == "designate":
        from nfl_pickem.v2 import versions
        print(versions.designate(a.season, a.week, a.version))
    return 0


if __name__ == "__main__":
    sys.exit(main())
