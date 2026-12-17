"""Playoff-scenario and divisional context, as of each weekly lock (replaces the win% x week>=12 proxy).

Playoff odds: Monte Carlo of the remaining regular season. Standings use only games that ENDED before the
lock; remaining games (including this week's) are simulated with Elo win probabilities from ratings as of
the lock. Seeding: 4 division winners + wild cards (6 playoff teams per conference before 2020, 7 from
2020). Tie-breakers are approximated by a random draw (the full NFL tie-break procedure is not modelled).
Leverage = P(playoffs | win this week) - P(playoffs | lose this week), from the same simulations.

Divisional context: whether this is the second meeting of the season and the first meeting's margin.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.data import week_locks
from nfl_pickem.v2 import elo as elo_mod

DIVISIONS = {
    "AFC East": ["BUF", "MIA", "NE", "NYJ"], "AFC North": ["BAL", "CIN", "CLE", "PIT"],
    "AFC South": ["HOU", "IND", "JAX", "TEN"], "AFC West": ["DEN", "KC", "LAC", "LV"],
    "NFC East": ["DAL", "NYG", "PHI", "WAS"], "NFC North": ["CHI", "DET", "GB", "MIN"],
    "NFC South": ["ATL", "CAR", "NO", "TB"], "NFC West": ["ARI", "LA", "SEA", "SF"],
}
TEAMS = sorted(t for v in DIVISIONS.values() for t in v)
TI = {t: i for i, t in enumerate(TEAMS)}
DIV_OF = np.array([[list(DIVISIONS).index(d) for d, ts in DIVISIONS.items() if t in ts][0] for t in TEAMS])
CONF_OF = np.array([0 if list(DIVISIONS)[d].startswith("AFC") else 1 for d in DIV_OF])
OUT = paths.PROCESSED / "v2" / "playoff_odds.parquet"
ELO = dict(k=20.0, hfa=48.0, revert=0.33)


def status_of(p: float) -> str:
    if p >= 0.999:
        return "clinched"
    if p <= 0.001:
        return "eliminated"
    if p < 0.10:
        return "long shot"
    if p >= 0.90:
        return "likely"
    return "bubble"


def _simulate(base_w: np.ndarray, rem_h: np.ndarray, rem_a: np.ndarray, p_home: np.ndarray, slots: int,
              n: int, rng) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns (in_playoffs[n, 32] bool, div_win[n, 32] bool, home_won[n, G] bool)."""
    G = len(rem_h)
    hw = rng.random((n, G)) < p_home
    W = np.repeat(base_w[None, :], n, axis=0).astype(float)
    np.add.at(W.T, rem_h, hw.T.astype(float))
    np.add.at(W.T, rem_a, (~hw).T.astype(float))
    W = W + rng.random(W.shape) * 1e-3  # random tie-break
    divwin = np.zeros_like(W, dtype=bool)
    for d in range(8):
        idx = np.flatnonzero(DIV_OF == d)
        divwin[np.arange(n), idx[np.argmax(W[:, idx], axis=1)]] = True
    inpo = divwin.copy()
    for c in (0, 1):
        idx = np.flatnonzero(CONF_OF == c)
        wc = np.where(divwin[:, idx], -np.inf, W[:, idx])
        top = np.argsort(-wc, axis=1)[:, : slots - 4]
        for k in range(slots - 4):
            inpo[np.arange(n), idx[top[:, k]]] = True
    return inpo, divwin, hw


def build(seasons=range(2012, 2027), n: int = 2000, seed: int = 0, progress=None) -> pd.DataFrame:
    g = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet")
    g = g[g.season_type == "REG"].copy()
    g["kickoff_utc"] = pd.to_datetime(g.kickoff_utc, utc=True)
    locks = week_locks(pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet"))
    locks = locks[(locks.season_type == "REG") & locks.season.isin(list(seasons))]
    snaps = elo_mod.elo_snapshots(pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet"), locks, **ELO)
    rng = np.random.default_rng(seed)
    rows = []
    keys = locks[["season", "week", "lock_utc"]].drop_duplicates(["season", "week"]).sort_values(["season", "week"])
    for i, r in enumerate(keys.itertuples()):
        if progress:
            progress(i / len(keys), f"{r.season} W{r.week}")
        sg = g[g.season == r.season]
        lock = pd.Timestamp(r.lock_utc)
        done = sg[(sg.kickoff_utc + pd.Timedelta(hours=4) <= lock) & sg.home_score.notna()]
        rem = sg[~sg.game_id.isin(done.game_id)]
        base = np.zeros(32)
        for t, w in ((done.home_team, (done.home_score > done.away_score) + 0.5 * (done.home_score == done.away_score)),
                     (done.away_team, (done.away_score > done.home_score) + 0.5 * (done.home_score == done.away_score))):
            np.add.at(base, t.map(TI).to_numpy(), w.to_numpy(float))
        R = snaps[(r.season, r.week)]
        rh = np.array([R.get(t, 1500.0) for t in rem.home_team])
        ra = np.array([R.get(t, 1500.0) for t in rem.away_team])
        diff = rh - ra + ELO["hfa"] * (1 - rem.neutral.fillna(0).to_numpy())
        ph = 1 / (1 + 10 ** (-diff / 400))
        slots = 7 if r.season >= 2020 else 6
        inpo, divwin, hw = _simulate(base, rem.home_team.map(TI).to_numpy(), rem.away_team.map(TI).to_numpy(), ph, slots, n, rng)
        p_po, p_div = inpo.mean(0), divwin.mean(0)
        wk = rem.reset_index(drop=True)
        for j, gm in wk.iterrows():
            if gm.week != r.week:
                continue
            h, a = TI[gm.home_team], TI[gm.away_team]
            won = hw[:, j]

            def lev(t, win_mask):
                pw = inpo[win_mask, t].mean() if win_mask.any() else np.nan
                pl = inpo[~win_mask, t].mean() if (~win_mask).any() else np.nan
                return float(pw - pl)
            rows.append({"game_id": gm.game_id, "season": r.season, "week": r.week,
                         "home_p_playoff": float(p_po[h]), "away_p_playoff": float(p_po[a]),
                         "home_p_div": float(p_div[h]), "away_p_div": float(p_div[a]),
                         "home_leverage": lev(h, won), "away_leverage": lev(a, ~won),
                         "home_status": status_of(p_po[h]), "away_status": status_of(p_po[a])})
    po = pd.DataFrame(rows)
    po = po.merge(divisional_context(g), on="game_id", how="left").fillna({"x3_div_rematch": 0.0, "x3_div_first_margin": 0.0})
    po["x3_leverage_diff"] = po.home_leverage - po.away_leverage
    po["x3_p_playoff_diff"] = po.home_p_playoff - po.away_p_playoff
    po["x3_elim_diff"] = (po.home_status == "eliminated").astype(float) - (po.away_status == "eliminated").astype(float)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    po.to_parquet(OUT, index=False)
    return po


def divisional_context(g: pd.DataFrame) -> pd.DataFrame:
    """Second meeting flag and the first meeting's margin from the current HOME team's perspective
    (only if that first meeting ended before this game's kickoff)."""
    d = g[g.div_game == 1].sort_values("kickoff_utc")
    out = []
    for (s, pair), grp in d.groupby([d.season, d.apply(lambda r: tuple(sorted((r.home_team, r.away_team))), axis=1)]):
        grp = grp.sort_values("kickoff_utc")
        first = None
        for r in grp.itertuples():
            row = {"game_id": r.game_id, "x3_div_rematch": 0.0, "x3_div_first_margin": 0.0}
            if first is not None and first.kickoff_utc + pd.Timedelta(hours=4) <= r.kickoff_utc and pd.notna(first.home_score):
                m = first.home_score - first.away_score
                row["x3_div_rematch"] = 1.0
                row["x3_div_first_margin"] = float(m if first.home_team == r.home_team else -m)
            out.append(row)
            first = r if first is None else first
    return pd.DataFrame(out, columns=["game_id", "x3_div_rematch", "x3_div_first_margin"])


def load() -> pd.DataFrame | None:
    return pd.read_parquet(OUT) if OUT.exists() else None


def calibration_check() -> pd.DataFrame:
    """Brier of the as-of-lock playoff probability vs whether the team actually made the playoffs, by week."""
    po = load()
    g = pd.read_parquet(paths.PROCESSED / "v2" / "games.parquet")
    post = g[g.season_type == "POST"]
    made = {(s, t) for s, h, a in zip(post.season, post.home_team, post.away_team) for t in (h, a)}
    rows = []
    for side in ("home", "away"):
        x = po[["season", "week", "game_id", f"{side}_p_playoff"]].rename(columns={f"{side}_p_playoff": "p"})
        x["team"] = g.set_index("game_id")[f"{side}_team"].reindex(x.game_id).to_numpy()
        rows.append(x)
    x = pd.concat(rows)
    x = x[x.season.isin(set(post.season))]
    x["made"] = [(s, t) in made for s, t in zip(x.season, x.team)]
    x["sq"] = (x.p - x.made) ** 2
    return x.groupby("week").agg(brier=("sq", "mean"), n=("sq", "size")).reset_index()
