"""Model registry: every model the app can use, as one standard prediction table.

Standard columns: game_id, season, week, line (spread_line convention), margin (home, NaN if unplayed),
cm (home cover margin at `line`), mu, sd, ecm, p_home, p_away, p_push, conf, link, cal_b.

Models
* v2:<engine>  - the ten V2 engines (walk-forward, out-of-sample from 2014; ensemble from 2016)
* v1:champion  - V1 frozen champion weights (nested-selected weighted model)
* v1:retro_50_20 - V1 retrospective configuration tuned ON 2026 W1-14 outcomes (in-sample, 50-20-0).
                 Shown for comparison only; its 2026 W1-14 record is not a prediction.
* custom:<id>  - user-built configurations (written by backtest jobs)
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from nfl_pickem import paths
from nfl_pickem.v2 import pricing
from nfl_pickem.v2.report import NAMES

V2_OUT = paths.ARTIFACTS / "v2"
STORE = paths.ARTIFACTS / "app" / "predictions"
CUSTOM = paths.ARTIFACTS / "app" / "custom"
STD = ["game_id", "season", "week", "line", "margin", "cm", "mu", "sd", "ecm", "p_home", "p_away", "p_push",
       "conf", "link", "cal_b"]
V1_RETRO_RUN = paths.ARTIFACTS / "runs" / "20261217T122122Z_insample_d4ac89ba13"

MODELS: dict[str, dict] = {}
for k, v in NAMES.items():
    MODELS[f"v2:{k}"] = {"name": v, "family": "V2", "kind": "ensemble" if k == "10_ensemble" else "engine",
                         "honesty": "out-of-sample walk-forward (nested hyper-parameters)"}
MODELS["v1:champion"] = {"name": "V1 frozen champion (weighted, 22 groups)", "family": "V1", "kind": "weighted",
                         "honesty": "weights chosen by nested search on 2016-2026; frozen 2026-12-17"}
MODELS["v1:retro_50_20"] = {"name": "V1 retrospective 50-20 configuration", "family": "V1", "kind": "weighted",
                            "honesty": "IN-SAMPLE: tuned on 2026 W1-14 outcomes. Not a prediction for those weeks."}


def _std(df: pd.DataFrame) -> pd.DataFrame:
    for c in STD:
        if c not in df:
            df[c] = np.nan
    return df[STD + [c for c in df.columns if c not in STD]]


def build_v2() -> dict[str, pd.DataFrame]:
    out = {}
    for k in NAMES:
        if k == "10_ensemble":
            continue
        f = pd.read_parquet(V2_OUT / f"final_{k}.parquet")
        cal = {}
        for hp in f.hp.unique():
            cal[hp] = pricing.platt_slopes(pd.read_parquet(V2_OUT / "oos" / f"oos_{k}__{hp}.parquet"))
        f["cal_b"] = [cal[h][int(s)] for h, s in zip(f.hp, f.season)]
        f["link"] = "platt"
        out[f"v2:{k}"] = _std(f)
    e = pd.read_parquet(V2_OUT / "final_10_ensemble.parquet")
    e["link"] = "stack"
    out["v2:10_ensemble"] = _std(e)
    return out


def ensemble_weights() -> pd.DataFrame:
    return pd.read_csv(V2_OUT / "ensemble_weights_by_season.csv")


def build_v1(cfg: dict, seasons=range(2016, 2027)) -> pd.DataFrame:
    from nfl_pickem.backtest import engine
    from nfl_pickem.models.weighted import WeightedConfig
    F = pd.read_parquet(paths.PROCESSED / "features.parquet")
    games = pd.read_parquet(paths.PROCESSED / "games.parquet")
    data = engine.Data.from_frames(F, games)
    cache = engine.SignalCache(data)
    wc = WeightedConfig(**{k: v for k, v in cfg.items() if k in ("weights", "speed", "residualize", "signs", "late_info", "name")})
    _, board = engine.run_weighted(data, cache, wc, list(seasons), weeks=(1, 22), n=5)
    hm = board.game_id.map(games.set_index("game_id").home_margin)
    t = pd.DataFrame({"game_id": board.game_id, "season": board.season, "week": board.week, "line": board.spread_line,
                      "margin": hm})
    t["cm"] = t.margin - t.line
    t["mu"] = t.line + board.exp_home_cover_margin
    # recover the residual SD the V1 engine used (constant per run) from its probabilities
    from scipy.stats import norm
    ok = (board.spread_line % 1 != 0) & board.exp_home_cover_margin.abs().gt(0.3)
    r = board[ok].iloc[0]
    sigma = float(r.exp_home_cover_margin / norm.ppf(1 - r.p_away_cover))
    t["sd"] = sigma
    t["link"] = "normal"
    t = pricing.price(t, t.line)
    return _std(t[t.line.notna()])


def rebuild(verbose: bool = True) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    tabs = build_v2()
    champ = json.loads((paths.ARTIFACTS / "models" / "champion" / "champion.json").read_text())["config"]
    tabs["v1:champion"] = build_v1(champ)
    tabs["v1:retro_50_20"] = build_v1(json.loads((V1_RETRO_RUN / "best_config.json").read_text()))
    for k, t in tabs.items():
        t.to_parquet(STORE / f"{k.replace(':', '__')}.parquet", index=False)
        if verbose:
            print(k, len(t))
    load.cache_clear()


@lru_cache(maxsize=64)
def load(model_id: str) -> pd.DataFrame:
    if model_id.startswith("custom:"):
        return pd.read_parquet(CUSTOM / f"{model_id.split(':', 1)[1]}.parquet")
    f = STORE / f"{model_id.replace(':', '__')}.parquet"
    if not f.exists():
        rebuild(verbose=False)
    return pd.read_parquet(f)


def members() -> dict[str, pd.DataFrame]:
    return {k.split(":", 1)[1]: load(k) for k in MODELS if k.startswith("v2:") and k != "v2:10_ensemble"}


def list_models() -> list[dict]:
    out = [{"id": k, **v} for k, v in MODELS.items()]
    if CUSTOM.exists():
        for f in sorted(CUSTOM.glob("*.json")):
            meta = json.loads(f.read_text())
            out.append({"id": f"custom:{f.stem}", "family": "Custom", "kind": meta.get("engine", "custom"),
                        "name": meta.get("name", f.stem), "honesty": "user configuration, walk-forward out-of-sample",
                        "config": meta})
    return out


def model_name(model_id: str) -> str:
    for m in list_models():
        if m["id"] == model_id:
            return m["name"]
    return model_id


def reprice(model_id: str, rows: pd.DataFrame, line) -> pd.DataFrame:
    """Re-price the given rows of `model_id` at `line` (array aligned with rows)."""
    if rows.empty:
        return rows
    if rows.link.iloc[0] == "stack":
        return pricing.price(rows, line, members(), ensemble_weights())
    return pricing.price(rows, line)
