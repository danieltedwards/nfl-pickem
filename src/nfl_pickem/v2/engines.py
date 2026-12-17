"""The ten V2 prediction engines and the common walk-forward driver.

Every engine returns, for each game, a projected HOME margin `mu` (projected spread = -mu in
favourite-negative convention) and a predictive SD `sd`. Expected home cover margin = mu - line.
Calibration, hyper-parameter selection and stacking happen in evaluate.py using only
earlier seasons.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from nfl_pickem.models.groups import GROUPS as V1_GROUPS
from nfl_pickem.models.groups import ORIGINAL_WEIGHTS

warnings.filterwarnings("ignore")
FIRST_TRAIN = 2012
OOS_SEASONS = list(range(2014, 2027))
END = pd.Timedelta(hours=4)

# ----------------------------------------------------------------------------- feature groups
V2_GROUPS: dict[str, list[str]] = {}
for g, cols in V1_GROUPS.items():  # all 20 original factors retained
    V2_GROUPS[g] = sorted({c.replace("{k}", k) for c in cols for k in ("m", "s")})
V2_GROUPS["turnover_regression"] = ["x_to_m", "x_to_s", "x2_to_margin", "x2_fumble_luck"]
V2_GROUPS["sos_epa_sr"] = ["x2_sos_epa_m", "x2_sos_epa_s", "x2_sos_sr_m", "x2_sos_sr_s"]
V2_GROUPS["dropback_rush"] = ["x2_sos_db_m", "x2_sos_db_s", "x2_sos_rush_m", "x2_sos_rush_s"]
V2_GROUPS["pressure"] = ["x2_sos_press_m", "x2_sos_press_s"]
V2_GROUPS["explosive"] = ["x2_sos_expl_m", "x2_sos_expl_s"]
V2_GROUPS["red_zone_third"] = ["x2_sos_rz_m", "x2_sos_rz_s", "x2_sos_third_m", "x2_sos_third_s"]
V2_GROUPS["raw_epa_no_garbage_filter"] = ["x2_sos_epa_raw_m", "x2_sos_epa_raw_s"]
V2_GROUPS["pyth_luck"] = ["x2_pyth_luck"]
V2_GROUPS["injury_snaps"] = ["x2_inj_snap"]
V2_GROUPS["qb_situational"] = ["x2_qb_loc", "x2_qb_role", "x2_qb_after_loss", "x2_qb_pressure"]
V2_GROUPS["elo"] = ["x2_elo_edge"]
V2_GROUPS["market"] = ["x_spread", "x_abs_spread", "x2_total"]


def feature_cols(groups: list[str] | None = None, exclude: set | None = None) -> list[str]:
    gs = groups or list(V2_GROUPS)
    cols = []
    for g in gs:
        if exclude and g in exclude:
            continue
        cols += V2_GROUPS[g]
    return sorted(set(cols))


# ----------------------------------------------------------------------------- data container

@dataclass
class D:
    F: pd.DataFrame
    margin: np.ndarray  # home margin (NaN if unplayed)
    line: np.ndarray  # line used for features AND grading (spread_line convention: home expected margin)

    @classmethod
    def make(cls, F: pd.DataFrame, games: pd.DataFrame, line_col: str = "spread_line"):
        F = F.sort_values(["season", "week", "game_id"]).reset_index(drop=True).copy()
        hm = F.game_id.map(games.set_index("game_id").home_margin).to_numpy(float)
        line = F[line_col].to_numpy(float)
        if line_col != "spread_line":  # early-line experiment: line-dependent features use the early line
            F["x_spread"] = line
            F["x_abs_spread"] = np.abs(line)
            F["x2_elo_edge"] = F.elo_spread - line
        return cls(F, hm, line)


def walk_forward(d: D, fit_predict, seasons=OOS_SEASONS, weeks=(1, 18), refit_weeks: set | None = None,
                 progress=None) -> pd.DataFrame:
    """fit_predict(train_idx, test_idx) -> (mu, sd) arrays for test rows. Refit at every week, or only
    at weeks in refit_weeks (then the latest fit is reused, still using only past data)."""
    F = d.F
    end = (F.kickoff_utc + END).dt.tz_convert(None).to_numpy()
    ok = ~np.isnan(d.margin) & ~np.isnan(d.line) & (F.season >= FIRST_TRAIN).to_numpy()
    out = []
    model_state = {"fp": None}
    keys = F[F.season.isin(seasons) & F.week.between(*weeks)][["season", "week", "lock_utc"]].drop_duplicates(["season", "week"])
    for i, r in enumerate(keys.itertuples()):
        if progress is not None:
            progress(i / max(len(keys), 1), f"{r.season} week {r.week}")
        te = np.flatnonzero(((F.season == r.season) & (F.week == r.week)).to_numpy())
        tr = np.flatnonzero(ok & (end <= np.datetime64(pd.Timestamp(r.lock_utc).tz_convert(None))))
        if refit_weeks is None or r.week in refit_weeks or model_state["fp"] is None:
            model_state["fp"] = fit_predict(tr)
        mu, sd = model_state["fp"](te)
        out.append(pd.DataFrame({"game_id": F.game_id.iloc[te].to_numpy(), "season": r.season, "week": r.week,
                                 "mu": mu, "sd": sd}))
    return pd.concat(out, ignore_index=True)


def _X(d: D, cols, idx, med=None):
    X = d.F.iloc[idx][cols].astype(float)
    if med is None:
        med = X.median()
    return X.fillna(med).fillna(0.0), med


# ----------------------------------------------------------------------------- engines

def linear_engine(d: D, cols, target: str, model_factory, shrink: float = 1.0):
    """target 'margin' (independent or market-informed via cols) or 'cover' (market-adjusted)."""
    from sklearn.preprocessing import StandardScaler

    def fit(tr):
        X, med = _X(d, cols, tr)
        sc = StandardScaler().fit(X)
        y = d.margin[tr] - (d.line[tr] if target == "cover" else 0)
        m = model_factory().fit(sc.transform(X), y)
        res = y - m.predict(sc.transform(X))
        sd = float(np.std(res))

        def pred(te):
            Xt, _ = _X(d, cols, te, med)
            p = m.predict(sc.transform(Xt))
            mu = d.line[te] + shrink * p if target == "cover" else p
            return mu, np.full(len(te), sd)
        return pred
    return fit


def tree_engine(d: D, cols, kind: str, params: dict):
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

    def fit(tr):
        X, med = _X(d, cols, tr)
        y = d.margin[tr]
        if kind == "gbdt":
            m = HistGradientBoostingRegressor(random_state=0, l2_regularization=1.0, **params).fit(X, y)
            res = y - m.predict(X)
            sd_res = float(np.std(res)) * 1.15  # in-sample residuals understate error
        else:
            m = RandomForestRegressor(n_estimators=300, max_features=0.33, oob_score=True, n_jobs=4, random_state=0,
                                      **params).fit(X, y)
            sd_res = float(np.std(y - m.oob_prediction_))

        def pred(te):
            Xt, _ = _X(d, cols, te, med)
            mu = m.predict(Xt)
            if kind == "rf":
                tv = np.var(np.stack([t.predict(Xt.to_numpy()) for t in m.estimators_[:100]]), axis=0)
                sd = np.sqrt(sd_res ** 2 + tv / 10.0)  # tree spread as epistemic component (scaled)
            else:
                sd = np.full(len(te), sd_res)
            return mu, sd
        return pred
    return fit


def elo_engine(d: D, elo_col: str):
    def fit(tr):
        x = d.F[elo_col].to_numpy(float)[tr]
        y = d.margin[tr]
        A = np.c_[np.ones_like(x), x]
        b = np.linalg.lstsq(A, y, rcond=None)[0]
        sd = float(np.std(y - A @ b))

        def pred(te):
            xt = d.F[elo_col].to_numpy(float)[te]
            return b[0] + b[1] * xt, np.full(len(te), sd)
        return pred
    return fit


def bayes_engine(d: D, decay: float, covariates=("x_qb_avail", "x_rest", "x_travel", "x_inj_prev", "x2_inj_snap")):
    """Gaussian hierarchical model: margin = hfa*home + theta_home - theta_away + beta.x + e,
    theta ~ N(0, 1/lambda) (team random effects, partial pooling), lambda and noise precision
    estimated by evidence maximisation (empirical Bayes). Observations decay by `decay` per week of
    age. Posterior predictive SD per game."""
    from sklearn.linear_model import BayesianRidge
    F = d.F
    teams = sorted(set(F.home_team) | set(F.away_team))
    ti = {t: i for i, t in enumerate(teams)}
    nT = len(teams)

    def design(idx):
        sub = F.iloc[idx]
        A = np.zeros((len(idx), nT + 1 + len(covariates)))
        r = np.arange(len(idx))
        A[r, sub.home_team.map(ti).to_numpy()] += 1
        A[r, sub.away_team.map(ti).to_numpy()] -= 1
        A[:, nT] = 1 - sub.neutral.to_numpy()
        for j, c in enumerate(covariates):
            A[:, nT + 1 + j] = sub[c].fillna(0).to_numpy(float) / (F[c].std() or 1.0)
        return A

    def fit(tr):
        tr = tr[(F.season.to_numpy()[tr] >= F.season.to_numpy()[tr].max() - 2)]
        A = design(tr)
        age_w = (F.lock_utc.iloc[tr].max() - F.lock_utc.iloc[tr]).dt.days.to_numpy() / 7.0
        w = decay ** age_w
        m = BayesianRidge(fit_intercept=False).fit(A, d.margin[tr], sample_weight=w)

        def pred(te):
            mu, sd = m.predict(design(te), return_std=True)
            return mu, sd
        return pred
    return fit


# ----------------------------------------------------------------------------- weighted engines (index -> margin)

def index_engine(d: D, index: np.ndarray):
    """mu = line + b * index, b fit on past games (cover margin on index)."""
    def fit(tr):
        x = index[tr]
        y = d.margin[tr] - d.line[tr]
        ok = ~np.isnan(x)
        b = float((x[ok] * y[ok]).sum() / max((x[ok] ** 2).sum(), 1e-9))
        sd = float(np.std(y[ok] - b * x[ok]))

        def pred(te):
            return d.line[te] + b * np.nan_to_num(index[te]), np.full(len(te), sd)
        return pred
    return fit


class SignalsV2:
    """Per-season out-of-sample robust-scaled, tanh-squashed group signals (scalers fit on earlier seasons)."""

    def __init__(self, d: D, groups: dict):
        F = d.F
        cols = sorted({c for v in groups.values() for c in v})
        parts = []
        for s in sorted(F.season.unique()):
            tr = F[(F.season < s) & (F.season >= FIRST_TRAIN)]
            if len(tr) < 200:
                tr = F[F.season == s]
            med = tr[cols].median()
            iqr = (tr[cols].quantile(.75) - tr[cols].quantile(.25)).replace(0, np.nan).fillna(tr[cols].std()).fillna(1.0)
            te = F[F.season == s][cols]
            parts.append(np.tanh(((te.fillna(med) - med) / (iqr / 1.349)) / 2.0))
        Z = pd.concat(parts).loc[F.index]
        self.G = pd.DataFrame({g: Z[v].mean(axis=1) for g, v in groups.items()})

    def index(self, w: dict) -> np.ndarray:
        tot = sum(abs(v) for v in w.values()) or 1.0
        return sum(v * self.G[g].to_numpy() for g, v in w.items() if v) / tot


def original_index(d: D) -> np.ndarray:
    """V1 original 20-factor weights, V1 feature mapping (speed m), V2 scaling chain."""
    groups = {g: [c.replace("{k}", "m") for c in V1_GROUPS[g]] for g in ORIGINAL_WEIGHTS}
    sig = SignalsV2(d, groups)
    return sig.index({g: float(w) for g, w in ORIGINAL_WEIGHTS.items()})


def optimise_weights(sig: SignalsV2, d: D, inner_rows: np.ndarray, seasons_of_rows: np.ndarray, trials: int,
                     seed: int, top_frac: float = 0.02) -> tuple[dict, pd.DataFrame]:
    """Random search (seeded) over signed sparse group weights; objective = -(mean per-season Brier)
    - 0.5*SD(per-season Brier) on ALL inner games using a least-squares slope and normal link.
    Final weights = mean of the top `top_frac` of trials (robust to single-trial luck)."""
    from scipy.stats import norm
    rng = np.random.default_rng(seed)
    G = sig.G.to_numpy()[inner_rows]
    y = (d.margin - d.line)[inner_rows]
    keep = (y != 0) & ~np.isnan(y)
    G, y, ss = G[keep], y[keep], seasons_of_rows[keep]
    cover = (y > 0).astype(float)
    useasons = np.unique(ss)
    groups = list(sig.G.columns)
    W = rng.uniform(0, 1, (trials, len(groups))) * (rng.uniform(0, 1, (trials, len(groups))) < 0.5)
    W *= rng.choice([-1.0, 1.0], W.shape)
    W[0] = 0
    for j, g in enumerate(groups):
        if g in ORIGINAL_WEIGHTS:
            W[0, j] = ORIGINAL_WEIGHTS[g]
    W = W / np.maximum(np.abs(W).sum(1, keepdims=True), 1e-9)
    idx = G @ W.T  # rows x trials
    b = (idx * y[:, None]).sum(0) / np.maximum((idx ** 2).sum(0), 1e-12)
    p = norm.cdf(idx * b / 13.5)
    sq = (p - cover[:, None]) ** 2
    per = np.stack([sq[ss == s].mean(0) for s in useasons])  # seasons x trials
    obj = -(per.mean(0) + 0.5 * per.std(0))
    log = pd.DataFrame(W, columns=[f"w_{g}" for g in groups])
    log["objective"] = obj
    log["mean_brier"] = per.mean(0)
    top = np.argsort(-obj)[: max(1, int(trials * top_frac))]
    wbar = W[top].mean(0)
    return {g: float(v) for g, v in zip(groups, wbar)}, log
