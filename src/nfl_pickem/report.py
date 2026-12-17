"""Human-readable reports (Markdown, with CSV/JSON alongside)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.backtest.metrics import binom_tail, summary, week_block_bootstrap, weekly_table, wilson
from nfl_pickem.grading import grade_one

TEAM_FIX = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA"}


def _fmt_rec(s: dict) -> str:
    return f"{s['W']}-{s['L']}-{s['P']}"


def _md(df: pd.DataFrame, floatfmt: str = ".3f") -> str:
    d = df.copy()
    for c in d.columns:
        if d[c].dtype.kind == "f":
            d[c] = d[c].map(lambda v: "" if pd.isna(v) else format(v, floatfmt))
    cols = list(d.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in d.itertuples(index=False):
        out.append("| " + " | ".join("" if (isinstance(v, float) and np.isnan(v)) else str(v) for v in r) + " |")
    return "\n".join(out)


def record_block(picks: pd.DataFrame) -> str:
    s = summary(picks)
    lo, hi = week_block_bootstrap(picks) if len(picks) else (np.nan, np.nan)
    return (f"**{_fmt_rec(s)}** ({s['picks']} picks, {s['weeks']} weeks) — accuracy on decided picks "
            f"{s['acc_decided']:.1%} (Wilson 95% {s['wilson_lo']:.1%}–{s['wilson_hi']:.1%}; week-block bootstrap "
            f"{lo:.1%}–{hi:.1%}); one-sided binomial p vs coin = {s['p_value_vs_coin']:.3f}; "
            f"5–0 weeks: {s['perfect_weeks']}; 4–1 weeks: {s['four_one_weeks']}")


def breakdowns(picks: pd.DataFrame) -> str:
    p = picks.copy()
    p["location"] = np.where(p.pick_side == "home", "home", "away")
    p["role"] = np.where(p.pick_spread < 0, "favorite", np.where(p.pick_spread > 0, "underdog", "pick'em"))
    p["spread_bin"] = pd.cut(p.pick_spread.abs(), [-0.1, 3, 6.5, 9.5, 30], labels=["0-3", "3.5-6.5", "7-9.5", "10+"]).astype(str)
    p["conf_bin"] = pd.qcut(p.p_cover.rank(method="first"), 3, labels=["low", "mid", "high"]).astype(str) if len(p) >= 3 else "n/a"
    parts = []
    for col in ["location", "role", "spread_bin", "rank", "conf_bin"]:
        t = p.groupby(col).result.agg(W=lambda r: (r == "W").sum(), L=lambda r: (r == "L").sum(),
                                      P=lambda r: (r == "P").sum()).reset_index()
        t["acc"] = t.W / (t.W + t.L).replace(0, np.nan)
        parts.append(f"**By {col}**\n\n" + _md(t))
    return "\n\n".join(parts)


def picks_table(picks: pd.DataFrame) -> str:
    cols = ["season", "week", "rank", "pick_team", "pick_spread", "home_team", "away_team", "p_cover",
            "exp_home_cover_margin", "cover_margin", "result"]
    cols = [c for c in cols if c in picks.columns]
    return _md(picks[cols].sort_values(["season", "week", "rank"]), ".2f")


def backtest_report(picks: pd.DataFrame, title: str, run_id: str) -> str:
    wt = weekly_table(picks)
    lines = [f"# {title}", "", f"Run `{run_id}` — generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.",
             "Grading line: nflverse `spread_line` (closing-type consensus line; closing-line benchmark).", "",
             "## Record", "", record_block(picks), "", "## Weekly", "", _md(wt), "", "## Breakdowns", "",
             breakdowns(picks), "", "## All picks", "", picks_table(picks)]
    return "\n".join(lines)


def nested_report(res: dict, run_id: str) -> str:
    folds = res["folds"].drop(columns=["champion"])
    picks = res["picks"]
    out = [f"# Nested walk-forward optimisation (honest)", "", f"Run `{run_id}`.", "",
           "For each outer season S the search used only seasons before S; the champion was frozen, then S "
           "Weeks 1–14 was evaluated once.", "", _md(folds), ""]
    for S, p in picks.groupby("season"):
        out += [f"## {S} (held out from its own search)", "", record_block(p), ""]
    out += ["## Pooled outer seasons", "", record_block(picks), "", "## Picks", "", picks_table(picks)]
    return "\n".join(out)


def insample_report(res: dict, season: int, trials: int, run_id: str) -> str:
    p = res["picks"]
    s = summary(p)
    nw = res["null_wins"]
    op = res["other_seasons"]
    t = res["trials"]
    W = t.ua_W.to_numpy()
    out = [f"# IN-SAMPLE target fit — {season} Weeks 1–14 (NOT a held-out result)", "",
           f"Run `{run_id}`. {trials} weighted-model configurations were searched **using {season}'s own outcomes**. "
           "The record below is therefore an optimistic, in-sample fit. It is not what a deployable model would "
           "have produced in real time.", "", "## Best in-sample record", "", record_block(p), "",
           f"Target 46+ wins: {'reached' if s['W'] >= 46 else 'NOT reached'}; ≥2 perfect weeks: "
           f"{'yes' if s['perfect_weeks'] >= 2 else 'no'}.", "",
           "## Selection-bias context", "",
           f"* Across all {len(t)} trials, wins ranged {W.min()}–{W.max()} (median {np.median(W):.0f}).",
           f"* Random five-pick strategies ({len(nw)} sims, no information): median {np.median(nw):.0f} wins, "
           f"95th pct {np.quantile(nw, .95):.0f}, 99th pct {np.quantile(nw, .99):.0f}, max {nw.max()}.",
           f"* Expected max of {trials} independent random strategies ≈ {np.quantile(nw, 1 - 1 / max(trials, 2)):.0f} wins "
           "(the searched configurations are correlated, so this is a rough guide).",
           f"* P(≥46 of 70 | fair coin) = {binom_tail(46, 70):.4f} for ONE pre-specified strategy.", "",
           "## Same configuration applied to other seasons (generalisation check)", ""]
    rows = []
    for S, q in op.groupby("season"):
        ss = summary(q)
        rows.append({"season": S, "record": _fmt_rec(ss), "acc": ss["acc_decided"], "perfect": ss["perfect_weeks"]})
    out += [_md(pd.DataFrame(rows)), "", f"Pooled other seasons: {record_block(op)}", "", "## Configuration", "",
            "```json", json.dumps(res["best"].__dict__, indent=1, default=str), "```", "", "## Picks", "", picks_table(p)]
    return "\n".join(out)


# ----------------------------------------------------------------------------- data audit

def data_audit(season: int) -> str:
    from nfl_pickem.data import load_raw_schedules
    from nfl_pickem.ingest.sources import manifest_hash
    g = pd.read_parquet(paths.PROCESSED / "games.parquet")
    F = pd.read_parquet(paths.PROCESSED / "features.parquet")
    s = g[g.season == season]
    reg = s[s.season_type == "REG"]
    cov = reg.groupby("week").agg(games=("game_id", "size"), completed=("completed", "sum"),
                                  spread=("spread_line", lambda x: x.notna().sum()),
                                  roof_unknown=("roof_kind", lambda x: (x == "unknown").sum()),
                                  kickoff_first=("kickoff_utc", "min")).reset_index()
    teams = sorted(set(reg.home_team) | set(reg.away_team))
    per_team = pd.concat([reg.home_team, reg.away_team]).value_counts()
    out = [f"# Data audit — {season}", "", f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. "
           f"Data manifest hash `{manifest_hash()}`.", "",
           "## Sources", "", "* Schedules/scores/lines/roof/QBs: nflverse `schedules/games.csv` (GitHub release).",
           "* Play-by-play 2010+: nflverse `pbp` releases. Injury reports: nflverse `injuries` (weekly, no timestamp).",
           "* Depth charts 2025+: nflverse `depth_charts` (timestamped daily snapshots).",
           "* NOT available: archived weather forecasts (Open-Meteo/NOAA unreachable from this environment), "
           "timestamped historical line snapshots, CBS contest lines (except those Dan supplied).", "",
           f"## Schedule completeness ({season} regular season)", "",
           f"{len(reg)} games, {len(teams)} teams; games per team: min {per_team.min()}, max {per_team.max()}.", "",
           _md(cov.assign(kickoff_first=cov.kickoff_first.astype(str))), ""]
    # Feature missingness
    xf = F[F.season == season]
    xcols = [c for c in xf.columns if c.startswith("x_")]
    miss = xf[xcols].isna().mean().sort_values(ascending=False).head(8)
    out += ["## Feature coverage", "", f"Max missing share among {len(xcols)} features: "
            + ", ".join(f"{k} {v:.1%}" for k, v in miss.items()), "",
            f"Expected-QB source: {xf.qb_src.value_counts().to_dict()}", "",
            f"Previous-week injury report missing for {xf.inj_prev_missing.mean():.1%} of games (Week 1 by design).", ""]
    # Expected-starter proxy check (retrospective, completed games only)
    done = xf.merge(g[["game_id", "home_qb_id", "away_qb_id", "completed"]], on="game_id")
    done = done[done.completed]
    agree = ((done.home_qb_exp == done.home_qb_id).sum() + (done.away_qb_exp == done.away_qb_id).sum()) / max(2 * len(done), 1)
    out += [f"Expected starting QB at lock matched the actual starter in {agree:.1%} of {season} team-games "
            "(the actual starter is never used as a pre-game input).", ""]
    # Source conflicts for upcoming games: depth-chart QB1 vs schedule's listed QB
    up = s[~s.completed].sort_values("kickoff_utc")
    if len(up):
        from nfl_pickem.features.context import DepthCharts
        dc = DepthCharts([season]).qb1(pd.Timestamp.now(tz="UTC"))
        nxt = up[up.week == up.week.min()]
        rows = []
        for r in nxt.itertuples():
            for side in ("home", "away"):
                t = getattr(r, f"{side}_team")
                sched = getattr(r, f"{side}_qb_name")
                depth = dc.get(t, (None, None))[1]
                if depth and isinstance(sched, str) and depth.split()[-1] not in sched and sched.split()[-1] not in depth:
                    rows.append({"week": r.week, "team": t, "schedule_qb": sched, "depth_chart_qb1": depth})
        out += [f"## Source conflicts — Week {nxt.week.min()} projected QBs", "",
                _md(pd.DataFrame(rows)) if rows else "None found.", ""]
    out += [verify_prior_claims(g), ""]
    text = "\n".join(out)
    p = paths.REPORTS / f"data_audit_{season}.md"
    p.write_text(text)
    return str(p)


def verify_prior_claims(g: pd.DataFrame) -> str:
    out = ["## Verification of prior chat claims (handoff §2)", ""]
    pp = paths.MANUAL / "prior_picks_2026.csv"
    if pp.exists():
        pk = pd.read_csv(pp)
        rows = []
        for r in pk.itertuples():
            team = TEAM_FIX.get(r.team, r.team)
            m = g[(g.season == r.season) & (g.week == r.week) & ((g.home_team == team) | (g.away_team == team))]
            if m.empty:
                rows.append({"week": r.week, "pick": f"{r.team} {r.reported_line:+g}", "found": "NO"})
                continue
            x = m.iloc[0]
            home = x.home_team == team
            pts, opp = (x.home_score, x.away_score) if home else (x.away_score, x.home_score)
            mkt = x.home_spread if home else -x.home_spread
            rows.append({"week": r.week, "pick": f"{r.team} {r.reported_line:+g}", "opponent": x.away_team if home else x.home_team,
                         "score": f"{pts:.0f}-{opp:.0f}", "market_line": f"{mkt:+g}",
                         "result_at_reported_line": grade_one(pts, opp, r.reported_line),
                         "result_at_market_line": grade_one(pts, opp, mkt), "reported": r.reported_result,
                         "matches": "yes" if grade_one(pts, opp, r.reported_line) == r.reported_result else "NO"})
        out += ["### Original Week 13–14 selections", "", _md(pd.DataFrame(rows)), ""]
    pb = paths.MANUAL / "prior_partial_backtest_2026.csv"
    if pb.exists():
        b = pd.read_csv(pb)
        rows = []
        for r in b.itertuples():
            res = []
            for t in r.teams.split():
                team = TEAM_FIX.get(t, t)
                m = g[(g.season == r.season) & (g.week == r.week) & ((g.home_team == team) | (g.away_team == team))]
                if m.empty:
                    res.append("?")
                    continue
                x = m.iloc[0]
                home = x.home_team == team
                pts, opp = (x.home_score, x.away_score) if home else (x.away_score, x.home_score)
                res.append(grade_one(pts, opp, x.home_spread if home else -x.home_spread))
            W, L, P = res.count("W"), res.count("L"), res.count("P")
            rows.append({"week": r.week, "teams": r.teams, "graded_at_market": "".join(res), "market_WLP": f"{W}-{L}-{P}",
                         "reported_WLP": f"{r.reported_W}-{r.reported_L}-{r.reported_P}",
                         "matches": "yes" if (W, L, P) == (r.reported_W, r.reported_L, r.reported_P) else "NO"})
        t = pd.DataFrame(rows)
        tot = [sum(int(x.split("-")[i]) for x in t.market_WLP) for i in range(3)]
        out += ["### Previously reported partial backtest (teams only; graded at nflverse market line)", "",
                "Lines used in the chat were not recorded, so each team is graded at the nflverse line.", "",
                _md(t), "", f"Market-line total: {tot[0]}-{tot[1]}-{tot[2]} (reported 31-31-3).", ""]
    return "\n".join(out)


# ----------------------------------------------------------------------------- final report

def final_report(nested_dir: str, insample_dir: str | None, board_md: str | None, season: int = 2026,
                 weeks=(1, 14)) -> str:
    from pathlib import Path

    from nfl_pickem.backtest import engine
    from nfl_pickem.cli import _config, load_data, run_champion
    data, g = load_data()
    nd = Path(nested_dir)
    folds = pd.read_csv(nd / "folds.csv")
    honest = pd.read_csv(nd / "honest_picks.csv")
    tgt = honest[honest.season == season]
    st = summary(tgt)
    out = [f"# NFL Pick'em ATS engine — final report", "",
           f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Target: Weeks {weeks[0]}–{weeks[1]} of {season}, "
           "five distinct games per week (70 picks). Grading line: nflverse `spread_line` (closing-type consensus); "
           "CBS contest lines were not archived, so all historical records are a closing-line benchmark.", "",
           "## Direct answers", "",
           f"* **Honest held-out record for {season} W1–14 (nested walk-forward, champion chosen only from 2016–{season - 1}):** "
           f"{_fmt_rec(st)}, {st['perfect_weeks']} perfect week(s). 46+ wins: {'yes' if st['W'] >= 46 else 'no'}; "
           f"≥2 perfect weeks: {'yes' if st['perfect_weeks'] >= 2 else 'no'}."]
    if insample_dir:
        ip = pd.read_csv(Path(insample_dir) / "insample_picks.csv")
        si = summary(ip)
        out.append(f"* **Retrospective best fit (IN-SAMPLE, tuned on {season}'s own outcomes):** {_fmt_rec(si)}, "
                   f"{si['perfect_weeks']} perfect week(s). 46+ wins: {'yes' if si['W'] >= 46 else 'no'}; ≥2 perfect "
                   f"weeks: {'yes' if si['perfect_weeks'] >= 2 else 'no'}. This is not a deployable historical result.")
    pooled = summary(honest)
    out += [f"* **Pooled honest outer seasons {honest.season.min()}–{honest.season.max()}:** {record_block(honest)}.",
            "* **Prospective generalisation remains unknown.** The only clean test is the live tracker from Week 15 on.", "",
            "## Honest nested walk-forward results", "",
            _md(folds.drop(columns=["champion", "inner_obj_weighted", "inner_obj_regression"]).assign(
                record=lambda d: d.W.astype(str) + "-" + d.L.astype(str) + "-" + d.P.astype(str))[
                ["outer_season", "inner_seasons", "champion_family", "record", "perfect", "weighted_best_outer",
                 "regression_best_outer"]]), "",
            "Inner-search objective vs out-of-sample result shows the overfitting gap: the best of 2,000 weighted "
            "configurations reaches ~60% on the seasons it was tuned on and regresses toward ~50% on the next season.", ""]
    # Benchmarks
    rows = []
    def add(name, picks):
        a = summary(picks[picks.season == season])
        b = summary(picks)
        rows.append({"model": name, f"{season} W1-14": _fmt_rec(a), f"{season} 5-0 wks": a["perfect_weeks"],
                     "2016-2026 W1-14": _fmt_rec(b), "2016-26 acc": b["acc_decided"]})
    seasons = list(range(2016, season + 1))
    for c in ("original", "reduced", "original_late_info"):
        p, _ = run_champion(_config(c), data, seasons, weeks)
        add({"original": "Original 20-factor (frozen)", "reduced": "Reduced-feature reconstruction",
             "original_late_info": "Original + current-week injuries (sensitivity)"}[c], p)
    for k in ("favorites", "underdogs", "home", "away"):
        p, _ = engine.baseline_picks(data, k, seasons, weeks)
        add(f"Baseline: {k}", p)
    wins, perf = engine.random_distribution(data, [season], weeks, sims=10000, seed=42)
    out += ["## Benchmarks", "", _md(pd.DataFrame(rows)), "",
            f"Random five-pick strategy on {season} W1–14 (10,000 sims): median {np.median(wins):.0f} wins, "
            f"5th–95th pct {np.quantile(wins, .05):.0f}–{np.quantile(wins, .95):.0f}, P(≥46) = {(wins >= 46).mean():.4f}, "
            f"mean perfect weeks {perf.mean():.2f}, P(≥2 perfect) = {(perf >= 2).mean():.3f}.", "",
            f"Exact binomial for one pre-specified strategy: P(≥46/70) = {binom_tail(46, 70):.4f}; "
            f"P(5–0 in a week) = 1/32 (ignoring pushes).", ""]
    out += ["## Honest 2026 picks (held-out champion)", "", record_block(tgt), "", picks_table(tgt), ""]
    if insample_dir:
        out += [f"## In-sample report", "", f"See `{insample_dir}/insample_report.md`.", ""]
    if board_md:
        out += ["## Current week board", "", f"See `{board_md}`.", ""]
    text = "\n".join(out)
    p = paths.REPORTS / "FINAL_REPORT.md"
    p.write_text(text)
    return str(p)
