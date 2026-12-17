"""User-defined model configurations, run through the same leakage-safe walk-forward as the V2 engines.

A configuration chooses an engine family, its statistical parameters, the feature groups (or, for the
weighted family, signed group weights), the decay-speed variant of the team-strength features, and a
training lookback (number of most recent seasons used for each weekly fit). Probabilities use the same
forward-chained symmetric calibration as V2, so a custom model is directly comparable, and can be
re-priced at contest lines like any engine.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from nfl_pickem.v2 import engines as E
from nfl_pickem.v2 import evaluate as V
from nfl_pickem.v2 import registry as R

FAMILIES = {
    "weighted": {"label": "Weighted factor index", "params": {}},
    "ridge": {"label": "Ridge regression", "params": {"alpha": 300.0, "target": "cover", "shrink": 0.5}},
    "elasticnet": {"label": "Elastic net", "params": {"alpha": 0.2, "l1_ratio": 0.2, "target": "margin"}},
    "gbdt": {"label": "Gradient-boosted trees", "params": {"max_depth": 2, "learning_rate": 0.05, "max_iter": 200}},
    "rf": {"label": "Random forest", "params": {"min_samples_leaf": 80, "max_features": 0.33, "n_estimators": 200}},
    "elo": {"label": "Elo", "params": {"k": 20.0, "hfa": 48.0, "revert": 0.33}},
    "bayes": {"label": "Bayesian hierarchical (team effects)", "params": {"decay": 0.97}},
}
SPEEDS = {"both": None, "m": "_m", "s": "_s"}


def config_id(cfg: dict) -> str:
    return hashlib.sha1(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:10]


def _cols(groups: list[str], speed: str) -> list[str]:
    cols = E.feature_cols(groups)
    if speed in ("m", "s"):
        other = "_s" if speed == "m" else "_m"
        cols = [c for c in cols if not c.endswith(other)]
    return cols


def _lookback(d: E.D, fit, n: int | None):
    if not n:
        return fit
    season = d.F.season.to_numpy()

    def f(tr):
        if len(tr):
            tr = tr[season[tr] > season[tr].max() - n]
        return fit(tr)
    return f


def build_fit(d: E.D, games: pd.DataFrame, cfg: dict):
    fam, p = cfg["engine"], {**FAMILIES[cfg["engine"]]["params"], **cfg.get("params", {})}
    groups = cfg.get("groups") or list(E.V2_GROUPS)
    cols = _cols(groups, cfg.get("speed", "both"))
    from sklearn.linear_model import ElasticNet, Ridge
    if fam == "weighted":
        w = {g: float(v) for g, v in cfg["weights"].items() if float(v) != 0}
        if not w:
            raise ValueError("weighted model needs at least one non-zero group weight")
        sfx = SPEEDS[cfg.get("speed", "both")]
        gmap = {g: [c for c in E.V2_GROUPS[g] if sfx is None or not (c.endswith("_m") or c.endswith("_s")) or c.endswith(sfx)]
                for g in w}
        sig = E.SignalsV2(d, gmap)
        fit = E.index_engine(d, sig.index(w))
    elif fam == "ridge":
        fit = E.linear_engine(d, cols, p["target"], lambda: Ridge(alpha=float(p["alpha"])), shrink=float(p.get("shrink", 1.0)))
    elif fam == "elasticnet":
        fit = E.linear_engine(d, cols, p["target"], lambda: ElasticNet(alpha=float(p["alpha"]), l1_ratio=float(p["l1_ratio"]),
                                                                        max_iter=5000))
    elif fam == "gbdt":
        fit = E.tree_engine(d, cols, "gbdt", {"max_depth": int(p["max_depth"]), "learning_rate": float(p["learning_rate"]),
                                              "max_iter": int(p["max_iter"])})
    elif fam == "rf":
        fit = _rf(d, cols, int(p["min_samples_leaf"]), float(p["max_features"]), int(p["n_estimators"]))
    elif fam == "elo":
        from nfl_pickem.v2.run import elo_columns
        col = elo_columns(d, games, [(float(p["k"]), float(p["hfa"]), float(p["revert"]))])[0]
        fit = E.elo_engine(d, col)
    elif fam == "bayes":
        fit = E.bayes_engine(d, float(p["decay"]))
    else:
        raise ValueError(fam)
    return _lookback(d, fit, cfg.get("lookback_seasons") or None)


def _rf(d, cols, leaf, mf, ntree):
    from sklearn.ensemble import RandomForestRegressor

    def fit(tr):
        X, med = E._X(d, cols, tr)
        y = d.margin[tr]
        m = RandomForestRegressor(n_estimators=ntree, max_features=mf, min_samples_leaf=leaf, oob_score=True, n_jobs=2,
                                  random_state=0).fit(X, y)
        sd = float(np.std(y - m.oob_prediction_))

        def pred(te):
            Xt, _ = E._X(d, cols, te, med)
            return m.predict(Xt), np.full(len(te), sd)
        return pred
    return fit


def run(cfg: dict, progress=None) -> dict:
    """Walk-forward 2014-2026 (calibration needs earlier seasons; metrics reported from 2016)."""
    from nfl_pickem.v2.run import attach, load
    d, games = load()
    fit = build_fit(d, games, cfg)
    refit = {1, 5, 9, 13, 17} if cfg["engine"] in ("gbdt", "rf") else None
    oos = E.walk_forward(d, fit, E.OOS_SEASONS, refit_weeks=refit, progress=progress)
    c = V.calibrate(attach(d, oos))
    params = c.attrs["platt"]
    c["cal_b"] = [params[int(s)][1] for s in c.season]
    c["link"] = "platt"
    c = c[c.season >= 2016]
    cid = config_id(cfg)
    R.CUSTOM.mkdir(parents=True, exist_ok=True)
    R._std(c.copy()).to_parquet(R.CUSTOM / f"{cid}.parquet", index=False)
    m = V.season_metrics(c)
    meta = {**cfg, "id": cid, "created_utc": pd.Timestamp.now(tz="UTC").isoformat(),
            "season_metrics": m.round(5).to_dict("records")}
    (R.CUSTOM / f"{cid}.json").write_text(json.dumps(meta, indent=1, default=float))
    R.load.cache_clear()
    return {"model_id": f"custom:{cid}", "season_metrics": meta["season_metrics"]}
