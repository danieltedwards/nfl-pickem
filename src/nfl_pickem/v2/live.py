"""V2 weekly board, prospective tracker and settlement.

The board is read from the walk-forward outputs (`artifacts/v2/final_<engine>.parquet`), so the live week is
scored by exactly the code path that produced the historical record. Picks are frozen to
`artifacts/v2/live/` before kickoff; settlement grades them later from raw nflverse scores at the line
recorded at pick time. V1 (frozen) picks for the same week are tracked side by side.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.v2 import evaluate as V
from nfl_pickem.v2.report import NAMES
from nfl_pickem.v2.run import DEV, OUT
from nfl_pickem.v2.stats import V2

LIVE = OUT / "live"
TRACKER = LIVE / "prospective_tracker.csv"
V1_LIVE = paths.ARTIFACTS / "live"
CHAMPION = "10_ensemble"


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def _dev_brier(c: pd.DataFrame) -> float:
    b = V.brier_by_season(c[c.season.isin(DEV)])
    return float(b.mean())


def week_board(season: int, week: int, now: pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    now = now or _now()
    games = pd.read_parquet(V2 / "games.parquet")
    g = games[(games.season == season) & (games.week == week)].set_index("game_id")
    rows, picks, skill = [], [], {}
    for eng in NAMES:
        c = pd.read_parquet(OUT / f"final_{eng}.parquet")
        skill[eng] = _dev_brier(c)
        w = c[(c.season == season) & (c.week == week)].copy()
        if w.empty:
            continue
        w["kickoff_utc"] = w.game_id.map(g.kickoff_utc)
        w["started"] = pd.to_datetime(w.kickoff_utc, utc=True) <= now
        w["engine"] = eng
        rows.append(w)
        p = V.top_picks(w[~w.started])
        picks.append(p.assign(engine=eng))
    if not rows:
        raise SystemExit(f"No V2 predictions for {season} W{week}: run `python -m nfl_pickem.v2 run` after `build`.")
    board = pd.concat(rows, ignore_index=True)
    board["home_team"] = board.game_id.map(g.home_team)
    board["away_team"] = board.game_id.map(g.away_team)
    board["home_spread"] = -board.line
    board["proj_home_spread"] = -board.mu  # the engine's own line for the home team
    board["pick_side"] = np.where(board.p_home >= board.p_away, "home", "away")
    board["pick_team"] = np.where(board.pick_side == "home", board.home_team, board.away_team)
    board["pick_spread"] = np.where(board.pick_side == "home", board.home_spread, -board.home_spread)
    board["exp_cover_margin"] = np.where(board.pick_side == "home", board.ecm, -board.ecm)
    board["p_cover"] = np.where(board.pick_side == "home", board.p_home, board.p_away)
    pk = pd.concat(picks, ignore_index=True)
    pk = pk.merge(board[["engine", "game_id", "home_team", "away_team", "home_spread", "pick_team", "pick_spread",
                         "exp_cover_margin", "proj_home_spread"]], on=["engine", "game_id"], how="left")
    meta = {"season": season, "week": week, "generated_utc": now.isoformat(), "champion": CHAMPION,
            "dev_brier": {k: round(v, 5) for k, v in skill.items()},
            "champion_has_dev_skill": bool(skill[CHAMPION] < 0.25),
            "started_games_excluded": sorted(board.loc[board.started, "game_id"].unique().tolist()),
            "line_source": "nflverse consensus spread_line at build time (not the CBS contest line)"}
    return board, pk, meta


def _v1_picks(season: int, week: int) -> pd.DataFrame | None:
    f = V1_LIVE / f"picks_{season}_w{week:02d}.csv"
    if not f.exists():
        return None
    p = pd.read_csv(f)
    return p[p.selected_rank.notna()].sort_values("selected_rank")


def markdown(board: pd.DataFrame, pk: pd.DataFrame, meta: dict) -> str:
    s, w = meta["season"], meta["week"]
    L = [f"# V2 board — {s} Week {w}", "",
         f"Generated {meta['generated_utc']}. Lines: {meta['line_source']}. If your contest line differs by half a point "
         "or more, re-check the pick at your line.", ""]
    if not meta["champion_has_dev_skill"]:
        L += ["> **No engine has demonstrated skill.** The ensemble's development-period (2016–2024, mean of season) Brier is "
              f"{meta['dev_brier'][CHAMPION]:.5f}, not below the coin-flip 0.25000. These picks are the best the system can "
              "rank, but the evidence says to expect roughly 50–54% against the spread, not 46/70.", ""]
    hi = pk[(pk.engine == CHAMPION) & (pk.p_cover > 0.6)]
    if len(hi):
        L += [f"> **Calibration warning:** {', '.join(f'{t} {sp:+g}' for t, sp in zip(hi.pick_team, hi.pick_spread))} shows "
              "P(cover) above 0.60. Historically (2016–2026), ensemble predictions above 0.60 covered only 49% of the time "
              "(142 games), so treat these as overconfident, not as locks.", ""]
    if meta["started_games_excluded"]:
        L += [f"Excluded (already kicked off): {', '.join(meta['started_games_excluded'])}", ""]
    ch = pk[pk.engine == CHAMPION].sort_values("rank")
    L += ["## Champion picks (10 Ensemble)", "", "| rank | pick | line | exp. cover margin | P(cover) | engine disagreement SD | kickoff UTC |",
          "|---|---|---|---|---|---|---|"]
    bd = board[board.engine == CHAMPION].set_index("game_id")
    for r in ch.itertuples():
        L.append(f"| {r.rank} | **{r.pick_team} {r.pick_spread:+g}** | {r.away_team} @ {r.home_team} | {r.exp_cover_margin:+.2f} | "
                 f"{r.p_cover:.3f} | {bd.model_disagreement_sd.get(r.game_id, float('nan')):.2f} | {r.kickoff_utc} |")
    v1 = _v1_picks(s, w)
    if v1 is not None:
        L += ["", "## V1 (frozen) picks for comparison", "", "| rank | pick | P(cover) |", "|---|---|---|"]
        for r in v1.itertuples():
            L.append(f"| {int(r.selected_rank)} | {r.pick_team} {r.pick_spread:+g} | {r.p_cover:.3f} |")
    L += ["", "## Every engine's top five", "", "| engine | dev Brier | 1 | 2 | 3 | 4 | 5 |", "|---|---|---|---|---|---|---|"]
    for eng, name in NAMES.items():
        t = pk[pk.engine == eng].sort_values("rank")
        cells = [f"{r.pick_team} {r.pick_spread:+g} ({r.p_cover:.2f})" for r in t.itertuples()]
        L.append(f"| {name} | {meta['dev_brier'][eng]:.5f} | " + " | ".join(cells + [""] * (5 - len(cells))) + " |")
    cnt = pk.groupby(["pick_team", "pick_spread"]).engine.count().sort_values(ascending=False)
    L += ["", "How many of the 10 engines have each side in their top five: " +
          ", ".join(f"{t} {sp:+g} ×{n}" for (t, sp), n in cnt.items()), ""]
    L += ["## Every game, every engine", "",
          "Projected spread = the engine's own home line. Exp. cover margin and P(cover) are for the side the engine favours.", "",
          "| game | market home line | engine | proj. home line | side | exp. cover | P(cover) | SD |", "|---|---|---|---|---|---|---|---|"]
    for gid, d in board.sort_values(["kickoff_utc", "game_id"]).groupby("game_id", sort=False):
        for r in d.itertuples():
            L.append(f"| {r.away_team} @ {r.home_team}{' (started)' if r.started else ''} | {r.home_spread:+g} | {NAMES[r.engine]} | "
                     f"{r.proj_home_spread:+.1f} | {r.pick_team} {r.pick_spread:+g} | {r.exp_cover_margin:+.2f} | {r.p_cover:.3f} | {r.sd:.1f} |")
    return "\n".join(L) + "\n"


def predict(season: int, week: int, now: pd.Timestamp | None = None, note: str = "") -> tuple[str, str]:
    """Write a NEW immutable prediction version (never overwrites). Returns (markdown, version_id)."""
    from nfl_pickem.v2 import versions
    board, pk, meta = week_board(season, week, now)
    meta["lock_utc"] = str(pd.to_datetime(board.kickoff_utc, utc=True).min())
    meta["source"], meta["note"] = "predict", note
    md = markdown(board, pk, meta)
    gen = pd.Timestamp(meta["generated_utc"])
    vid = versions.write_version(season, week, {"board.csv": board.to_csv(index=False),
                                                "picks.csv": pk.assign(frozen_utc=meta["generated_utc"]).to_csv(index=False),
                                                "board.md": md}, gen, meta)
    LIVE.mkdir(parents=True, exist_ok=True)
    (LIVE / f"board_{season}_w{week:02d}.md").write_text(md)  # convenience copy of the latest version
    return md, vid


def official_picks(season: int, week: int) -> tuple[pd.DataFrame, str]:
    from nfl_pickem.v2 import versions
    vid = versions.official(season, week)
    if vid is None:
        legacy = LIVE / f"picks_{season}_w{week:02d}.csv"
        if legacy.exists():
            return pd.read_csv(legacy), "legacy"
        raise FileNotFoundError(f"no prediction version for {season} W{week}")
    return versions.read(season, week, vid), vid


def latest_games() -> pd.DataFrame:
    """Freshest scores available: raw cached nflverse schedules if present, else the processed V2 games."""
    from nfl_pickem import data as data_mod
    try:
        return data_mod.build_games(data_mod.load_raw_schedules())
    except FileNotFoundError:
        return pd.read_parquet(V2 / "games.parquet")


def settle(season: int, week: int) -> str:
    """Grade frozen V2 picks (all engines) and V1 frozen picks from raw nflverse scores; update the tracker."""
    from nfl_pickem import data as data_mod
    stamp = f"{season}_w{week:02d}"
    games = latest_games().set_index("game_id")
    v2, vid = official_picks(season, week)
    rows = [v2.assign(version="V2", home_spread_at_pick=v2.home_spread)[
        ["version", "engine", "season", "week", "rank", "game_id", "pick_side", "pick_team", "pick_spread",
         "home_spread_at_pick", "p_cover", "frozen_utc"]]]
    v1 = _v1_picks(season, week)
    if v1 is not None:
        rows.append(pd.DataFrame({"version": "V1", "engine": "v1_champion", "season": season, "week": week,
                                  "rank": v1.selected_rank.astype(int), "game_id": v1.game_id, "pick_side": v1.pick_side,
                                  "pick_team": v1.pick_team, "pick_spread": v1.pick_spread,
                                  "home_spread_at_pick": v1.home_spread, "p_cover": v1.p_cover,
                                  "frozen_utc": v1.lock_utc}))
    t = pd.concat(rows, ignore_index=True)
    hm = t.game_id.map(games.home_margin)
    hcm = hm + t.home_spread_at_pick
    m = np.where(t.pick_side == "home", hcm, -hcm)
    t["pick_cover_margin"] = m
    t["result"] = np.where(np.isnan(m), "", np.where(m > 0, "W", np.where(m < 0, "L", "P")))
    t["version_id"] = np.where(t.version == "V2", vid, "v1_frozen")
    t["settled_utc"] = np.where(t.result != "", datetime.now(timezone.utc).isoformat(), "")
    old = pd.read_csv(TRACKER) if TRACKER.exists() else pd.DataFrame()
    if len(old):
        old = old[~((old.season == season) & (old.week == week))]
    tr = pd.concat([old, t], ignore_index=True)
    tr.to_csv(TRACKER, index=False)
    out = [f"{season} Week {week} (unsettled picks: {(t.result == '').sum()})"]
    for (ver, eng), d in tr.groupby(["version", "engine"]):
        wk = d[(d.season == season) & (d.week == week)].result.value_counts()
        tot = d.result.value_counts()
        out.append(f"  {ver} {NAMES.get(eng, eng)}: week {wk.get('W', 0)}-{wk.get('L', 0)}-{wk.get('P', 0)}; "
                   f"prospective total {tot.get('W', 0)}-{tot.get('L', 0)}-{tot.get('P', 0)}")
    return "\n".join(out)
