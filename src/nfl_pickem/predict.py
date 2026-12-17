"""Weekly board, five picks, CBS-line workflow and settlement."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import canon

LIVE = paths.ARTIFACTS / "live"


def load_cbs_lines(path: str | Path, season: int, week: int, games: pd.DataFrame) -> pd.DataFrame:
    """Validate a manual CBS line CSV and snapshot it immutably. Returns game_id, home_spread, captured_at_utc."""
    d = pd.read_csv(path)
    need = {"season", "week", "home_spread", "away_spread", "captured_at_utc"}
    miss = need - set(d.columns)
    if miss:
        raise ValueError(f"CBS line file missing columns: {sorted(miss)}")
    d = d[(d.season == season) & (d.week == week)].copy()
    if d.empty:
        raise ValueError("no rows for this season/week in the CBS line file")
    bad = d[(d.home_spread + d.away_spread).abs() > 1e-9]
    if len(bad):
        raise ValueError(f"home_spread and away_spread must be opposite signs:\n{bad}")
    d["captured_at_utc"] = pd.to_datetime(d.captured_at_utc, utc=True)
    if d.captured_at_utc.isna().any():
        raise ValueError("captured_at_utc must be a valid UTC timestamp for every row")
    wk = games[(games.season == season) & (games.week == week)]
    if "game_id" not in d or d.game_id.isna().any():
        d["home_team"] = d.home_team.map(canon)
        d["away_team"] = d.away_team.map(canon)
        d = d.merge(wk[["game_id", "home_team", "away_team"]], on=["home_team", "away_team"], how="left",
                    suffixes=("_x", ""))
        if d.game_id.isna().any():
            raise ValueError(f"could not match games:\n{d[d.game_id.isna()][['home_team', 'away_team']]}")
    if d.game_id.duplicated().any():
        raise ValueError("duplicate games in CBS line file")
    snap = paths.MANUAL / "snapshots"
    snap.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, snap / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{Path(path).name}")
    return d[["game_id", "home_spread", "captured_at_utc"]]


def _champion(model: str) -> dict:
    p = paths.MODELS / model / "champion.json"
    if not p.exists():
        raise FileNotFoundError(f"{p} not found: run `python -m nfl_pickem optimize --final` first")
    return json.loads(p.read_text())


def predict_week(season: int, week: int, lines: str | None = None, model: str = "champion",
                 refresh: bool = False, now: pd.Timestamp | None = None) -> str:
    from nfl_pickem import data as data_mod
    from nfl_pickem.backtest import engine
    from nfl_pickem.cli import run_champion
    from nfl_pickem.features import builder
    from nfl_pickem.ingest import pbp
    from nfl_pickem.ingest.sources import ingest
    from nfl_pickem.models.groups import ORIGINAL_WEIGHTS
    from nfl_pickem.models.weighted import WeightedConfig

    now = now or pd.Timestamp.now(tz="UTC")
    if refresh:
        ingest([season], refresh=True, current_season=season)
        pbp.build(list(range(2010, season + 1)))
    games = data_mod.build_games(data_mod.load_raw_schedules())
    games.to_parquet(paths.PROCESSED / "games.parquet", index=False)
    line_src = "nflverse consensus (spread_line)"
    line_time = None
    cbs = None
    if lines:
        # The model is scored at the market line (as in training); the expected cover margin is then
        # shifted by the point difference to the contest line and probabilities are recomputed there.
        cbs = load_cbs_lines(lines, season, week, games)
        line_src = f"CBS contest line ({Path(lines).name}); model scored at market line then repriced"
        line_time = str(cbs.captured_at_utc.max())
    wk = games[(games.season == season) & (games.week == week) & (games.season_type == "REG")]
    if wk.empty:
        raise ValueError(f"no games for {season} week {week}")
    first_kick = wk.kickoff_utc.min()
    lock = first_kick if now <= first_kick else now
    eligible = wk[wk.kickoff_utc > now]
    ts = pd.read_parquet(paths.PROCESSED / "team_game_stats.parquet")
    qs = pd.read_parquet(paths.PROCESSED / "qb_game_stats.parquet")
    Fw = builder.build_all(games, ts, qs, [season], weeks=(week, week), save=False, lock_override=lock)
    F = pd.read_parquet(paths.PROCESSED / "features.parquet")
    F = pd.concat([F[~((F.season == season) & (F.week == week))], Fw], ignore_index=True)
    data = engine.Data.from_frames(F, games)
    champ = _champion(model)
    picks, board = run_champion(champ, data, [season], (week, week))
    board["market_home_spread"] = board.home_spread
    if cbs is not None:
        board = reprice(board, cbs)
    # Transparent original 20-factor scores for every game (display / comparison only)
    cache = engine.SignalCache(data)
    _, oboard = engine.run_weighted(data, cache, WeightedConfig(ORIGINAL_WEIGHTS), [season], (week, week))
    ocols = {c: "o_" + c[2:] for c in oboard.columns if c.startswith("f_")}
    board = board.merge(oboard[["game_id", "score"] + list(ocols)].rename(columns={"score": "original_20f_score", **ocols}),
                        on="game_id", how="left")
    board = board.merge(Fw[["game_id", "home_qb_exp", "away_qb_exp", "qb_src", "home_qb_change", "away_qb_change",
                            "late_home_qb_listed_out", "late_away_qb_listed_out", "roof_kind", "venue_clim_temp"]],
                        on="game_id", how="left")
    names = _qb_names(games)
    board["home_qb"] = board.home_qb_exp.map(names)
    board["away_qb"] = board.away_qb_exp.map(names)
    sched = games.set_index("game_id")
    def conflict(r, side):
        sq = sched.at[r.game_id, f"{side}_qb_name"]
        eq = getattr(r, f"{side}_qb")
        if isinstance(sq, str) and isinstance(eq, str) and sq.split()[-1] not in eq and eq.split()[-1] not in sq:
            return f"{getattr(r, side + '_team')} QB source conflict: depth chart {eq} vs schedule {sq}"
        return ""
    board["qb_conflict"] = ["; ".join(x for x in (conflict(r, "home"), conflict(r, "away")) if x) for r in board.itertuples()]
    board["eligible"] = board.game_id.isin(eligible.game_id)
    board["line_source"] = line_src
    elig = board[board.eligible].copy()
    from nfl_pickem.backtest.selection import select_week
    top = select_week(elig, 5)
    board["selected_rank"] = board.game_id.map(top.set_index("game_id")["rank"])
    board = board.sort_values(["selected_rank", "confidence"], ascending=[True, False], na_position="last")
    LIVE.mkdir(parents=True, exist_ok=True)
    stamp = f"{season}_w{week:02d}"
    meta = {"season": season, "week": week, "generated_utc": now.isoformat(), "lock_utc": str(lock),
            "first_kickoff_utc": str(first_kick), "line_source": line_src, "line_captured_utc": line_time,
            "model": champ, "eligible_games": int(len(elig)), "excluded_started": int(len(wk) - len(eligible))}
    board.to_csv(LIVE / f"board_{stamp}.csv", index=False)
    top_rows = board[board.selected_rank.notna()]
    top_rows.to_csv(LIVE / f"picks_{stamp}.csv", index=False)
    (LIVE / f"meta_{stamp}.json").write_text(json.dumps(meta, indent=2, default=str))
    md = board_markdown(board, meta)
    out = LIVE / f"board_{stamp}.md"
    out.write_text(md)
    return str(out)


def reprice(board: pd.DataFrame, cbs: pd.DataFrame, sigma: float | None = None) -> pd.DataFrame:
    """Move each game's expected home cover margin to the contest line and recompute probabilities."""
    from nfl_pickem.backtest.selection import SIGMA_DEFAULT, p_cover_from_margin
    b = board.copy()
    hs = b.game_id.map(cbs.set_index("game_id").home_spread)
    m = hs.notna()
    delta = (hs - b.home_spread).where(m, 0.0)
    b["exp_home_cover_margin"] = b.exp_home_cover_margin + delta
    b.loc[m, "home_spread"] = hs[m]
    b.loc[m, "spread_line"] = -hs[m]
    ph, pp, pa = p_cover_from_margin(b.exp_home_cover_margin.to_numpy(), sigma or SIGMA_DEFAULT,
                                     (b.home_spread % 1 == 0).to_numpy())
    b["p_home_cover"], b["p_push"], b["p_away_cover"] = ph, pp, pa
    b["pick_side"] = np.where(ph >= pa, "home", "away")
    b["pick_team"] = np.where(b.pick_side == "home", b.home_team, b.away_team)
    b["pick_spread"] = np.where(b.pick_side == "home", b.home_spread, -b.home_spread)
    b["p_cover"] = np.where(b.pick_side == "home", ph, pa)
    b["confidence"] = np.abs(ph - pa)
    b["line_from_contest"] = m
    return b


def _qb_names(games: pd.DataFrame) -> dict:
    m = {}
    for side in ("home", "away"):
        d = games[[f"{side}_qb_id", f"{side}_qb_name"]].dropna()
        m.update(dict(zip(d[f"{side}_qb_id"], d[f"{side}_qb_name"])))
    from nfl_pickem.features.context import DepthCharts
    dc = DepthCharts([int(games.season.max())])
    if dc.df is not None:
        m.update(dict(zip(dc.df.gsis_id, dc.df.player_name)))
    return m


def board_markdown(board: pd.DataFrame, meta: dict) -> str:
    from nfl_pickem.models.groups import ORIGINAL_WEIGHTS
    fam = meta["model"].get("family")
    L = [f"# Week {meta['week']} {meta['season']} — five strongest ATS selections", "",
         f"Generated {meta['generated_utc'][:16]} UTC. Lock {meta['lock_utc'][:16]} UTC. Lines: {meta['line_source']}"
         + (f" (captured {meta['line_captured_utc']})" if meta.get("line_captured_utc") else "") + ".",
         f"Model: champion `{fam}` selected by {meta['model'].get('selected_by', '?')}. "
         f"Eligible games: {meta['eligible_games']} (excluded already-started: {meta['excluded_started']}).", "",
         "Ranking = P(cover) minus P(lose) for the chosen side (integer lines lose a little to push risk).", "",
         "> Probabilities are model estimates, calibrated only loosely on history; the engine's honest held-out "
         "accuracy is close to 50%. These are not guaranteed winners.", "",
         "## Picks", "", "| # | Pick | Line | Opponent | P(cover) | Exp. cover margin | 20-factor score | QBs (expected) | Kickoff (UTC) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in board[board.selected_rank.notna()].itertuples():
        opp = r.away_team if r.pick_side == "home" else r.home_team
        at = "vs" if r.pick_side == "home" else "@"
        em = r.exp_home_cover_margin if r.pick_side == "home" else -r.exp_home_cover_margin
        L.append(f"| {int(r.selected_rank)} | **{r.pick_team}** | {r.pick_spread:+g} | {at} {opp} | {r.p_cover:.3f} | "
                 f"{em:+.2f} | {r.original_20f_score:.1f} | {r.away_qb} @ {r.home_qb} | {str(r.kickoff_utc)[:16]} |")
    L += ["", "## All games (ranked by confidence)", "",
          "| Game | Home line | Model side | P(cover) | Eligible | 20-factor score (home view) | Top original-factor signals (home +) | Flags |",
          "|---|---|---|---|---|---|---|---|"]
    fcols = [c for c in board.columns if c.startswith("o_")]
    for r in board.itertuples():
        sig = []
        if fcols:
            vals = {c[2:]: getattr(r, c) for c in fcols if not pd.isna(getattr(r, c))}
            top = sorted(vals.items(), key=lambda kv: -abs(kv[1] * ORIGINAL_WEIGHTS.get(kv[0], 0)))[:3]
            sig = [f"{k} {v:+.2f}" for k, v in top]
        flags = [r.qb_conflict] if isinstance(r.qb_conflict, str) and r.qb_conflict else []
        if r.home_qb_change == 1:
            flags.append(f"{r.home_team} QB change")
        if r.away_qb_change == 1:
            flags.append(f"{r.away_team} QB change")
        if r.late_home_qb_listed_out == 1 or r.late_away_qb_listed_out == 1:
            flags.append("expected QB on injury report (Out/Doubtful)")
        if r.roof_kind == "retractable":
            flags.append("retractable roof (open/closed unknown)")
        if not pd.isna(r.venue_clim_temp) and r.venue_clim_temp <= 40:
            flags.append(f"cold climatology {r.venue_clim_temp:.0f}F")
        L.append(f"| {r.away_team} @ {r.home_team} | {r.home_spread:+g} | {r.pick_team} {r.pick_spread:+g} | {r.p_cover:.3f} | "
                 f"{'yes' if r.eligible else 'no'} | {r.original_20f_score:.1f} | {'; '.join(sig)} | {'; '.join(flags)} |")
    L += ["", "Weather forecasts are not available to the engine; enter them manually if they matter to you.",
          "If the CBS line differs from the line above, re-run with `--lines data/manual/cbs_<week>.csv`: the "
          "probabilities are recomputed at the contest line, not just relabelled."]
    return "\n".join(L)


def settle_week(season: int, week: int) -> str:
    from nfl_pickem import data as data_mod
    from nfl_pickem.backtest.selection import grade_pick
    stamp = f"{season}_w{week:02d}"
    pf = LIVE / f"picks_{stamp}.csv"
    if not pf.exists():
        raise FileNotFoundError(pf)
    picks = pd.read_csv(pf)
    games = data_mod.build_games(data_mod.load_raw_schedules()).set_index("game_id")
    hm = picks.game_id.map(games.home_margin)
    picks["home_cover_margin"] = hm + picks.home_spread  # graded at the line used for the pick
    picks["result"] = [grade_pick(s, m) for s, m in zip(picks.pick_side, picks.home_cover_margin)]
    picks["settled_utc"] = datetime.now(timezone.utc).isoformat()
    picks.to_csv(LIVE / f"settled_{stamp}.csv", index=False)
    tracker = LIVE / "live_tracker.csv"
    t = pd.read_csv(tracker) if tracker.exists() else pd.DataFrame()
    if len(t):
        t = t[~((t.season == season) & (t.week == week))]
    t = pd.concat([t, picks[["season", "week", "selected_rank", "pick_team", "pick_spread", "home_team", "away_team",
                             "p_cover", "result", "line_source", "settled_utc"]]], ignore_index=True)
    t.to_csv(tracker, index=False)
    r = picks.result.value_counts().to_dict()
    tot = t.result.value_counts().to_dict()
    return (f"Week {week}: {r.get('W', 0)}-{r.get('L', 0)}-{r.get('P', 0)} "
            f"(unsettled: {(picks.result == '').sum()}). Live prospective total: "
            f"{tot.get('W', 0)}-{tot.get('L', 0)}-{tot.get('P', 0)}")
