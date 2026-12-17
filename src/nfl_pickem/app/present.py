"""Turn stored study results into display tables (title, headers, rows of formatted strings)."""
from __future__ import annotations

import pandas as pd


def _p(x, d=1):
    return "—" if x is None or pd.isna(x) else f"{100 * x:.{d}f}%"


def _cell(r):
    return f"{r['record']} ({_p(r['pct'])})" + (" *" if r.get("p_one_sided", 1) < 0.05 else "")


def _pivot(rows, index, column, order_cols=None):
    df = pd.DataFrame(rows)
    df["cell"] = [_cell(r) for r in rows]
    pv = df.pivot_table(index=index, columns=column, values="cell", aggfunc="first")
    if order_cols:
        pv = pv[[c for c in order_cols if c in pv.columns]]
    headers = [index if isinstance(index, str) else " / ".join(index)] + [str(c) for c in pv.columns]
    out = [[str(i) if not isinstance(i, tuple) else " · ".join(map(str, i))] + [v if isinstance(v, str) else "" for v in r]
           for i, r in zip(pv.index, pv.to_numpy())]
    return headers, out


def present(name: str, s: dict) -> dict:
    if not s:
        return {"headline": None, "tables": []}
    T, head = [], None
    star = "* one-sided binomial p < 0.05 vs 50% (not corrected for the number of cells shown)."
    if name == "selection_counts":
        h, r = _pivot(s["rows"], "n", "period", ["development", "validation"])
        df = pd.DataFrame(s["rows"])
        perf = df.pivot_table(index="n", columns="period", values="perfect_weeks", aggfunc="first")
        h += ["perfect weeks (dev / val)"]
        def _pw(n, c):
            v = perf[c].get(n) if c in perf else None
            return "—" if v is None or pd.isna(v) else str(int(v))
        r = [row + [f"{_pw(int(row[0]), 'development')} / {_pw(int(row[0]), 'validation')}"] for row in r]
        T.append({"title": f"{s['model']} · top-n picks per week, Weeks {s['weeks'][0]}-{s['weeks'][1]}", "headers": h, "rows": r, "foot": s["note"] + " " + star})
        best = df[df.period == "development"].sort_values("pct", ascending=False).iloc[0]
        head = f"Best development accuracy at n = {int(best.n)} ({_p(best.pct)}); compare the validation column before trusting any n."
    elif name == "rank_performance":
        for per in ("development", "validation"):
            rows = [r for r in s["rows"] if r["period"] == per and r["rank"] <= 10]
            h, r = _pivot(rows, "model", "rank")
            T.append({"title": f"Each rank on its own · {per}", "headers": h, "rows": r, "foot": s["note"] + " " + star})
    elif name == "market_rank12":
        head = s["verdict"]
        T.append({"title": "Independent checks", "headers": ["test", "record", "pct", "p (one-sided)"],
                  "rows": [[x["test"], x["record"], _p(x["pct"]), f"{x['p_one_sided']:.3f}"] for x in s["sections"]]})
        T.append({"title": "By season (2016-2026, Weeks 1-14)", "headers": ["season", "record", "pct"],
                  "rows": [[x["season"], x["record"], _p(x["pct"])] for x in s["by_season"]],
                  "foot": f"Seasons above 50%: {s['seasons_above_50']} of {len(s['by_season'])}."})
        mc = s["multiple_comparisons"]
        T.append({"title": "Multiple-comparisons correction", "headers": ["cells searched", "observed z", "best z of any cell", "corrected p"],
                  "rows": [[mc["searched_cells"], f"{mc['observed_z']:.2f}", f"{mc['best_z_any_cell']:.2f}", f"{mc['p_value_corrected']:.3f}"]],
                  "foot": mc["note"]})
    elif name == "splits":
        df = pd.DataFrame(s["rows"])
        for dim, d in df.groupby("dimension", sort=False):
            h, r = _pivot(d.to_dict("records"), "value", "period", ["development", "validation"])
            T.append({"title": f"{s['model']} top {s['n']} · by {dim.replace('_', ' ')}", "headers": h, "rows": r})
        if T:
            T[-1]["foot"] = s["note"] + " " + star
    elif name == "thresholds":
        df = pd.DataFrame(s["rows"])
        df["cell"] = [f"{_cell(r)} · {r['picks_per_week']:.1f}/wk" for r in s["rows"]]
        pv = df.pivot_table(index="threshold", columns="block", values="cell", aggfunc="first")
        cols = ["select 2016-2021", "test 2022-2024", "validation 2025-26"]
        T.append({"title": f"{s['model']} · pick up to {s['n']} games with edge ≥ threshold (abstain otherwise)",
                  "headers": ["min edge"] + cols,
                  "rows": [[f"{i:.2f}"] + [pv.loc[i, c] for c in cols] for i in pv.index], "foot": s["note"] + " " + star})
        later = s["chosen_out_of_sample"]
        head = (f"Threshold chosen on 2016-2021: {s['chosen_threshold']:.2f}. Out of sample: "
                + "; ".join(f"{x['block']} {x['record']} ({_p(x['pct'])}, {x['picks_per_week']:.1f} picks/week)" for x in later) + ".")
    elif name == "specialists":
        h, r = _pivot(s["rows"], "specialist", "block", ["select 2016-2020", "test 2021-2024", "validation 2025-26"])
        T.append({"title": "Specialist rules (all candidates)", "headers": h, "rows": r, "foot": s["note"] + " " + star})
        later = s["selected_later_blocks"]
        head = ("Chosen on 2016-2020: " + ", ".join(s["selected_on_2016_2020"]) + ". Later blocks: "
                + "; ".join(f"{x['specialist']} {x['block']} {x['record']} ({_p(x['pct'])})" for x in later) + ".")
    elif name == "playoff_div_features":
        head = (f"Adding playoff-leverage and divisional features changed development Brier by {s['dev_mean_delta']:+.6f} "
                f"(t = {s['dev_t']:.2f}; improved in {s['dev_seasons_improved']} of 9 seasons). "
                + ("Adopted." if s["adopt"] else "Not adopted: they stay as analysis/context, not engine inputs."))
        T.append({"title": "Market-ridge Brier with and without the new features", "headers": ["season", "baseline", "+ features", "delta"],
                  "rows": [[x["season"], f"{x['baseline']:.5f}", f"{x['+ playoff/div x3']:.5f}", f"{x['delta']:+.5f}"] for x in s["by_season"]],
                  "foot": s["note"]})
        T.append({"title": "Playoff-odds calibration (Brier vs actual qualification)", "headers": ["week", "Brier", "team-games"],
                  "rows": [[x["week"], f"{x['brier']:.4f}", x["n"]] for x in s["playoff_odds_calibration"]]})
    return {"headline": head, "tables": T}
