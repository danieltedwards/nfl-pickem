"""Command-line interface: python -m nfl_pickem <command> ...

ingest        download/refresh nflverse data (immutable cache + manifest)
build         rebuild processed tables (games, pbp stats, as-of features)
audit-data    data coverage / conflicts / prior-claim verification report
backtest      run a fixed config (original, reduced, champion, baselines) over seasons/weeks
optimize      nested walk-forward search (honest) and/or final champion selection
insample      separately-labelled in-sample target fit on one season
predict       weekly board + five picks (optionally at CBS contest lines)
settle        grade a predicted week once scores are in
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import warnings
from dataclasses import asdict
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from nfl_pickem import paths

warnings.filterwarnings("ignore", category=FutureWarning)


def _range(s: str) -> list[int]:
    if ":" in s:
        a, b = s.split(":")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in s.split(",")]


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=paths.ROOT, text=True).strip()
    except Exception:
        return "unknown"


def new_run(kind: str, cfg: dict) -> tuple[str, "Path"]:
    from nfl_pickem.ingest.sources import manifest_hash
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    chash = hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:10]
    run_id = f"{ts}_{kind}_{chash}"
    d = paths.RUNS / run_id
    d.mkdir(parents=True, exist_ok=True)
    meta = {"run_id": run_id, "kind": kind, "git_commit": _git_commit(), "config_hash": chash,
            "data_manifest_hash": manifest_hash(), "created_utc": ts, "config": cfg, "python": sys.version}
    (d / "run.json").write_text(json.dumps(meta, indent=2, default=str))
    return run_id, d


def load_data(grading_line=None):
    from nfl_pickem.backtest import engine
    F = pd.read_parquet(paths.PROCESSED / "features.parquet")
    g = pd.read_parquet(paths.PROCESSED / "games.parquet")
    return engine.Data.from_frames(F, g, grading_line), g


# ----------------------------------------------------------------------------- commands

def cmd_ingest(a):
    from nfl_pickem.ingest.sources import ingest
    out = ingest(_range(a.seasons), refresh=a.refresh, current_season=a.current)
    missing = [k for k, v in out.items() if v is None]
    print(f"ingested {len(out)} files; unavailable: {missing or 'none'}")


def cmd_build(a):
    from nfl_pickem import data
    from nfl_pickem.features import builder
    from nfl_pickem.ingest import pbp
    paths.ensure_dirs()
    g = data.build_games(data.load_raw_schedules())
    g.to_parquet(paths.PROCESSED / "games.parquet", index=False)
    seasons = _range(a.seasons)
    ts, qs = pbp.build(list(range(min(seasons) - 5, max(seasons) + 1)))
    F = builder.build_all(g, ts, qs, seasons)
    print(f"games={len(g)} team_game_stats={len(ts)} qb_game_stats={len(qs)} features={F.shape}")


def cmd_audit(a):
    from nfl_pickem import report
    path = report.data_audit(a.season)
    print(f"wrote {path}")


def _config(name: str):
    import yaml
    from nfl_pickem.models.weighted import WeightedConfig
    p = paths.CONFIGS / f"{name}.yaml" if not name.endswith((".yaml", ".json")) else paths.ROOT / name
    if name.endswith(".json") or (paths.MODELS / name / "champion.json").exists():
        jp = paths.MODELS / name / "champion.json" if not name.endswith(".json") else paths.ROOT / name
        c = json.loads(jp.read_text())
        return c
    c = yaml.safe_load(p.read_text())
    if c.get("family", "weighted") == "weighted":
        return {"family": "weighted", "config": asdict(WeightedConfig(
            weights=c["weights"], speed=c.get("speed", "m"), residualize=c.get("residualize", False),
            signs=c.get("signs", {}), late_info=c.get("late_info", False), name=c.get("name", name)))}
    return {"family": c["family"], "config": c}


def run_champion(champ: dict, data, seasons, weeks):
    from nfl_pickem import optimize
    from nfl_pickem.backtest import engine
    from nfl_pickem.models.weighted import WeightedConfig
    if champ["family"] == "weighted":
        cache = engine.SignalCache(data)
        return engine.run_weighted(data, cache, WeightedConfig(**champ["config"]), seasons, weeks)
    return optimize.run_regression(data, champ["config"], seasons, weeks)


def cmd_backtest(a):
    from nfl_pickem import report
    from nfl_pickem.backtest import engine
    data, g = load_data()
    seasons, weeks = _range(a.season), tuple(_range(a.weeks)[i] for i in (0, -1))
    if a.config in ("favorites", "underdogs", "home", "away", "random"):
        picks, board = engine.baseline_picks(data, a.config, seasons, weeks, seed=a.seed)
        champ = {"family": "baseline", "config": a.config}
    else:
        champ = _config(a.config)
        picks, board = run_champion(champ, data, seasons, weeks)
    run_id, d = new_run("backtest", {"config": champ, "seasons": seasons, "weeks": weeks, "lock": a.lock,
                                     "grading_line": "nflverse spread_line (closing-line benchmark)"})
    picks.to_csv(d / "picks.csv", index=False)
    board.to_csv(d / "board.csv", index=False)
    md = report.backtest_report(picks, title=f"Backtest {a.config} {a.season} W{a.weeks}", run_id=run_id)
    (d / "report.md").write_text(md)
    print(md[:3000])
    print(f"\nrun saved: {d}")


def cmd_optimize(a):
    from nfl_pickem import optimize, report
    from nfl_pickem.backtest import engine
    data, g = load_data()
    cache = engine.SignalCache(data)
    cfg = {"outer": _range(a.outer) if a.outer else [], "trials": a.trials, "seed": a.seed, "final": a.final,
           "objective": "mean wins/week - 0.25*SD(season means) + 0.05*perfect rate, Weeks 1-14"}
    run_id, d = new_run("optimize", cfg)
    if cfg["outer"]:
        res = optimize.nested(data, cache, cfg["outer"], a.trials, a.seed)
        res["trials"].to_parquet(d / "trials_nested.parquet", index=False)
        res["folds"].to_csv(d / "folds.csv", index=False)
        res["picks"].to_csv(d / "honest_picks.csv", index=False)
        (d / "nested_report.md").write_text(report.nested_report(res, run_id))
        print(res["folds"].drop(columns=["champion"]).to_string())
    if a.final:
        # Final champion for prospective use: same procedure, all completed seasons as inner.
        last = int(data.F[data.y.notna()].season.max())
        inner = list(range(2016, last + 1))
        fe = engine.FastEval(data, inner, (1, 14))
        wt, wbest = optimize.weighted_search(cache, fe, a.trials, a.seed, "final")
        rt, rbest = optimize.regression_search(data, inner, "final")
        wt.assign(stage="final").to_parquet(d / "trials_final_weighted.parquet", index=False)
        rt.assign(stage="final").to_parquet(d / "trials_final_regression.parquet", index=False)
        if wt.value.max() >= rt.value.max():
            champ = {"family": "weighted", "config": asdict(wbest)}
        else:
            champ = {"family": rbest["family"], "config": rbest}
        champ.update({"selected_by": "inner objective on " + f"{inner[0]}-{inner[-1]} W1-14",
                      "inner_objective": float(max(wt.value.max(), rt.value.max())), "run_id": run_id,
                      "selected_utc": datetime.now(timezone.utc).isoformat()})
        out = paths.MODELS / a.name
        out.mkdir(parents=True, exist_ok=True)
        if (out / "champion.json").exists():
            hist = out / "history"
            hist.mkdir(exist_ok=True)
            (out / "champion.json").rename(hist / f"champion_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
        (out / "champion.json").write_text(json.dumps(champ, indent=2, default=str))
        print("final champion:", json.dumps(champ, default=str)[:600])
    print(f"run saved: {d}")


def cmd_insample(a):
    from nfl_pickem import optimize, report
    from nfl_pickem.backtest import engine
    data, g = load_data()
    cache = engine.SignalCache(data)
    weeks = tuple(_range(a.weeks)[i] for i in (0, -1))
    run_id, d = new_run("insample", {"season": a.season, "weeks": weeks, "trials": a.trials, "seed": a.seed,
                                     "label": "IN-SAMPLE target fit (tuned on the evaluated outcomes)"})
    res = optimize.insample_target_fit(data, cache, a.season, a.trials, a.seed, weeks)
    res["trials"].to_parquet(d / "trials_insample.parquet", index=False)
    res["picks"].to_csv(d / "insample_picks.csv", index=False)
    res["other_seasons"].to_csv(d / "insample_config_on_other_seasons.csv", index=False)
    np.save(d / "null_wins.npy", res["null_wins"])
    (d / "best_config.json").write_text(json.dumps(asdict(res["best"]), indent=2))
    md = report.insample_report(res, a.season, a.trials, run_id)
    (d / "insample_report.md").write_text(md)
    print(md[:4000])
    print(f"run saved: {d}")


def cmd_predict(a):
    from nfl_pickem import predict
    path = predict.predict_week(a.season, a.week, a.lines, a.model, refresh=a.refresh)
    print(f"wrote {path}")


def cmd_settle(a):
    from nfl_pickem import predict
    print(predict.settle_week(a.season, a.week))


def main(argv=None):
    p = argparse.ArgumentParser(prog="nfl_pickem")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest"); s.add_argument("--seasons", default="2010:2026"); s.add_argument("--refresh", action="store_true")
    s.add_argument("--current", type=int, default=None, help="season whose files are re-downloaded on --refresh")
    s.set_defaults(fn=cmd_ingest)
    s = sub.add_parser("build"); s.add_argument("--seasons", default="2015:2026"); s.set_defaults(fn=cmd_build)
    s = sub.add_parser("audit-data"); s.add_argument("--season", type=int, default=2026); s.set_defaults(fn=cmd_audit)
    s = sub.add_parser("backtest"); s.add_argument("--season", default="2026"); s.add_argument("--weeks", default="1:14")
    s.add_argument("--config", default="original"); s.add_argument("--lock", default="weekly"); s.add_argument("--seed", type=int, default=0)
    s.set_defaults(fn=cmd_backtest)
    s = sub.add_parser("optimize"); s.add_argument("--outer", default="2022:2026"); s.add_argument("--trials", type=int, default=2000)
    s.add_argument("--seed", type=int, default=42); s.add_argument("--final", action="store_true"); s.add_argument("--name", default="champion")
    s.set_defaults(fn=cmd_optimize)
    s = sub.add_parser("insample"); s.add_argument("--season", type=int, default=2026); s.add_argument("--weeks", default="1:14")
    s.add_argument("--trials", type=int, default=5000); s.add_argument("--seed", type=int, default=7); s.set_defaults(fn=cmd_insample)
    s = sub.add_parser("predict"); s.add_argument("--season", type=int, required=True); s.add_argument("--week", type=int, required=True)
    s.add_argument("--lines", default=None, help="CBS line CSV (data/manual/...)"); s.add_argument("--model", default="champion")
    s.add_argument("--refresh", action="store_true", help="re-download current-season data first"); s.set_defaults(fn=cmd_predict)
    s = sub.add_parser("settle"); s.add_argument("--season", type=int, required=True); s.add_argument("--week", type=int, required=True)
    s.set_defaults(fn=cmd_settle)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
