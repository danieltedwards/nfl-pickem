"""Assemble audits + comparative report from saved V2 outputs."""
from __future__ import annotations

import json

import pandas as pd

from nfl_pickem.v2 import audit, evaluate as V, report
from nfl_pickem.v2.run import DEV, OUT, VALID
from nfl_pickem.v2.stats import V2

ENGINES = list(report.NAMES)


def load_chosen() -> dict:
    return {n: pd.read_parquet(OUT / f"final_{n}.parquet") for n in ENGINES}


def run() -> str:
    games = pd.read_parquet(V2 / "games.parquet")
    F = pd.read_parquet(V2 / "features_v2.parquet")
    chosen = load_chosen()
    seasons = DEV + VALID
    # ---- audits
    sign = audit.spread_sign(games)
    sched = audit.schedules(games, range(2012, 2027))
    ts = audit.timestamps(F, games)
    rank_fail, grade_fail, n_picks = [], [], 0
    for n, c in chosen.items():
        d = c[c.season.isin(seasons) & c.week.between(1, 14)]
        p = V.top_picks(d)
        n_picks += len(p)
        rf = audit.rankings(p, d)
        gf = audit.grading(p)
        if len(rf):
            rank_fail.append(rf.assign(engine=n))
        if len(gf):
            grade_fail.append(gf.assign(engine=n))
    audits = (f"* Spread sign: {sign['games_checked']} games with moneylines; moneyline favourite disagreed with the spread "
              f"favourite in **{sign['moneyline_vs_spread_disagreements']}** (examples: {sign['disagreement_examples']}). "
              f"Cover margin recomputed from the raw file for {sign['cover_margin_games']} games: "
              f"**{sign['cover_margin_recompute_mismatches']}** mismatches.\n"
              f"* Schedules 2012–2026: teams with a game twice in one week: {int(sched.team_twice_in_a_week.sum())}; duplicate game ids: "
              f"{int(sched.duplicate_game_ids.sum())}; non-contiguous week numbering: {int((~sched.weeks_contiguous).sum())} seasons; "
              f"games per team range {sched.min_games_per_team.min()}–{sched.max_games_per_team.max()}.\n"
              f"* Timestamps: rows with lock after kickoff: **{ts['rows_with_lock_after_kickoff']}**; non-monotonic locks: "
              f"{ts['non_monotonic_locks']}; same-week games in progress at lock: {ts['same_week_games_in_progress_at_lock']}.\n"
              f"* Rankings: {n_picks} picks across 10 engines re-derived from full boards: **{sum(len(x) for x in rank_fail)}** failures.\n"
              f"* Grading: every pick re-graded from raw nflverse scores with separate arithmetic: **{sum(len(x) for x in grade_fail)}** mismatches.\n"
              "* Leakage: `tests/test_asof.py` and `tests/test_v2.py` scramble future scores and stats and confirm features are unchanged.")
    sched.to_csv(OUT / "audit_schedules.csv", index=False)
    abl = pd.read_csv(OUT / "ablation_ridge.csv")
    abl_t = abl[["group", "ridge_delta_mean", "t_stat", "seasons_improved_by_removal", "remove"]].copy()
    abl_t["ridge_delta_mean"] = abl_t.ridge_delta_mean.map(lambda v: f"{v:+.6f}")
    early = pd.read_csv(OUT / "early_line_experiment.csv")
    sel = pd.read_csv(OUT / "nested_hp_selection.csv")
    selsum = sel.groupby("engine").selected.agg(lambda s: ", ".join(f"{k}×{v}" for k, v in s.value_counts().items())).reset_index()
    ew = pd.read_csv(OUT / "ensemble_weights_by_season.csv")
    extras = {
        "Ablation (market-ridge, development seasons 2019–2024; negative delta = removing the group improved Brier)":
            "Rule: remove if removal improves Brier in ≥4 of 6 seasons and on average. No effect is statistically significant "
            "(|t| < 2), so these decisions are weak.\n\n" + report._md(abl_t),
        "Early-line experiment 2016–2020 (feature AND grading line = earlier-week snapshot; CLV vs close)":
            "Hyper-parameters fixed in advance (mid-grid), not tuned on these results. CLV = points the market moved toward "
            "the pick between the early snapshot and the close.\n\n" + report._md(early),
        "Nested hyper-parameter selection (how often each config was chosen, seasons 2015–2026)": selsum,
        "Ensemble membership and weights by season": ew.round(3),
        "Audits": audits,
    }
    return report.write(chosen, games, extras)


if __name__ == "__main__":
    print(run())
