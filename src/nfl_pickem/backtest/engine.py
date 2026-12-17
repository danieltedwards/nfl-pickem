"""Backtest engine.

Time discipline:
* Weighted model: per test season S, scalers/residualisation slopes/calibration are fit on
  seasons < S only (rows from 2015 on). Group weights come from the config (fixed) or from an
  optimiser that saw only seasons < S (see optimize.py).
* Regression models: refit before every test week on all games that ENDED before that week's
  lock (walk-forward, expanding window).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from nfl_pickem.backtest.selection import SIGMA_DEFAULT, grade_pick, p_cover_from_margin, select_week
from nfl_pickem.models.groups import ALL_GROUPS, LATE_INFO, all_feature_columns, group_features
from nfl_pickem.models.weighted import Scaler, WeightedConfig, calibrate_slope

FIRST_TRAIN_SEASON = 2015


@dataclass
class Data:
    F: pd.DataFrame  # features, one row per game
    y: pd.Series  # home cover margin at the grading line (NaN if not played)

    @classmethod
    def from_frames(cls, F: pd.DataFrame, games: pd.DataFrame, grading_line: pd.Series | None = None):
        F = F.sort_values(["season", "week", "game_id"]).reset_index(drop=True)
        g = games.set_index("game_id")
        hm = F.game_id.map(g.home_margin)
        line = grading_line if grading_line is not None else F.spread_line
        y = hm - line  # home_margin + home_spread, home_spread = -spread_line
        return cls(F, y)


# ----------------------------------------------------------------------------- signals

class SignalCache:
    """Per-season out-of-sample scaled signals and group signals for every (speed, residualize)."""

    def __init__(self, data: Data, late_info: bool = False):
        self.data = data
        F = data.F
        self.cols = all_feature_columns()
        self.season = F.season.to_numpy()
        self.sig = {}
        for resid in (False, True):
            parts = []
            for s in sorted(F.season.unique()):
                tr = F[(F.season < s) & (F.season >= FIRST_TRAIN_SEASON)]
                if len(tr) < 100:
                    tr = F[F.season == s]  # warm-up season only (never evaluated)
                sc = Scaler.fit(tr[self.cols], tr.spread_line)
                te = F[F.season == s]
                parts.append(sc.signals(te[self.cols], te.spread_line, resid))
            self.sig[resid] = pd.concat(parts).loc[F.index]
        self.groups = {}
        for resid in (False, True):
            for k in ("f", "m", "s"):
                G = {}
                for gname in ALL_GROUPS:
                    G[gname] = self.sig[resid][group_features(gname, k)].mean(axis=1)
                G["other_injuries_late"] = self.sig[resid][LATE_INFO["other_injuries"]].mean(axis=1)
                self.groups[(k, resid)] = pd.DataFrame(G)

    def index(self, cfg: WeightedConfig) -> np.ndarray:
        G = self.groups[(cfg.speed, cfg.residualize)]
        num = np.zeros(len(G))
        tot = 0.0
        for g, w in cfg.weights.items():
            if w <= 0:
                continue
            col = "other_injuries_late" if (g == "other_injuries" and cfg.late_info) else g
            num += w * cfg.signs.get(g, 1.0) * G[col].to_numpy()
            tot += w
        return num / tot if tot > 0 else num


# ----------------------------------------------------------------------------- fast evaluation

class FastEval:
    """Vectorised top-5 evaluation of many index vectors over a fixed set of weeks."""

    def __init__(self, data: Data, seasons: list[int], weeks=(1, 14), n_picks: int = 5):
        F = data.F
        m = F.season.isin(seasons) & F.week.between(*weeks) & data.y.notna() & F.spread_line.notna()
        self.rows = np.flatnonzero(m.to_numpy())
        sub = F.iloc[self.rows]
        self.y = data.y.to_numpy()[self.rows]
        key = sub.season.to_numpy() * 100 + sub.week.to_numpy()
        self.keys, self.block = np.unique(key, return_inverse=True)
        self.order = np.argsort(self.block, kind="stable")
        self.block_starts = np.searchsorted(self.block[self.order], np.arange(len(self.keys)))
        self.block_ends = np.append(self.block_starts[1:], len(self.order))
        self.season_of_block = self.keys // 100
        self.n = n_picks

    def weekly_wins(self, index: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Returns per-week (W, L, P) arrays for one index vector (positive = home)."""
        x = index[self.rows]
        conf = np.abs(x)
        side_y = np.sign(x) * self.y  # cover margin of the chosen side
        side_y[x == 0] = -np.abs(self.y[x == 0])  # zero signal treated as a coin-flip loss-safe
        W = np.zeros(len(self.keys), int)
        L = np.zeros(len(self.keys), int)
        P = np.zeros(len(self.keys), int)
        for b, (s, e) in enumerate(zip(self.block_starts, self.block_ends)):
            idx = self.order[s:e]
            top = idx[np.argsort(-conf[idx], kind="stable")[: self.n]]
            v = side_y[top]
            W[b], L[b], P[b] = (v > 0).sum(), (v < 0).sum(), (v == 0).sum()
        return W, L, P

    def score(self, index: np.ndarray) -> dict:
        W, L, P = self.weekly_wins(index)
        wt = pd.DataFrame({"season": self.season_of_block, "W": W, "L": L, "P": P})
        wt["perfect"] = (wt.W == self.n) & (wt.L == 0) & (wt.P == 0)
        from nfl_pickem.backtest.metrics import objective
        return {"objective": objective(wt), "W": int(W.sum()), "L": int(L.sum()), "P": int(P.sum()),
                "perfect": int(wt.perfect.sum()), "weeks": len(wt)}


# ----------------------------------------------------------------------------- full pick tables

def picks_from_scores(data: Data, exp_home_cm: np.ndarray, rows_mask: np.ndarray, sigma: float,
                      score: np.ndarray | None = None, n: int = 5, extra: dict | None = None) -> pd.DataFrame:
    """Build the full board (all games) and the top-n picks for every week in rows_mask."""
    F = data.F
    integer = (F.spread_line.fillna(0.5) % 1 == 0).to_numpy()
    ph, pp, pa = p_cover_from_margin(exp_home_cm, sigma, integer)
    board = pd.DataFrame({
        "season": F.season, "week": F.week, "game_id": F.game_id, "home_team": F.home_team,
        "away_team": F.away_team, "spread_line": F.spread_line, "home_spread": -F.spread_line,
        "lock_utc": F.lock_utc, "kickoff_utc": F.kickoff_utc,
        "exp_home_cover_margin": exp_home_cm, "p_home_cover": ph, "p_push": pp, "p_away_cover": pa,
    })
    if score is not None:
        board["score"] = 50 + 50 * score
    if extra:
        for k, v in extra.items():
            board[k] = v
    board["pick_side"] = np.where(board.p_home_cover >= board.p_away_cover, "home", "away")
    board.loc[board.exp_home_cover_margin.isna(), "pick_side"] = None
    board["pick_team"] = np.where(board.pick_side == "home", board.home_team, board.away_team)
    board["pick_spread"] = np.where(board.pick_side == "home", board.home_spread, -board.home_spread)
    board["p_cover"] = np.where(board.pick_side == "home", board.p_home_cover, board.p_away_cover)
    board["confidence"] = (board.p_home_cover - board.p_away_cover).abs()
    board["home_cover_margin"] = data.y
    board = board[rows_mask]
    sel = []
    for (s, w), b in board.groupby(["season", "week"], sort=True):
        sel.append(select_week(b.dropna(subset=["spread_line"]), n))
    picks = pd.concat(sel, ignore_index=True) if sel else board.head(0)
    picks["result"] = [grade_pick(s, m) for s, m in zip(picks.pick_side, picks.home_cover_margin)]
    picks["cover_margin"] = np.where(picks.pick_side == "home", picks.home_cover_margin, -picks.home_cover_margin)
    return picks, board


def run_weighted(data: Data, cache: SignalCache, cfg: WeightedConfig, seasons: list[int], weeks=(1, 14),
                 n: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    F = data.F
    idx = cache.index(cfg)
    exp = np.full(len(F), np.nan)
    sig = np.full(len(F), SIGMA_DEFAULT)
    for s in seasons:
        tr = (F.season < s) & (F.season > FIRST_TRAIN_SEASON) & data.y.notna()
        slope, sd = calibrate_slope(idx[tr.to_numpy()], data.y[tr].to_numpy())
        te = (F.season == s).to_numpy()
        # orientation is fixed by design: a positive index always favours home. The calibration
        # slope is used for probabilities only; |slope| keeps the chosen side = sign(index).
        exp[te] = abs(slope) * idx[te] if slope != 0 else idx[te]
        sig[te] = sd
    mask = (F.season.isin(seasons) & F.week.between(*weeks)).to_numpy()
    G = cache.groups[(cfg.speed, cfg.residualize)]
    contrib = {f"f_{g}": G[g].to_numpy() * cfg.signs.get(g, 1.0) for g, w in cfg.weights.items() if w > 0 and g in G}
    return picks_from_scores(data, exp, mask, float(np.nanmedian(sig)), score=idx, n=n, extra=contrib)


# ----------------------------------------------------------------------------- regression families

def walkforward_regression(data: Data, cols: list[str], make_model, seasons: list[int], weeks=(1, 14),
                           target: str = "margin", n: int = 5, refit: str = "weekly"):
    """Expanding-window walk-forward. target 'margin' -> regressor on home cover margin;
    'binary' -> classifier on home cover (pushes dropped)."""
    from sklearn.preprocessing import StandardScaler
    F = data.F
    end = F.kickoff_utc + pd.Timedelta(hours=4)
    exp = np.full(len(F), np.nan)
    sigmas = []
    X_all = F[cols].astype(float)
    keys = F[F.season.isin(seasons) & F.week.between(*weeks)][["season", "week", "lock_utc"]].drop_duplicates(["season", "week"])
    fitted = None
    for r in keys.itertuples():
        if refit == "season" and fitted is not None and fitted[0] == r.season:
            pass
        else:
            tr = ((end <= r.lock_utc) & (F.season >= FIRST_TRAIN_SEASON) & data.y.notna()).to_numpy()
            Xtr = X_all[tr]
            med = Xtr.median()
            sc = StandardScaler().fit(Xtr.fillna(med))
            ytr = data.y[tr].to_numpy()
            if target == "binary":
                keep = ytr != 0
                model = make_model().fit(sc.transform(Xtr.fillna(med))[keep], (ytr[keep] > 0).astype(int))
                sig = SIGMA_DEFAULT
            else:
                model = make_model().fit(sc.transform(Xtr.fillna(med)), ytr)
                resid = ytr - model.predict(sc.transform(Xtr.fillna(med)))
                sig = float(np.std(resid))
            fitted = (r.season, model, sc, med, sig)
        _, model, sc, med, sig = fitted
        te = ((F.season == r.season) & (F.week == r.week)).to_numpy()
        Xte = sc.transform(X_all[te].fillna(med))
        if target == "binary":
            from scipy.stats import norm
            p = model.predict_proba(Xte)[:, 1]
            exp[te] = norm.ppf(np.clip(p, 1e-4, 1 - 1e-4)) * SIGMA_DEFAULT  # convert to margin-equivalent
        else:
            exp[te] = model.predict(Xte)
        sigmas.append(sig)
    mask = (F.season.isin(seasons) & F.week.between(*weeks)).to_numpy()
    sigma = float(np.median(sigmas)) if sigmas else SIGMA_DEFAULT
    return picks_from_scores(data, exp, mask, sigma, n=n)


# ----------------------------------------------------------------------------- simple baselines

def baseline_picks(data: Data, kind: str, seasons: list[int], weeks=(1, 14), n: int = 5, seed: int = 0):
    F = data.F
    sl = F.spread_line.to_numpy()
    if kind == "favorites":  # pick favourites, largest spread first
        exp = np.sign(sl) * (1 + np.abs(sl))
    elif kind == "underdogs":
        exp = -np.sign(sl) * (1 + np.abs(sl))
    elif kind == "home":  # home teams, most-favoured home team first
        exp = 20 + sl
    elif kind == "away":
        exp = -(20 - sl)
    elif kind == "random":
        rng = np.random.default_rng(seed)
        exp = rng.choice([-1, 1], len(F)) * rng.random(len(F))
    else:
        raise ValueError(kind)
    mask = (F.season.isin(seasons) & F.week.between(*weeks)).to_numpy()
    picks, board = picks_from_scores(data, exp.astype(float), mask, 1e9)
    return picks, board


def random_distribution(data: Data, seasons: list[int], weeks=(1, 14), sims: int = 10000, seed: int = 42):
    """Distribution of season wins and perfect weeks for uniformly random five-pick selections."""
    fe = FastEval(data, seasons, weeks)
    rng = np.random.default_rng(seed)
    wins, perf = [], []
    nrows = len(data.F)
    for _ in range(sims):
        x = rng.choice([-1.0, 1.0], nrows) * rng.random(nrows)
        W, L, P = fe.weekly_wins(x)
        wins.append(W.sum())
        perf.append(int(((W == 5)).sum()))
    return np.array(wins), np.array(perf)
