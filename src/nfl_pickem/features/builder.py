"""As-of feature construction.

For every regular-season week we compute a lock time (first kickoff of the week) and build
features for every game of that week using ONLY team-games whose end_utc <= lock. All
features are oriented home-minus-away (positive = favourable to the home side covering,
by the intuition of the original factor model; models may learn either sign).

Outcomes are never part of the feature table; they live in the games table and are joined
only by the evaluation code.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import build_team_games, week_locks
from nfl_pickem.features import context

SPEEDS = {"f": 0.80, "m": 0.90, "s": 0.97}  # per-game decay factors (fast/medium/slow)
CARRY = 0.6  # extra multiplier per season boundary
ATS_K = 20.0  # empirical-Bayes prior strength (effective games) for cover rates
QB_PRIOR_EPA = -0.02
QB_K_DB = 250.0  # prior strength in dropbacks for QB EPA
COND_K_DB = 300.0
HISTORY_SEASONS = 5

STAT_COLS = ["off_epa", "def_epa", "off_sr", "def_sr", "off_pass_epa", "def_pass_epa", "off_rush_epa",
             "def_rush_epa", "off_sack_rate", "def_sack_rate", "off_explosive", "def_explosive",
             "off_turnovers", "def_turnovers", "st_epa"]


# ----------------------------------------------------------------------------- helpers

def _wmean(df: pd.DataFrame, by: str, cols: list[str], w: str) -> pd.DataFrame:
    x = df[cols]
    m = x.notna()
    ww = df[w].to_numpy()[:, None]
    num = (x.fillna(0).to_numpy() * ww * m.to_numpy())
    den = ww * m.to_numpy()
    num = pd.DataFrame(num, columns=cols, index=df.index).groupby(df[by]).sum()
    den = pd.DataFrame(den, columns=cols, index=df.index).groupby(df[by]).sum()
    return num / den.replace(0, np.nan)


def _shrunk_rate(df: pd.DataFrame, by: str, w: str, k: float, prior: float = 0.5) -> pd.Series:
    """(sum w*win + k*prior) / (sum w*decisions + k); pushes excluded from decisions."""
    dec = df.cover.isin([0.0, 1.0])
    d = df[dec]
    num = (d[w] * d.cover).groupby(d[by]).sum()
    den = d[w].groupby(d[by]).sum()
    return (num + k * prior) / (den + k)


def _shrunk_mean(df: pd.DataFrame, by: str, col: str, w: str, k: float, prior: float = 0.0) -> pd.Series:
    d = df[df[col].notna()]
    num = (d[w] * d[col]).groupby(d[by]).sum()
    den = d[w].groupby(d[by]).sum()
    return (num + k * prior) / (den + k)


def _srs(H: pd.DataFrame, w: str, ridge: float = 2.0) -> tuple[pd.Series, float]:
    """Weighted ridge least-squares team ratings: margin = r_team - r_opp + hfa*is_home."""
    h = H[(H.is_home == 1) | (H.neutral == 1)]
    h = h[~((h.neutral == 1) & (h.team > h.opp))]  # one row per game
    teams = sorted(set(H.team) | set(H.opp))
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    X = np.zeros((len(h), n + 1))
    rows = np.arange(len(h))
    X[rows, h.team.map(idx).to_numpy()] = 1
    X[rows, h.opp.map(idx).to_numpy()] = -1
    X[:, n] = h.is_home.to_numpy()
    y = h.margin.to_numpy()
    sw = np.sqrt(h[w].to_numpy())
    A = X * sw[:, None]
    b = y * sw
    reg = np.eye(n + 1) * ridge
    reg[n, n] = 0.01
    beta = np.linalg.solve(A.T @ A + reg, A.T @ b)
    return pd.Series(beta[:n], index=teams), float(beta[n])


# ----------------------------------------------------------------------------- preparation

def prepare(games: pd.DataFrame, team_stats: pd.DataFrame, qb_stats: pd.DataFrame) -> dict:
    tg = build_team_games(games)
    tg = tg.merge(team_stats.drop(columns=["season"]), on=["game_id", "team"], how="left")
    tg = tg.sort_values(["team", "kickoff_utc"]).reset_index(drop=True)
    grp = tg.groupby("team")
    tg["prev_su"] = grp.su.shift(1)
    tg["prev_margin"] = grp.margin.shift(1)
    tg["prev_cover"] = grp.cover.shift(1)
    tg["prev_rest_gap"] = (tg.kickoff_utc - grp.kickoff_utc.shift(1)).dt.days
    tg["pm_bucket"] = pd.cut(tg.prev_margin, [-100, -14, -4, -0.5, 0.5, 3, 13, 100],
                             labels=["bl", "l", "nl", "t", "nw", "w", "bw"]).astype(str)
    tg["indoor"] = tg.roof_kind.isin(["indoor", "retractable"]).astype(int)
    tg["cold"] = ((tg.roof_kind == "outdoor") & (tg.temp <= 40)).astype(float)
    tg.loc[tg.temp.isna() & (tg.roof_kind == "outdoor"), "cold"] = np.nan
    tg["windy"] = ((tg.roof_kind == "outdoor") & (tg.wind >= 15)).astype(float)
    tg.loc[tg.wind.isna() & (tg.roof_kind == "outdoor"), "windy"] = np.nan

    # QB starts (starter per team-game from schedules) with his team's result.
    starts = tg[tg.qb_id.notna()][["game_id", "season", "week", "kickoff_utc", "end_utc", "team", "qb_id", "su",
                                    "cover", "cover_margin", "completed", "is_home", "is_away"]].copy()
    starts = starts.sort_values(["qb_id", "kickoff_utc"])
    starts["qb_prev_su"] = starts.groupby("qb_id").su.shift(1)
    # QB efficiency rows (all appearances, from pbp) with game conditions
    qb = qb_stats.merge(tg[["game_id", "team", "end_utc", "kickoff_utc", "indoor", "cold", "windy"]],
                        on=["game_id", "team"], how="left")
    qb = qb[qb.end_utc.notna()]
    return {"tg": tg, "starts": starts, "qb": qb}


# ----------------------------------------------------------------------------- per-lock team state

def team_state(P: dict, lock: pd.Timestamp, season: int) -> tuple[pd.DataFrame, dict]:
    tg = P["tg"]
    H = tg[(tg.end_utc <= lock) & tg.completed & (tg.season >= season - HISTORY_SEASONS)].copy()
    H = H.sort_values(["team", "kickoff_utc"])
    H["n_ago"] = H.groupby("team").cumcount(ascending=False)
    gap = season - H.season
    for k, d in SPEEDS.items():
        H[f"w_{k}"] = (d ** H.n_ago) * (CARRY ** gap)
    H["w_cur"] = (H.season == season).astype(float)
    H["w_l5"] = (H.n_ago < 5).astype(float)

    S = pd.DataFrame(index=sorted(H.team.unique()))
    for k in SPEEDS:
        m = _wmean(H, "team", STAT_COLS + ["cover_margin", "margin"], f"w_{k}")
        m.columns = [f"{c}_{k}" for c in m.columns]
        S = S.join(m)
        S[f"net_epa_{k}"] = S[f"off_epa_{k}"] - S[f"def_epa_{k}"]
        # one-pass opponent adjustment of net EPA
        H["_opp_net"] = H.opp.map(S[f"net_epa_{k}"])
        lg = S[f"net_epa_{k}"].mean()
        oppq = _wmean(H, "team", ["_opp_net"], f"w_{k}")["_opp_net"] - lg
        S[f"adj_net_epa_{k}"] = S[f"net_epa_{k}"] + oppq
        S[f"cover_rate_{k}"] = _shrunk_rate(H, "team", f"w_{k}", ATS_K)
        r, hfa = _srs(H, f"w_{k}")
        S[f"srs_{k}"] = r
        S[f"hfa_{k}"] = hfa
    l5 = _wmean(H, "team", ["cover_margin", "margin", "off_epa", "def_epa"], "w_l5")
    S["l5_cover_margin"] = l5.cover_margin
    S["l5_net_epa"] = l5.off_epa - l5.def_epa
    # Season-to-date ATS (current season only)
    S["season_cover_rate"] = _shrunk_rate(H, "team", "w_cur", ATS_K / 2)
    S["season_cover_margin"] = _shrunk_mean(H, "team", "cover_margin", "w_cur", 4.0)
    S["season_games"] = H.groupby("team").w_cur.sum()
    S["season_su_pct"] = ((H.w_cur * H.su).groupby(H.team).sum() + 1) / (S.season_games + 2)
    # Conditional ATS splits (slow decay as effective counts)
    w = "w_s"
    for name, mask in {
        "home": H.is_home == 1, "road": H.is_away == 1, "fav": H.favorite == 1, "dog": H.favorite == 0,
        "div": H.div_game == 1, "after_w": H.prev_su == 1, "after_l": H.prev_su == 0,
        "indoor": H.indoor == 1, "outdoor": H.indoor == 0,
    }.items():
        S[f"cr_{name}"] = _shrunk_rate(H[mask], "team", w, ATS_K)
        S[f"cm_{name}"] = _shrunk_mean(H[mask], "team", "cover_margin", w, 8.0)
    for b in ["bl", "l", "nl", "nw", "w", "bw"]:
        S[f"cr_pm_{b}"] = _shrunk_rate(H[H.pm_bucket == b], "team", w, ATS_K)
    S = S.fillna({c: 0.5 for c in S.columns if c.startswith("cr_") or "cover_rate" in c})
    # Last game facts
    last = H[H.n_ago == 0].set_index("team")
    S["last_su"] = last.su
    S["last_pm_bucket"] = pd.cut(last.margin, [-100, -14, -4, -0.5, 0.5, 3, 13, 100],
                                 labels=["bl", "l", "nl", "t", "nw", "w", "bw"]).astype(str)
    S["last_qb"] = last.qb_id
    S["last_kickoff"] = last.kickoff_utc
    # Regular QB = most dropbacks in the team's last 8 games
    meta = {"H": H}
    return S, meta


def qb_state(P: dict, lock: pd.Timestamp, qb_ids: set) -> pd.DataFrame:
    qb = P["qb"]
    q = qb[(qb.end_utc <= lock) & qb.qb_id.isin(qb_ids)].sort_values(["qb_id", "kickoff_utc"])
    out = pd.DataFrame(index=sorted(qb_ids))
    if q.empty:
        out["qb_epa"] = QB_PRIOR_EPA
        out["qb_db"] = 0.0
        return out
    q = q.copy()
    q["n_ago"] = q.groupby("qb_id").cumcount(ascending=False)
    q["w"] = 0.97 ** q.n_ago * q.dropbacks
    num = (q.w * q.qb_epa).groupby(q.qb_id).sum()
    den = q.w.groupby(q.qb_id).sum()
    out["qb_epa"] = ((num + QB_K_DB * QB_PRIOR_EPA) / (den + QB_K_DB)).reindex(out.index).fillna(QB_PRIOR_EPA)
    out["qb_db"] = q.dropbacks.groupby(q.qb_id).sum().reindex(out.index).fillna(0)
    out["qb_cpoe"] = ((q.w * q.cpoe.fillna(0)).groupby(q.qb_id).sum() / (den + 1)).reindex(out.index).fillna(0)
    base = out.qb_epa
    for cond in ("indoor", "cold", "windy"):
        c = q[q[cond] == 1]
        cn = (c.w * c.qb_epa).groupby(c.qb_id).sum()
        cd = c.w.groupby(c.qb_id).sum()
        b = base.reindex(cn.index)
        val = ((cn + COND_K_DB * b) / (cd + COND_K_DB)).reindex(out.index)
        out[f"qb_{cond}_delta"] = (val - base).fillna(0)
    # QB ATS after own previous start W/L (starts only)
    st = P["starts"]
    s = st[(st.end_utc <= lock) & st.qb_id.isin(qb_ids) & st.cover.isin([0.0, 1.0])].copy()
    s["n_ago"] = s.groupby("qb_id").cumcount(ascending=False)
    s["w"] = 0.98 ** s.n_ago
    for name, mask in {"after_w": s.qb_prev_su == 1, "after_l": s.qb_prev_su == 0}.items():
        out[f"qb_cr_{name}"] = _shrunk_rate(s[mask], "qb_id", "w", ATS_K).reindex(out.index).fillna(0.5)
    out["qb_cr_all"] = _shrunk_rate(s, "qb_id", "w", ATS_K).reindex(out.index).fillna(0.5)
    last = s.groupby("qb_id").tail(1).set_index("qb_id")
    out["qb_last_su"] = last.su.reindex(out.index)
    return out


# ----------------------------------------------------------------------------- game features

def _regular_qb(H: pd.DataFrame, qb_games: pd.DataFrame, team: str):
    t = H[(H.team == team)].sort_values("kickoff_utc").tail(8)
    ids = t.game_id.tolist()
    q = qb_games[qb_games.game_id.isin(ids) & (qb_games.team == team)]
    if q.empty:
        return t.qb_id.iloc[-1] if len(t) else None
    return q.groupby("qb_id").dropbacks.sum().idxmax()


def build_week(P: dict, games: pd.DataFrame, season: int, week: int, lock: pd.Timestamp,
               extras: dict) -> pd.DataFrame:
    wk = games[(games.season == season) & (games.week == week) & (games.season_type == "REG")]
    if wk.empty:
        return pd.DataFrame()
    S, meta = team_state(P, lock, season)
    H = meta["H"]
    dc = extras["depth"].qb1(lock, min_dt=lock - pd.Timedelta(days=10)) if extras.get("depth") else {}
    inj = extras["inj"]
    injq = extras["injq"]
    clim_sm, clim_s = extras["clim"][season]
    qb_games = P["qb"]

    rows = []
    exp_qb = {}
    for g in wk.itertuples():
        for side in ("home", "away"):
            team = getattr(g, f"{side}_team")
            src = "prev_starter"
            qid = S.last_qb.get(team) if team in S.index else None
            if team in dc:
                qid, src = dc[team][0], "depth_chart"
            sc_qb = (extras.get("scenario") or {}).get("qb", {})
            if team in sc_qb:  # sensitivity scenario: user-specified starting QB
                qid, src = sc_qb[team], "scenario"
            exp_qb[(g.game_id, side)] = (qid, src)
    qb_ids = {v[0] for v in exp_qb.values() if isinstance(v[0], str)}
    reg_qb = {t: _regular_qb(H, qb_games, t) for t in set(wk.home_team) | set(wk.away_team)}
    qb_ids |= {v for v in reg_qb.values() if isinstance(v, str)}
    Q = qb_state(P, lock, qb_ids)

    def tv(team, col, default=np.nan):
        try:
            v = S.at[team, col]
            return default if pd.isna(v) else v
        except KeyError:
            return default

    def qv(qid, col, default):
        if not isinstance(qid, str) or qid not in Q.index:
            return default
        v = Q.at[qid, col]
        return default if pd.isna(v) else v

    for g in wk.itertuples():
        f = {"game_id": g.game_id, "season": season, "week": week, "lock_utc": lock,
             "kickoff_utc": g.kickoff_utc, "home_team": g.home_team, "away_team": g.away_team,
             "spread_line": g.spread_line, "total_line": g.total_line, "neutral": g.neutral,
             "div_game": g.div_game, "roof_kind": g.roof_kind}
        h, a = g.home_team, g.away_team
        for k in SPEEDS:
            f[f"x_net_epa_{k}"] = tv(h, f"adj_net_epa_{k}", 0) - tv(a, f"adj_net_epa_{k}", 0)
            f[f"x_sr_{k}"] = (tv(h, f"off_sr_{k}", .44) - tv(h, f"def_sr_{k}", .44)) - (tv(a, f"off_sr_{k}", .44) - tv(a, f"def_sr_{k}", .44))
            f[f"x_pass_{k}"] = (tv(h, f"off_pass_epa_{k}", 0) + tv(a, f"def_pass_epa_{k}", 0)) - (tv(a, f"off_pass_epa_{k}", 0) + tv(h, f"def_pass_epa_{k}", 0))
            f[f"x_rush_{k}"] = (tv(h, f"off_rush_epa_{k}", 0) + tv(a, f"def_rush_epa_{k}", 0)) - (tv(a, f"off_rush_epa_{k}", 0) + tv(h, f"def_rush_epa_{k}", 0))
            f[f"x_sack_{k}"] = (tv(h, f"def_sack_rate_{k}", .065) - tv(h, f"off_sack_rate_{k}", .065)) - (tv(a, f"def_sack_rate_{k}", .065) - tv(a, f"off_sack_rate_{k}", .065))
            f[f"x_to_{k}"] = (tv(h, f"def_turnovers_{k}", 1.3) - tv(h, f"off_turnovers_{k}", 1.3)) - (tv(a, f"def_turnovers_{k}", 1.3) - tv(a, f"off_turnovers_{k}", 1.3))
            f[f"x_st_{k}"] = tv(h, f"st_epa_{k}", 0) - tv(a, f"st_epa_{k}", 0)
            f[f"x_form_cm_{k}"] = tv(h, f"cover_margin_{k}", 0) - tv(a, f"cover_margin_{k}", 0)
            f[f"x_cover_rate_{k}"] = tv(h, f"cover_rate_{k}", .5) - tv(a, f"cover_rate_{k}", .5)
            hfa = tv(h, f"hfa_{k}", 1.5) * (1 - g.neutral)
            f[f"x_srs_edge_{k}"] = (tv(h, f"srs_{k}", 0) - tv(a, f"srs_{k}", 0) + hfa) - g.spread_line
        f["x_l5_cm"] = tv(h, "l5_cover_margin", 0) - tv(a, "l5_cover_margin", 0)
        f["x_l5_net_epa"] = tv(h, "l5_net_epa", 0) - tv(a, "l5_net_epa", 0)
        f["x_season_cr"] = tv(h, "season_cover_rate", .5) - tv(a, "season_cover_rate", .5)
        f["x_season_cm"] = tv(h, "season_cover_margin", 0) - tv(a, "season_cover_margin", 0)
        # location ATS: home team's home split vs away team's road split
        if g.neutral:
            f["x_loc_cr"], f["x_loc_cm"] = 0.0, 0.0
        else:
            f["x_loc_cr"] = tv(h, "cr_home", .5) - tv(a, "cr_road", .5)
            f["x_loc_cm"] = tv(h, "cm_home", 0) - tv(a, "cm_road", 0)
        # favorite / dog role split
        hf = g.spread_line > 0
        f["x_role_cr"] = tv(h, "cr_fav" if hf else "cr_dog", .5) - tv(a, "cr_dog" if hf else "cr_fav", .5)
        # after previous straight-up result
        def after(team):
            ls = tv(team, "last_su", np.nan)
            if pd.isna(ls) or ls == 0.5:
                return 0.5, 0.5
            r1 = tv(team, "cr_after_w" if ls == 1 else "cr_after_l", .5)
            b = tv(team, "last_pm_bucket", "nan")
            r2 = tv(team, f"cr_pm_{b}", .5) if b not in ("nan", "t") else .5
            return r1, r2
        ha, hb = after(h)
        aa, ab = after(a)
        f["x_after_res_cr"] = ha - aa
        f["x_after_bucket_cr"] = hb - ab
        f["home_last_su"] = tv(h, "last_su", np.nan)
        f["away_last_su"] = tv(a, "last_su", np.nan)
        f["x_div_cr"] = (tv(h, "cr_div", .5) - tv(a, "cr_div", .5)) if g.div_game else 0.0
        indoor_game = g.roof_kind in ("indoor", "retractable")
        sfx = "indoor" if indoor_game else "outdoor"
        f["x_roof_cr"] = (tv(h, f"cr_{sfx}", .5) - tv(h, "cover_rate_s", .5)) - (tv(a, f"cr_{sfx}", .5) - tv(a, "cover_rate_s", .5))
        # QB
        hq, hsrc = exp_qb[(g.game_id, "home")]
        aq, asrc = exp_qb[(g.game_id, "away")]
        f["home_qb_exp"], f["away_qb_exp"], f["qb_src"] = hq, aq, f"{hsrc}/{asrc}"
        f["x_qb_epa"] = qv(hq, "qb_epa", QB_PRIOR_EPA) - qv(aq, "qb_epa", QB_PRIOR_EPA)
        f["x_qb_cpoe"] = qv(hq, "qb_cpoe", 0) - qv(aq, "qb_cpoe", 0)
        hreg, areg = reg_qb.get(h), reg_qb.get(a)
        f["home_qb_change"] = float(isinstance(hreg, str) and hq != hreg)
        f["away_qb_change"] = float(isinstance(areg, str) and aq != areg)
        f["x_qb_avail"] = (qv(hq, "qb_epa", QB_PRIOR_EPA) - qv(hreg, "qb_epa", QB_PRIOR_EPA)) - (qv(aq, "qb_epa", QB_PRIOR_EPA) - qv(areg, "qb_epa", QB_PRIOR_EPA))
        f["home_qb_db"] = qv(hq, "qb_db", 0)
        f["away_qb_db"] = qv(aq, "qb_db", 0)

        def qb_after(qid):
            ls = qv(qid, "qb_last_su", np.nan)
            if pd.isna(ls) or ls == 0.5:
                return qv(qid, "qb_cr_all", .5)
            return qv(qid, "qb_cr_after_w" if ls == 1 else "qb_cr_after_l", .5)
        f["x_qb_after_res_cr"] = qb_after(hq) - qb_after(aq)
        # Climate / expected conditions (climatology from prior seasons only)
        clim = clim_sm.get((g.stadium_id, g.month), clim_s.get(g.stadium_id, np.nan))
        clim = (extras.get("scenario") or {}).get("temp", {}).get(g.game_id, clim)  # sensitivity: forecast temperature
        f["venue_clim_temp"] = clim if g.roof_kind == "outdoor" else np.nan
        cold_game = (g.roof_kind == "outdoor") and (not pd.isna(clim)) and clim <= 40
        f["exp_cold"] = float(cold_game)
        if indoor_game:
            f["x_qb_weather"] = qv(hq, "qb_indoor_delta", 0) - qv(aq, "qb_indoor_delta", 0)
        elif cold_game:
            f["x_qb_weather"] = qv(hq, "qb_cold_delta", 0) - qv(aq, "qb_cold_delta", 0)
        else:
            f["x_qb_weather"] = 0.0

        def home_clim(team):
            hs = extras["home_stadium"].get((team, season))
            if hs is None:
                return np.nan, False
            sid, dome = hs
            if dome:
                return 70.0, True
            return clim_sm.get((sid, g.month), clim_s.get(sid, np.nan)), False
        hc, hdome = home_clim(h)
        ac, adome = home_clim(a)
        if g.roof_kind == "outdoor" and not pd.isna(clim):
            shock_a = max(0.0, (ac if not pd.isna(ac) else clim) - clim)
            shock_h = max(0.0, (hc if not pd.isna(hc) else clim) - clim)
            f["x_climate"] = (shock_a - shock_h) / 10.0
            f["x_dome_to_cold"] = float(adome and clim <= 45) - float(hdome and clim <= 45)
        else:
            f["x_climate"], f["x_dome_to_cold"] = 0.0, 0.0
        # Weather-as-context: in expected cold outdoor games, does the underdog benefit?
        f["x_cold_dog"] = (1.0 if g.spread_line < 0 else -1.0 if g.spread_line > 0 else 0.0) * f["exp_cold"]
        # Coaching: career ATS of head coach + team-vs-opponent recent meetings
        f["x_coach_cr"] = extras["coach_cr"](g.home_coach, lock) - extras["coach_cr"](g.away_coach, lock)
        hh = H[(H.team == h) & (H.opp == a)].tail(6)
        f["x_h2h_cm"] = (hh.cover_margin.sum() / (len(hh) + 3)) if len(hh) else 0.0
        # Rest & travel
        rd = (g.home_rest if not pd.isna(g.home_rest) else 7) - (g.away_rest if not pd.isna(g.away_rest) else 7)
        f["x_rest"] = float(np.clip(rd, -7, 7))
        kmh, tzh = context.travel(h, season, g.venue_lat, g.venue_lon, g.venue_tz, g.kickoff_utc)
        kma, tza = context.travel(a, season, g.venue_lat, g.venue_lon, g.venue_tz, g.kickoff_utc)
        f["x_travel"] = ((kma if not pd.isna(kma) else 0) - (kmh if not pd.isna(kmh) else 0)) / 1000.0
        f["x_tz"] = abs(tza if not pd.isna(tza) else 0) - abs(tzh if not pd.isna(tzh) else 0)
        # Injuries: previous week's report (honest) and current week (late-info sensitivity)
        def inj_of(team, wk_):
            r = inj.get((season, wk_, team))
            return r if r is not None else (np.nan, np.nan)
        def inj_prev(team):  # most recent report from an EARLIER week (handles byes)
            for wk_ in range(week - 1, max(week - 4, 0), -1):
                r = inj.get((season, wk_, team))
                if r is not None:
                    return r
            return (np.nan, np.nan)
        hp, ap = inj_prev(h), inj_prev(a)
        f["x_inj_prev"] = (0 if pd.isna(ap[0]) else ap[0]) - (0 if pd.isna(hp[0]) else hp[0])
        f["inj_prev_missing"] = float(pd.isna(hp[0]) or pd.isna(ap[0]))
        hc_, ac_ = inj_of(h, week), inj_of(a, week)
        f["x_inj_late"] = (0 if pd.isna(ac_[0]) else ac_[0]) - (0 if pd.isna(hc_[0]) else hc_[0])
        f["late_home_qb_listed_out"] = float(isinstance(hq, str) and (season, week, h, hq) in injq)
        f["late_away_qb_listed_out"] = float(isinstance(aq, str) and (season, week, a, aq) in injq)
        # Standings / playoff context at lock
        hs_, as_ = tv(h, "season_su_pct", .5), tv(a, "season_su_pct", .5)
        f["x_winpct"] = hs_ - as_
        f["x_playoff"] = f["x_winpct"] * float(week >= 12)
        # Market context
        f["x_spread"] = g.spread_line
        f["x_abs_spread"] = abs(g.spread_line) if not pd.isna(g.spread_line) else np.nan
        f["season_games_min"] = min(tv(h, "season_games", 0), tv(a, "season_games", 0))
        rows.append(f)
    return pd.DataFrame(rows)


def _coach_cr_factory(tg: pd.DataFrame):
    c = tg[tg.completed & tg.cover.isin([0.0, 1.0]) & tg.coach.notna()][["coach", "end_utc", "cover"]]
    c = c.sort_values("end_utc")
    by = {k: (v.end_utc.dt.tz_convert(None).to_numpy(), v.cover.to_numpy()) for k, v in c.groupby("coach")}

    def f(coach, lock):
        if coach not in by:
            return 0.5
        t, cv = by[coach]
        m = t <= lock.tz_convert(None).to_datetime64()
        n = m.sum()
        return (cv[m].sum() + ATS_K * 0.5) / (n + ATS_K)
    return f


def _home_stadiums(games: pd.DataFrame) -> dict:
    h = games[games.neutral == 0]
    out = {}
    for (team, season), d in h.groupby(["home_team", "season"]):
        sid = d.stadium_id.mode().iloc[0]
        dome = (d.roof_kind == "indoor").mean() > 0.5
        out[(team, season)] = (sid, bool(dome))
    return out


def build_all(games: pd.DataFrame, team_stats: pd.DataFrame, qb_stats: pd.DataFrame, seasons: list[int],
              weeks: tuple[int, int] = (1, 18), save: bool = True, only: tuple[int, int] | None = None,
              lock_override: pd.Timestamp | None = None, scenario: dict | None = None) -> pd.DataFrame:
    """scenario (sensitivity analysis only): {"qb": {team: gsis_id}, "temp": {game_id: deg F}}."""
    P = prepare(games, team_stats, qb_stats)
    allseasons = sorted(set(games.season))
    inj_t = context.injury_table(allseasons)
    inj = {(r.season, r.week, r.team): (r.inj_burden, r.inj_qb_out) for r in inj_t.itertuples()}
    iq = context.injured_qbs(allseasons)
    injq = {(r.season, r.week, r.team, r.gsis_id) for r in iq.itertuples()} if len(iq) else set()
    extras = {"inj": inj, "injq": injq, "depth": context.DepthCharts([s for s in allseasons if s >= 2025]),
              "clim": {s: context.venue_climatology(games, s) for s in seasons},
              "coach_cr": _coach_cr_factory(P["tg"]), "home_stadium": _home_stadiums(games), "scenario": scenario}
    locks = week_locks(games)
    locks = locks[(locks.season_type == "REG") & locks.season.isin(seasons) & locks.week.between(*weeks)]
    out = []
    for r in locks.itertuples():
        if only and (r.season, r.week) != only:
            continue
        lock = lock_override if lock_override is not None else r.lock_utc
        out.append(build_week(P, games, r.season, r.week, lock, extras))
    F = pd.concat(out, ignore_index=True)
    if save:
        paths.PROCESSED.mkdir(parents=True, exist_ok=True)
        F.to_parquet(paths.PROCESSED / "features.parquet", index=False)
    return F
