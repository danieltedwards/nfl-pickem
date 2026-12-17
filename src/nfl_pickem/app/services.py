"""Application services: every number shown in GRIDIRON OS is computed here from real model outputs."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.stats import norm

from nfl_pickem import paths
from nfl_pickem.v2 import registry as R
from nfl_pickem.v2 import versions
from nfl_pickem.v2.selection import SelectionSpec, select_all_weeks, select_picks, side_columns

DEV = list(range(2016, 2025))
PERIODS = {
    "historical": {"label": "Historical (development 2016-2024)", "seasons": DEV},
    "validation": {"label": "Validation (2025 + 2026 W1-14)", "seasons": [2025, 2026], "max_week_2026": 14},
}
PROSPECTIVE_FROM = (2026, 15)
MANIFEST = paths.ARTIFACTS / "manifests" / "data_manifest.jsonl"
TRACKER = paths.ARTIFACTS / "v2" / "live" / "prospective_tracker.csv"


def utcnow() -> pd.Timestamp:
    fake = os.environ.get("GRIDIRON_NOW")  # tests / demos can pin the clock
    return pd.Timestamp(fake) if fake else pd.Timestamp.now(tz="UTC")


# ----------------------------------------------------------------------------- games

@lru_cache(maxsize=2)
def _games(stamp: float) -> pd.DataFrame:
    from nfl_pickem.v2.live import latest_games
    g = latest_games()
    g["kickoff_utc"] = pd.to_datetime(g.kickoff_utc, utc=True)
    return g


def games() -> pd.DataFrame:
    f = paths.PROCESSED / "v2" / "games.parquet"
    return _games(f.stat().st_mtime if f.exists() else 0.0)


def current_week(now: pd.Timestamp | None = None) -> tuple[int, int]:
    now = now or utcnow()
    g = games()
    g = g[g.season_type == "REG"]
    s = int(g.season.max())
    gs = g[g.season == s]
    live = gs[gs.kickoff_utc + pd.Timedelta(hours=4) > now]
    return s, int(live.week.min() if len(live) else gs.week.max())


def week_games(season: int, week: int) -> pd.DataFrame:
    g = games()
    return g[(g.season == season) & (g.week == week)].sort_values(["kickoff_utc", "game_id"])


def available_weeks(model_id: str) -> list[tuple[int, int]]:
    t = R.load(model_id)
    k = t.dropna(subset=["p_home"])[["season", "week"]].drop_duplicates().sort_values(["season", "week"])
    return [(int(a), int(b)) for a, b in k.itertuples(index=False)]


# ----------------------------------------------------------------------------- weekly board

def week_board(model_id: str, season: int, week: int, contest: dict[str, float] | None = None,
               now: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per game: model projection re-priced at the contest line when one is given.
    contest: game_id -> contest HOME spread (home -3.5 entered as -3.5)."""
    now = now or utcnow()
    t = R.load(model_id)
    t = t[(t.season == season) & (t.week == week)].copy()
    if t.empty:
        return t
    g = week_games(season, week).set_index("game_id")
    t["home_team"] = t.game_id.map(g.home_team)
    t["away_team"] = t.game_id.map(g.away_team)
    t["kickoff_utc"] = t.game_id.map(g.kickoff_utc)
    t["roof_kind"] = t.game_id.map(g.roof_kind)
    t["div_game"] = t.game_id.map(g.div_game)
    t["started"] = t.kickoff_utc <= now
    t["market_home_spread"] = -t.line
    contest = {k: v for k, v in (contest or {}).items() if v is not None and not pd.isna(v)}
    t["contest_home_spread"] = [contest.get(gid, np.nan) for gid in t.game_id]
    t["line_used"] = np.where(t.contest_home_spread.notna(), -t.contest_home_spread, t.line)
    t["line_source"] = np.where(t.contest_home_spread.notna(), "contest", "market")
    if (t.line_used != t.line).any():
        t = R.reprice(model_id, t, t.line_used.to_numpy())
        t["cm"] = t.margin - t.line_used  # grade at the line actually used
    t["proj_home_spread"] = -t.mu
    t["home_spread_used"] = -t.line_used
    t["p_home_cond"] = t.p_home / (t.p_home + t.p_away)
    t = side_columns(t)
    t["pick_team"] = np.where(t.pick_side == "home", t.home_team, t.away_team)
    t["pick_spread"] = np.where(t.pick_side == "home", t.home_spread_used, -t.home_spread_used)
    t["exp_cover_margin"] = np.where(t.pick_side == "home", t.ecm, -t.ecm)
    t["p_cover_cond"] = np.where(t.pick_side == "home", t.p_home_cond, 1 - t.p_home_cond)
    t["result"] = np.where(t.cm.isna(), "", np.where((np.where(t.pick_side == "home", t.cm, -t.cm)) > 0, "W",
                                                     np.where((np.where(t.pick_side == "home", t.cm, -t.cm)) < 0, "L", "P")))
    return t.sort_values(["kickoff_utc", "game_id"]).reset_index(drop=True)


def consensus(season: int, week: int, n: int = 5) -> pd.DataFrame:
    """How many V2 engines (1-9 + ensemble) have each side in their top n at the market line."""
    rows = []
    for m in R.MODELS:
        if not m.startswith("v2:"):
            continue
        b = week_board(m, season, week)
        if b.empty:
            continue
        p = select_picks(b, SelectionSpec(n=n, exclude_started=False))
        rows += [{"game_id": r.game_id, "pick_side": r.pick_side, "model": m} for r in p.itertuples()]
    c = pd.DataFrame(rows, columns=["game_id", "pick_side", "model"])
    return c.groupby(["game_id", "pick_side"]).model.count().rename("n_engines").reset_index()


def win_distribution(p_win: np.ndarray, p_push: np.ndarray) -> np.ndarray:
    """Exact distribution of the number of wins (Poisson-binomial with pushes), assuming independence."""
    dist = np.array([1.0])
    for w in p_win:
        dist = np.convolve(dist, [1 - w, w])
    return dist


def selection_summary(picks: pd.DataFrame) -> dict:
    if picks.empty:
        return {"n": 0}
    pw, pp = picks.p_win.to_numpy(float), picks.p_push.to_numpy(float)
    dist = win_distribution(pw, pp)
    return {"n": int(len(picks)), "expected_wins": float(pw.sum()), "expected_pushes": float(pp.sum()),
            "p_perfect": float(np.prod(pw)), "win_distribution": [float(x) for x in dist],
            "p_at_least_majority": float(dist[len(pw) // 2 + 1:].sum())}


# ----------------------------------------------------------------------------- parlays

def parlay(legs: list[dict], push_rule: str = "reduce") -> dict:
    """legs: dicts with p_win, p_push. Independence assumed (different games only).
    reduce: a pushed leg is removed (parlay pays at fewer legs); loss: a push loses the parlay."""
    pw = np.array([l["p_win"] for l in legs], float)
    pp = np.array([l["p_push"] for l in legs], float)
    if push_rule == "loss":
        p_hit = float(np.prod(pw))
        p_all_push = 0.0
    else:
        p_hit = float(np.prod(pw + pp)) - float(np.prod(pp))  # every leg wins or pushes, not all pushes
        p_all_push = float(np.prod(pp))
    fair_decimal = 1 / p_hit if p_hit > 0 else float("inf")
    return {"legs": len(legs), "p_hit": p_hit, "p_all_push_refund": p_all_push, "p_all_win": float(np.prod(pw)),
            "fair_decimal_odds": fair_decimal, "fair_american_odds": decimal_to_american(fair_decimal)}


def decimal_to_american(d: float) -> float:
    if not np.isfinite(d):
        return float("nan")
    return (d - 1) * 100 if d >= 2 else -100 / (d - 1)


def american_to_decimal(a: float) -> float:
    return 1 + (a / 100 if a > 0 else 100 / -a)


def parlay_history(model_id: str, legs: int, seasons: list[int], weeks=(1, 18)) -> dict:
    """If you had parlayed the model's top `legs` picks every week: how often did it hit?"""
    t = R.load(model_id)
    t = t[t.season.isin(seasons) & t.week.between(*weeks)]
    p = select_all_weeks(t, n=legs)
    p = p[p.result != ""]
    wk = p.groupby(["season", "week"])
    hit = wk.result.apply(lambda r: (r == "L").sum() == 0 and (r == "W").sum() > 0)
    pred = wk.apply(lambda d: float(np.prod(d.p_win + d.p_push) - np.prod(d.p_push)))
    return {"weeks": int(len(hit)), "hits": int(hit.sum()), "hit_rate": float(hit.mean()) if len(hit) else float("nan"),
            "mean_predicted": float(pred.mean()) if len(pred) else float("nan"),
            "coin_flip_rate": 0.5 ** legs}


# ----------------------------------------------------------------------------- records

def _rec(p: pd.DataFrame) -> dict:
    W, L, P = int((p.result == "W").sum()), int((p.result == "L").sum()), int((p.result == "P").sum())
    return {"W": W, "L": L, "P": P, "pct": W / (W + L) if W + L else float("nan"), "record": f"{W}-{L}-{P}"}


def period_rows(t: pd.DataFrame, period: str) -> pd.DataFrame:
    spec = PERIODS[period]
    t = t[t.season.isin(spec["seasons"])]
    if "max_week_2026" in spec:
        t = t[(t.season != 2026) | (t.week <= spec["max_week_2026"])]
    return t


def records(model_id: str, n: int = 5, weeks=(1, 18)) -> dict:
    t = R.load(model_id)
    t = t[t.week.between(*weeks)]
    out = {}
    for per in PERIODS:
        p = select_all_weeks(period_rows(t, per), n=n)
        p = p[p.result != ""]
        perfect = p.groupby(["season", "week"]).result.apply(lambda r: (r == "W").sum() == n).sum()
        by_season = [{"season": int(s), **_rec(d),
                      "perfect": int(d.groupby("week").result.apply(lambda r: (r == "W").sum() == n).sum())}
                     for s, d in p.groupby("season")]
        dec = period_rows(t, per)
        dec = dec[dec.cm.notna() & (dec.cm != 0)]
        pc = dec.p_home / (dec.p_home + dec.p_away)
        brier = float(((pc - (dec.cm > 0)) ** 2).mean()) if len(dec) else float("nan")
        out[per] = {"label": PERIODS[per]["label"], **_rec(p), "perfect_weeks": int(perfect), "weeks": int(p.groupby(["season", "week"]).ngroups),
                    "brier": brier, "by_season": by_season}
    out["prospective"] = prospective(model_id)
    if model_id == "v1:retro_50_20":
        out["validation"]["warning"] = "2026 W1-14 is IN-SAMPLE for this configuration (it was tuned on those outcomes)."
    return out


def _tracker_key(model_id: str) -> tuple[str, str] | None:
    if model_id.startswith("v2:"):
        return "V2", model_id.split(":", 1)[1]
    if model_id == "v1:champion":
        return "V1", "v1_champion"
    return None


def prospective(model_id: str) -> dict:
    key = _tracker_key(model_id)
    base = {"label": "Prospective (frozen before kickoff, from 2026 W15)", "W": 0, "L": 0, "P": 0, "record": "0-0-0",
            "pending": 0, "pct": float("nan"), "picks": []}
    if key is None:
        return {**base, "note": "Only models with frozen pre-kickoff versions have a prospective record."}
    rows = []
    for (s, w) in tracked_weeks():
        try:
            from nfl_pickem.v2.live import official_picks
            pk, vid = official_picks(s, w)
        except FileNotFoundError:
            continue
        if key[0] == "V2":
            pk = pk[pk.engine == key[1]]
            for r in pk.itertuples():
                rows.append({"season": s, "week": w, "rank": int(r.rank), "game_id": r.game_id, "pick_side": r.pick_side,
                             "pick_team": r.pick_team, "pick_spread": r.pick_spread,
                             "home_spread_at_pick": -r.line if hasattr(r, "line") else r.home_spread,
                             "p_cover": r.p_cover, "version_id": vid})
        else:
            f = paths.ARTIFACTS / "live" / f"picks_{s}_w{w:02d}.csv"
            if f.exists():
                v1 = pd.read_csv(f)
                v1 = v1[v1.selected_rank.notna()]
                for r in v1.itertuples():
                    rows.append({"season": s, "week": w, "rank": int(r.selected_rank), "game_id": r.game_id,
                                 "pick_side": r.pick_side, "pick_team": r.pick_team, "pick_spread": r.pick_spread,
                                 "home_spread_at_pick": r.home_spread, "p_cover": r.p_cover, "version_id": "v1_frozen"})
    if not rows:
        return base
    p = pd.DataFrame(rows)
    hm = p.game_id.map(games().set_index("game_id").home_margin)
    hcm = hm + p.home_spread_at_pick
    m = np.where(p.pick_side == "home", hcm, -hcm)
    p["result"] = np.where(np.isnan(m), "", np.where(m > 0, "W", np.where(m < 0, "L", "P")))
    rec = _rec(p[p.result != ""])
    return {**base, **rec, "pending": int((p.result == "").sum()), "picks": p.to_dict("records")}


def tracked_weeks() -> list[tuple[int, int]]:
    out = set()
    if versions.ROOT.exists():
        for d in versions.ROOT.iterdir():
            s, w = d.name.split("_w")
            out.add((int(s), int(w)))
    for f in (paths.ARTIFACTS / "v2" / "live").glob("picks_*_w*.csv"):
        s, w = f.stem.replace("picks_", "").split("_w")
        out.add((int(s), int(w)))
    return sorted(x for x in out if x >= PROSPECTIVE_FROM)


def weekly_series(model_id: str, n: int, seasons: list[int], weeks=(1, 18)) -> pd.DataFrame:
    t = R.load(model_id)
    t = t[t.season.isin(seasons) & t.week.between(*weeks)]
    p = select_all_weeks(t, n=n)
    p = p[p.result != ""]
    w = p.groupby(["season", "week"]).result.agg(W=lambda r: (r == "W").sum(), L=lambda r: (r == "L").sum(),
                                                  P=lambda r: (r == "P").sum()).reset_index()
    w["net"] = (w.W - w.L).cumsum()
    return w


# ----------------------------------------------------------------------------- provenance

def provenance() -> dict:
    latest, counts = {}, {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            r = json.loads(line)
            k = r["kind"]
            counts[k] = counts.get(k, 0) + 1
            if k not in latest or r["retrieved_at_utc"] > latest[k]["retrieved_at_utc"]:
                latest[k] = r
    files = {}
    for f in [paths.PROCESSED / "v2" / "games.parquet", paths.PROCESSED / "v2" / "features_v2.parquet",
              paths.PROCESSED / "features.parquet", paths.ARTIFACTS / "v2" / "final_10_ensemble.parquet",
              R.STORE / "v2__10_ensemble.parquet"]:
        if f.exists():
            files[str(f.relative_to(paths.ROOT))] = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    sched = latest.get("schedules", {}).get("retrieved_at_utc")
    age_h = (utcnow() - pd.Timestamp(sched)).total_seconds() / 3600 if sched else None
    return {"sources": latest, "counts": counts, "files": files, "schedule_age_hours": age_h,
            "raw_cache_present": (paths.DATA / "raw" / "schedules").exists(),
            "stale": age_h is None or age_h > 36}


def fmt_kick(ts, tz: str) -> str:
    if ts is None or pd.isna(ts):
        return ""
    return pd.Timestamp(ts).tz_convert(tz).strftime("%a %b %-d %-I:%M %p")


def push_explainer(mu: float, sd: float, line: float) -> dict:
    """Numbers behind the push / conditional / unconditional explanation for one game."""
    ecm = mu - line
    integer = abs(line % 1) < 1e-9
    pp = float(norm.cdf((0.5 - ecm) / sd) - norm.cdf((-0.5 - ecm) / sd)) if integer else 0.0
    return {"integer_line": integer, "p_push": pp, "ecm": ecm}
