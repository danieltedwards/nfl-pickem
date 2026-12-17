"""V2 as-of features = all V1 features (20 original factors) + new V2 groups.

New groups (all computed from games that ended before the weekly lock):
* sos_*        strength-of-schedule-adjusted efficiency via weighted ridge (offence, defence, home)
               on garbage-time-filtered EPA/play, success rate, EPA/dropback, EPA/designed rush,
               pressure rate, explosive rate, third-down rate, red-zone TD rate; raw EPA kept for ablation
* to_*         turnover regression: season TO margin per game, fumble-recovery luck
* pyth_luck    actual wins minus Pythagorean expected wins (season to date)
* inj_snap     positional injury impact: snap-weighted value of regulars absent from the previous game
* qb2_*        expected QB situational splits: location, favourite/dog role, after a loss,
               pressure sensitivity x opponent pressure
* elo_edge     Elo projected margin minus the market line
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import build_team_games, week_locks
from nfl_pickem.v2 import elo as elo_mod
from nfl_pickem.v2.stats import V2

SOS_TARGETS = {  # name: (offence column, higher-is-better-for-offence)
    "epa": ("o_epa_gt", True), "sr": ("o_sr_gt", True), "db": ("o_db_epa", True), "rush": ("o_rush_epa", True),
    "press": ("o_press", False), "expl": ("o_expl", True), "third": ("o_third_rate", True),
    "rz": ("o_rz_rate", True), "epa_raw": ("o_epa", True),
}
SPEEDS = {"m": 0.90, "s": 0.97}
CARRY = 0.6
POS_W = {"T": 0.5, "G": 0.45, "C": 0.45, "OT": 0.5, "OG": 0.45, "WR": 0.5, "TE": 0.35, "RB": 0.3, "FB": 0.1,
         "DE": 0.5, "DT": 0.45, "NT": 0.4, "DL": 0.45, "LB": 0.4, "OLB": 0.45, "ILB": 0.4, "MLB": 0.4,
         "CB": 0.55, "S": 0.4, "FS": 0.4, "SS": 0.4, "DB": 0.45}
QB_K = 300.0


def _prep(games: pd.DataFrame, T: pd.DataFrame, Q: pd.DataFrame) -> dict:
    tg = build_team_games(games)
    T = T.copy()
    T["o_rz_rate"] = T.o_rz_td / T.o_rz_trips.replace(0, np.nan)
    X = tg.merge(T.drop(columns=["season"]), on=["game_id", "team"], how="inner")
    X = X[X.completed].sort_values(["team", "kickoff_utc"]).reset_index(drop=True)
    X["prev_su"] = X.groupby("team").su.shift(1)
    # QB rows with game context for situational splits
    q = Q.merge(tg[["game_id", "team", "end_utc", "kickoff_utc", "is_home", "is_away", "spread", "completed"]],
                on=["game_id", "team"], how="inner")
    q = q.merge(X[["game_id", "team", "prev_su"]], on=["game_id", "team"], how="left")
    return {"X": X, "Q": q.sort_values(["qb_id", "kickoff_utc"]), "tg": tg}


def _sos(X: pd.DataFrame, lock, season: int, speed: float, ridge: float = 8.0) -> dict:
    H = X[(X.end_utc <= lock) & (X.season >= season - 2)].copy()
    if H.empty:
        return {}
    H["n_ago"] = H.groupby("team").cumcount(ascending=False)
    w = speed ** H.n_ago.to_numpy() * CARRY ** (season - H.season.to_numpy())
    teams = sorted(set(H.team) | set(H.opp))
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    A = np.zeros((len(H), 2 * n + 2))
    r = np.arange(len(H))
    A[r, H.team.map(idx).to_numpy()] = 1  # offence effect
    A[r, n + H.opp.map(idx).to_numpy()] = 1  # defence (allowed) effect of opponent
    A[:, 2 * n] = H.is_home.to_numpy() - H.is_away.to_numpy()
    A[:, 2 * n + 1] = 1.0
    sw = np.sqrt(w)[:, None]
    reg = np.eye(2 * n + 2) * ridge
    reg[2 * n:, 2 * n:] = 0.0
    out = {}
    for name, (col, _) in SOS_TARGETS.items():
        y = H[col].to_numpy(float)
        ok = ~np.isnan(y)
        if ok.sum() < 50:
            continue
        sc = y[ok].std() or 1.0
        Aw = A[ok] * sw[ok]
        beta = np.linalg.solve(Aw.T @ Aw + reg * (1.0 / 1.0), Aw.T @ (y[ok] / sc * sw[ok, 0]))
        out[name] = ({t: beta[i] * sc for t, i in idx.items()}, {t: beta[n + i] * sc for t, i in idx.items()},
                     beta[2 * n + 1] * sc, beta[2 * n] * sc)
    return out


def _qb_situational(Q: pd.DataFrame, lock, qb_ids: set) -> pd.DataFrame:
    q = Q[(Q.end_utc <= lock) & Q.qb_id.isin(qb_ids)].copy()
    out = pd.DataFrame(index=sorted(qb_ids))
    for c in ("loc_home", "loc_road", "role_fav", "role_dog", "after_loss", "press_drop"):
        out[c] = 0.0
    if q.empty:
        out["press_drop"] = 0.6
        return out
    q["n_ago"] = q.groupby("qb_id").cumcount(ascending=False)
    q["w"] = 0.97 ** q.n_ago * q.db
    base = (q.w * q.epa).groupby(q.qb_id).sum() / q.w.groupby(q.qb_id).sum()
    q["res"] = q.epa - q.qb_id.map(base)

    def delta(mask):
        d = q[mask]
        num = (d.w * d.res).groupby(d.qb_id).sum()
        den = d.w.groupby(d.qb_id).sum()
        return (num / (den + QB_K)).reindex(out.index).fillna(0.0)

    out["loc_home"] = delta(q.is_home == 1)
    out["loc_road"] = delta(q.is_away == 1)
    out["role_fav"] = delta(q.spread < 0)
    out["role_dog"] = delta(q.spread > 0)
    out["after_loss"] = delta(q.prev_su == 0)
    # pressure sensitivity: clean EPA minus pressured EPA, shrunk to league average
    qp = q[q.n_press > 0]
    lg = float(np.nanmean(qp.epa_clean - qp.epa_press)) if len(qp) else 0.6
    num = ((qp.epa_clean - qp.epa_press) * qp.n_press).groupby(qp.qb_id).sum()
    den = qp.n_press.groupby(qp.qb_id).sum()
    out["press_drop"] = ((num + 60 * lg) / (den + 60)).reindex(out.index).fillna(lg)
    return out


def _injury_snaps(S: pd.DataFrame, end_by_game: dict, lock, season: int) -> dict:
    s = S[(S.season == season)]
    s = s[s.game_id.map(end_by_game).le(lock).fillna(False)]
    out = {}
    if s.empty:
        return out
    s = s.assign(share=s[["offense_pct", "defense_pct"]].max(axis=1), end=s.game_id.map(end_by_game))
    for team, d in s.groupby("team"):
        games = d.drop_duplicates("game_id").sort_values("end")
        if len(games) < 2:
            out[team] = 0.0
            continue
        last = games.game_id.iloc[-1]
        prior = d[d.game_id != last]
        n_prior = prior.game_id.nunique()
        reg = prior.groupby("pfr_player_id").agg(share=("share", "sum"), pos=("position", "last"))
        reg["share"] = reg.share / n_prior
        reg = reg[reg.share >= 0.5]
        played = set(d[(d.game_id == last) & (d.share >= 0.1)].pfr_player_id)
        miss = reg[~reg.index.isin(played) & (reg.pos != "QB")]
        out[team] = float((miss.share * miss.pos.map(POS_W).fillna(0.2)).sum())
    return out


def build_v2(games: pd.DataFrame, base: pd.DataFrame, seasons: list[int], early_lines: pd.DataFrame | None = None,
             elo_params: dict | None = None, lock_override=None, only=None) -> pd.DataFrame:
    T = pd.read_parquet(V2 / "team_game_v2.parquet")
    Q = pd.read_parquet(V2 / "qb_game_v2.parquet")
    S = pd.read_parquet(V2 / "snaps.parquet")
    P = _prep(games, T, Q)
    X, tg = P["X"], P["tg"]
    end_by_game = dict(zip(games.game_id, games.end_utc))
    locks = week_locks(games)
    locks = locks[(locks.season_type == "REG") & locks.season.isin(seasons)]
    if only:
        locks = locks[(locks.season == only[0]) & (locks.week == only[1])]
    if lock_override is not None:
        locks = locks.assign(lock_utc=lock_override)
    ep = elo_params or {"k": 20.0, "hfa": 48.0, "revert": 1 / 3}
    elo = elo_mod.elo_snapshots(games, locks, **ep)
    rows = []
    for L in locks.itertuples():
        lock, season, week = L.lock_utc, L.season, L.week
        wk = base[(base.season == season) & (base.week == week)]
        if wk.empty:
            continue
        sos = {k: _sos(X, lock, season, sp) for k, sp in SPEEDS.items()}
        Hs = tg[(tg.end_utc <= lock) & (tg.season == season) & tg.completed]
        t_games = Hs.groupby("team").size()
        T_cur = X[(X.end_utc <= lock) & (X.season == season)]
        to = T_cur.groupby("team").apply(lambda d: ((d.d_ints + d.d_fumbles_lost) - (d.o_ints + d.o_fumbles_lost)).sum(),
                                         include_groups=False)
        fum = T_cur.groupby("team")[["o_fumbles", "o_fumbles_lost", "d_fumbles", "d_fumbles_lost"]].sum()
        pf = Hs.groupby("team").pf.sum()
        pa = Hs.groupby("team").pa.sum()
        wins = Hs.groupby("team").su.sum()
        inj = _injury_snaps(S, end_by_game, lock, season)
        qb_ids = set(wk.home_qb_exp.dropna()) | set(wk.away_qb_exp.dropna())
        QS = _qb_situational(P["Q"], lock, qb_ids)
        snap = elo[(season, week)]

        def team_extra(t):
            n = t_games.get(t, 0)
            to_pg = to.get(t, 0.0) / (n + 4) if n else 0.0
            if t in fum.index:
                f = fum.loc[t]
                own = (f.o_fumbles_lost + 2) / (f.o_fumbles + 4)  # share of own fumbles lost (regress to .5)
                opp = (f.d_fumbles_lost + 2) / (f.d_fumbles + 4)  # share of opp fumbles recovered
                fl = opp - own
            else:
                fl = 0.0
            if n:
                p_, a_ = pf.get(t, 0) ** 2.37, pa.get(t, 0) ** 2.37
                pyth = n * p_ / (p_ + a_) if (p_ + a_) > 0 else n / 2
                luck = (wins.get(t, 0) - pyth) / (n + 2)
            else:
                luck = 0.0
            return to_pg, fl, luck

        for g in wk.itertuples():
            h, a = g.home_team, g.away_team
            gm = games.loc[games.game_id == g.game_id].iloc[0]
            f = {"game_id": g.game_id}
            for sk, sd in sos.items():
                for name, (col, good) in SOS_TARGETS.items():
                    if name not in sd:
                        f[f"x2_sos_{name}_{sk}"] = 0.0
                        continue
                    O, D, mu, hfa = sd[name]
                    exp_h = O.get(h, 0) + D.get(a, 0)
                    exp_a = O.get(a, 0) + D.get(h, 0)
                    v = exp_h - exp_a
                    f[f"x2_sos_{name}_{sk}"] = v if good else -v
                    if name == "press":
                        f[f"press_on_home_{sk}"] = mu + exp_h
                        f[f"press_on_away_{sk}"] = mu + exp_a
            th, ta = team_extra(h), team_extra(a)
            f["x2_to_margin"] = th[0] - ta[0]
            f["x2_fumble_luck"] = th[1] - ta[1]
            f["x2_pyth_luck"] = th[2] - ta[2]
            f["x2_inj_snap"] = inj.get(a, 0.0) - inj.get(h, 0.0)
            hq, aq = g.home_qb_exp, g.away_qb_exp

            def qv(qid, col, default=0.0):
                return QS.at[qid, col] if isinstance(qid, str) and qid in QS.index else default
            f["x2_qb_loc"] = 0.0 if g.neutral else qv(hq, "loc_home") - qv(aq, "loc_road")
            home_fav = g.spread_line > 0
            f["x2_qb_role"] = qv(hq, "role_fav" if home_fav else "role_dog") - qv(aq, "role_dog" if home_fav else "role_fav")
            f["x2_qb_after_loss"] = (qv(hq, "after_loss") if g.home_last_su == 0 else 0.0) - (qv(aq, "after_loss") if g.away_last_su == 0 else 0.0)
            f["x2_qb_pressure"] = (qv(aq, "press_drop", 0.6) * f.get("press_on_away_m", 0.14)
                                   - qv(hq, "press_drop", 0.6) * f.get("press_on_home_m", 0.14))
            es = elo_mod.elo_spread(snap, h, a, g.neutral, ep["hfa"])
            f["elo_spread"] = es
            f["x2_elo_edge"] = es - g.spread_line if not pd.isna(g.spread_line) else np.nan
            f["x2_total"] = gm.total_line
            rows.append(f)
    E = pd.DataFrame(rows)
    out = base.merge(E, on="game_id", how="inner")
    if early_lines is not None:
        out = out.merge(early_lines, on="game_id", how="left")
    return out


def early_lines_table(games: pd.DataFrame) -> pd.DataFrame:
    """nfldata sc_lines (2013-2020): an earlier-in-the-week snapshot of unknown exact time.
    Returned in nflverse spread_line convention (home expected margin)."""
    from nfl_pickem.data import canon
    from nfl_pickem.ingest.sources import latest_cached
    p = latest_cached("sc_lines", "sc_lines.csv")
    if p is None:
        return pd.DataFrame(columns=["game_id", "early_line"])
    sc = pd.read_csv(p).drop(columns=["game_id"])
    sc["home_team"] = sc.home_team.map(canon)
    sc["away_team"] = sc.away_team.map(canon)
    sc["side"] = sc.side.map(canon)
    sc = sc[sc.side == sc.home_team]
    m = sc.merge(games[["season", "week", "home_team", "away_team", "game_id"]],
                 on=["season", "week", "home_team", "away_team"], how="inner")
    m["early_line"] = -m.line
    return m[["game_id", "early_line"]].drop_duplicates("game_id")
