"""GRIDIRON OS - web application over the nfl-pickem prediction engines.

Run:  PYTHONPATH=src uvicorn nfl_pickem.app.main:app --port 8000
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from nfl_pickem.app import charts, jobs, services as S, store
from nfl_pickem.v2 import investigate as I
from nfl_pickem.v2 import registry as R
from nfl_pickem.v2 import versions
from nfl_pickem.v2.custom import FAMILIES
from nfl_pickem.v2.engines import V2_GROUPS
from nfl_pickem.v2.selection import SelectionSpec, select_picks

HERE = Path(__file__).parent
app = FastAPI(title="GRIDIRON OS", version="1.0")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
T = Jinja2Templates(directory=HERE / "templates")
WORKER = jobs.Worker()

NAV = [("/", "Command Center", "command"), ("/board", "Weekly Prediction Board", "board"),
       ("/matchup", "Matchup Analyzer", "matchup"), ("/pickem", "Pick'em Builder", "pickem"),
       ("/parlay", "Parlay Builder", "parlay"), ("/engines", "Prediction Engine Builder", "engines"),
       ("/lab", "Backtesting Lab", "lab"), ("/tracker", "Performance Tracker", "tracker"),
       ("/data", "Data Center", "data"), ("/settings", "Settings", "settings")]


@app.middleware("http")
async def _auth(request: Request, call_next):
    """Optional HTTP Basic auth: set GRIDIRON_PASSWORD (and optionally GRIDIRON_USER) when exposed publicly."""
    pw = os.environ.get("GRIDIRON_PASSWORD")
    if pw and request.url.path != "/healthz":
        import base64
        import secrets
        user = os.environ.get("GRIDIRON_USER", "gridiron")
        ok = False
        h = request.headers.get("authorization", "")
        if h.lower().startswith("basic "):
            try:
                u, _, p = base64.b64decode(h[6:]).decode().partition(":")
                ok = secrets.compare_digest(u, user) and secrets.compare_digest(p, pw)
            except Exception:
                ok = False
        if not ok:
            from fastapi.responses import Response
            return Response("Authentication required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="GRIDIRON OS"'})
    return await call_next(request)


@app.on_event("startup")
def _start():
    if os.environ.get("GRIDIRON_NO_WORKER") != "1":
        WORKER.start()


# ----------------------------------------------------------------------------- template helpers

def pct(x, d=1):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.{d}f}%"


def signed(x, d=1):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{x:+.{d}f}" if abs(x) >= 0.05 or d > 1 else f"{x:+.{d}f}"


def spread(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return "PK" if x == 0 else f"{x:+g}"


T.env.filters.update(pct=pct, signed=signed, spread=spread, j=lambda o: json.dumps(o, default=str))


def ctx(request: Request, page: str, **kw) -> dict:
    st = store.get_settings()
    season, week = S.current_week()
    prov = S.provenance()
    return {"request": request, "nav": NAV, "page": page, "settings": st, "cur_season": season, "cur_week": week,
            "active_name": R.model_name(st["active_model"]), "prov": prov, "models": R.list_models(),
            "tz": st["display_tz"], "kick": lambda ts: S.fmt_kick(ts, st["display_tz"]), "now": S.utcnow(), **kw}


def _week_args(season, week):
    s0, w0 = S.current_week()
    return int(season or s0), int(week or w0)


def _model(model):
    m = model or store.get_settings()["active_model"]
    if m not in {x["id"] for x in R.list_models()}:
        raise HTTPException(404, f"unknown model {m}")
    return m


def _records(board: pd.DataFrame) -> list[dict]:
    return json.loads(board.to_json(orient="records", date_format="iso"))


# ----------------------------------------------------------------------------- Command Center

@app.get("/", response_class=HTMLResponse)
def command(request: Request):
    st = store.get_settings()
    m, n = st["active_model"], int(st["default_picks"])
    season, week = S.current_week()
    board = S.week_board(m, season, week, store.get_contest_lines(season, week))
    picks = select_picks(board, SelectionSpec(n=n), now=S.utcnow()) if len(board) else board
    rec = S.records(m, n=n, weeks=tuple(int(x) for x in st["contest_weeks"].split(":")))
    lock = board.kickoff_utc.min() if len(board) else None
    vs = versions.list_versions(season, week)
    alerts = []
    if len(board) and board.started.any():
        alerts.append(f"{int(board.started.sum())} game(s) this week have kicked off and are excluded from new picks.")
    if len(picks) and (picks.p_win > 0.6).any():
        alerts.append("A pick shows P(win) above 60%. Historically the ensemble's >60% predictions covered 49% (142 games): treat as overconfident.")
    if rec["historical"]["brier"] >= 0.25:
        alerts.append(f"The active model's development-period Brier ({rec['historical']['brier']:.5f}) is not below the 0.25 coin-flip level: no demonstrated probabilistic skill.")
    if not vs:
        alerts.append("No immutable prediction version exists for this week yet (Data Center → create version).")
    if S.provenance()["stale"]:
        alerts.append("Schedule/line data is more than 36 hours old. Refresh before relying on this week's board.")
    summ = S.selection_summary(picks) if len(picks) else {"n": 0}
    return T.TemplateResponse(request, "command.html", ctx(request, "command", board=_records(board), picks=_records(picks), rec=rec,
                              lock=lock, versions=vs, alerts=alerts, summ=summ, n=n, season=season, week=week,
                              jobs_recent=store.list_jobs(6), chart=charts.dist_bar(summ.get("win_distribution", []))))


# ----------------------------------------------------------------------------- Weekly board

@app.get("/board", response_class=HTMLResponse)
def board_page(request: Request, model: str | None = None, season: int | None = None, week: int | None = None):
    m = _model(model)
    season, week = _week_args(season, week)
    lines = store.get_contest_lines(season, week)
    b = S.week_board(m, season, week, lines)
    cons = S.consensus(season, week) if len(b) else pd.DataFrame(columns=["game_id", "pick_side", "n_engines"])
    if len(b):
        b = b.merge(cons, on=["game_id", "pick_side"], how="left").fillna({"n_engines": 0})
    weeks = S.available_weeks(m)
    return T.TemplateResponse(request, "board.html", ctx(request, "board", model=m, season=season, week=week, board=_records(b),
                              weeks=weeks, lines=lines, line_hist=store.contest_line_history(season, week)))


@app.post("/board/lines")
async def board_lines(request: Request):
    f = await request.form()
    season, week = int(f["season"]), int(f["week"])
    lines = {}
    for k, v in f.items():
        if k.startswith("line__"):
            v = str(v).strip()
            lines[k[6:]] = float(v) if v not in ("", "-") else None
    store.set_contest_lines(season, week, lines)
    back = f.get("back") or f"/board?season={season}&week={week}&model={f.get('model', '')}"
    return RedirectResponse(back, status_code=303)


# ----------------------------------------------------------------------------- Matchup analyzer

@app.get("/matchup", response_class=HTMLResponse)
def matchup(request: Request, game_id: str | None = None, model: str | None = None, line: float | None = None):
    from nfl_pickem.app import matchup as MA
    m = _model(model)
    season, week = S.current_week()
    wk = S.week_games(season, week)
    gid = game_id or (wk.game_id.iloc[0] if len(wk) else None)
    if gid is None:
        raise HTTPException(404, "no games")
    data = MA.analyze(gid, m, store.get_settings()["display_tz"], line_override=line)
    sens_jobs = [j for j in store.list_jobs(30, "sensitivity") if j["params"].get("game_id") == gid]
    return T.TemplateResponse(request, "matchup.html", ctx(request, "matchup", g=data, model=m, game_id=gid,
                              week_games=_records(wk), sens_jobs=sens_jobs[:5],
                              sweep=charts.line_sweep(data["sweep"], data["market_line_home"])))


# ----------------------------------------------------------------------------- Pick'em builder

def _spec_from(qp) -> SelectionSpec:
    n_raw = qp.get("n") or store.get_settings()["default_picks"]
    return SelectionSpec(n=None if n_raw == "all" else max(1, int(n_raw)),
                         locked=[k[5:] for k, v in qp.items() if k.startswith("lock_") and v],
                         rejected=[k[4:] for k, v in qp.items() if k.startswith("rej_") and v],
                         forced_side={k[5:]: v for k, v in qp.items() if k.startswith("side_") and v in ("home", "away")},
                         min_edge=float(qp["min_edge"]) if qp.get("min_edge") not in (None, "") else None)


@app.api_route("/pickem", methods=["GET", "POST"], response_class=HTMLResponse)
async def pickem(request: Request):
    qp = dict(request.query_params)
    if request.method == "POST":
        qp.update({k: v for k, v in (await request.form()).items()})
    m = _model(qp.get("model"))
    season, week = _week_args(qp.get("season"), qp.get("week"))
    lines = store.get_contest_lines(season, week)
    for k, v in qp.items():
        if k.startswith("line__") and str(v).strip() not in ("",):
            try:
                lines[k[6:]] = float(v)
            except ValueError:
                pass
    b = S.week_board(m, season, week, lines)
    spec = _spec_from(qp)
    picks = select_picks(b, spec, now=S.utcnow()) if len(b) else b
    summ = S.selection_summary(picks) if len(picks) else {"n": 0}
    saved = None
    if qp.get("action") == "save" and len(picks):
        bid = qp.get("board_id") or store.create_board(qp.get("name") or f"{season} W{week} board", "pickem", season, week, m)
        store.set_contest_lines(season, week, {k[6:]: float(v) for k, v in qp.items() if k.startswith("line__") and str(v).strip()})
        saved = store.save_snapshot(bid, spec.__dict__, lines, _records(picks), summ)
        return RedirectResponse(f"/pickem/saved/{bid}?snap={saved}", status_code=303)
    return T.TemplateResponse(request, "pickem.html", ctx(request, "pickem", model=m, season=season, week=week, board=_records(b),
                              picks=_records(picks), spec=spec, summ=summ, lines=lines, qp=qp,
                              boards=store.list_boards("pickem"), weeks=S.available_weeks(m),
                              chart=charts.dist_bar(summ.get("win_distribution", []))))


@app.get("/pickem/saved/{bid}", response_class=HTMLResponse)
def pickem_saved(request: Request, bid: str, snap: str | None = None):
    b = store.get_board(bid)
    if not b:
        raise HTTPException(404)
    for s in b["snapshots"]:
        ps = pd.DataFrame(s["picks"])
        if len(ps):
            g = S.games().set_index("game_id")
            hm = ps.game_id.map(g.home_margin)
            hcm = hm - ps.line_used
            mm = np.where(ps.pick_side == "home", hcm, -hcm)
            ps["graded"] = np.where(np.isnan(mm), "pending", np.where(mm > 0, "W", np.where(mm < 0, "L", "P")))
            s["picks"] = ps.to_dict("records")
    return T.TemplateResponse(request, "pickem_saved.html", ctx(request, "pickem", b=b, snap=snap))


# ----------------------------------------------------------------------------- Parlay builder

@app.get("/parlay", response_class=HTMLResponse)
def parlay(request: Request, model: str | None = None, season: int | None = None, week: int | None = None,
           legs: str = "", odds: str = "", hist_legs: int = 2):
    m = _model(model)
    season, week = _week_args(season, week)
    st = store.get_settings()
    b = S.week_board(m, season, week, store.get_contest_lines(season, week))
    chosen = [x.split(":") for x in legs.split(",") if ":" in x]
    sel, res, ev = [], None, None
    if len(b) and chosen:
        bb = b.set_index("game_id")
        for gid, side in chosen:
            if gid in bb.index:
                r = bb.loc[gid]
                pw = r.p_home if side == "home" else r.p_away
                sel.append({"game_id": gid, "side": side, "team": r.home_team if side == "home" else r.away_team,
                            "spread": r.home_spread_used if side == "home" else -r.home_spread_used,
                            "p_win": float(pw), "p_push": float(r.p_push), "p_cond": float(pw / (r.p_home + r.p_away)),
                            "agrees": side == r.engine_side})
        res = S.parlay(sel, st["parlay_push_rule"]) if sel else None
        if res and odds.strip():
            try:
                dec = S.american_to_decimal(float(odds))
                ev = {"offered_american": float(odds), "offered_decimal": dec,
                      "ev_per_unit": res["p_hit"] * (dec - 1) - (1 - res["p_hit"] - res["p_all_push_refund"]),
                      "breakeven_p": 1 / dec}
            except (ValueError, ZeroDivisionError):
                ev = {"error": "odds must be American odds such as +260 or -110"}
    hist = {per: S.parlay_history(m, hist_legs, S.PERIODS[per]["seasons"]) for per in ("historical", "validation")}
    return T.TemplateResponse(request, "parlay.html", ctx(request, "parlay", model=m, season=season, week=week, board=_records(b),
                              sel=sel, res=res, ev=ev, legs=legs, odds=odds, hist=hist, hist_legs=hist_legs,
                              weeks=S.available_weeks(m)))


# ----------------------------------------------------------------------------- Engine builder

@app.get("/engines", response_class=HTMLResponse)
def engines(request: Request, family: str = "ridge"):
    models = R.list_models()
    summaries = {}
    for mdl in models:
        try:
            r = S.records(mdl["id"], n=5, weeks=(1, 14))
            summaries[mdl["id"]] = {k: r[k] for k in ("historical", "validation")}
        except Exception:  # noqa: BLE001
            pass
    return T.TemplateResponse(request, "engines.html", ctx(request, "engines", families=FAMILIES, family=family,
                              groups=list(V2_GROUPS), group_cols=V2_GROUPS, summaries=summaries,
                              custom_jobs=store.list_jobs(20, "custom_backtest")))


@app.post("/engines/custom")
async def engines_custom(request: Request):
    f = await request.form()
    fam = f["engine"]
    params = {}
    for k, default in FAMILIES[fam]["params"].items():
        v = f.get(f"p_{k}", default)
        params[k] = v if isinstance(default, str) else float(v)
    cfg = {"name": f.get("name") or f"custom {fam}", "engine": fam, "params": params, "speed": f.get("speed", "both"),
           "lookback_seasons": int(f.get("lookback") or 0)}
    if fam == "weighted":
        cfg["weights"] = {g: float(f.get(f"w_{g}") or 0) for g in V2_GROUPS if float(f.get(f"w_{g}") or 0) != 0}
        if not cfg["weights"]:
            raise HTTPException(400, "set at least one non-zero group weight")
    else:
        cfg["groups"] = [g for g in V2_GROUPS if f.get(f"g_{g}")]
        if fam not in ("elo", "bayes") and not cfg["groups"]:
            raise HTTPException(400, "select at least one feature group")
    jid = jobs.submit("custom_backtest", {"config": cfg})
    return RedirectResponse(f"/lab/job/{jid}", status_code=303)


@app.post("/settings/active")
async def set_active(request: Request):
    f = await request.form()
    _model(f["model"])
    store.set_setting("active_model", f["model"])
    return RedirectResponse(f.get("back") or "/engines", status_code=303)


# ----------------------------------------------------------------------------- Backtesting lab

@app.get("/lab", response_class=HTMLResponse)
def lab(request: Request):
    studies = {k: I.load_study(k) for k in I.STUDIES}
    return T.TemplateResponse(request, "lab.html", ctx(request, "lab", studies=studies, study_names=I.STUDIES,
                              jobs_all=store.list_jobs(40)))


@app.post("/lab/run")
async def lab_run(request: Request):
    f = await request.form()
    if f.get("study") not in I.STUDIES:
        raise HTTPException(400, "unknown study")
    import inspect
    args = {}
    if f.get("model") and "model" in inspect.signature(I.STUDIES[f["study"]][1]).parameters:
        args["model"] = f["model"]
    jid = jobs.submit("study", {"study": f["study"], "args": args})
    return RedirectResponse(f"/lab/job/{jid}", status_code=303)


@app.get("/lab/job/{jid}", response_class=HTMLResponse)
def lab_job(request: Request, jid: str):
    j = store.get_job(jid)
    if not j:
        raise HTTPException(404)
    return T.TemplateResponse(request, "job.html", ctx(request, "lab", j=j, kinds=jobs.KINDS))


@app.post("/jobs/{jid}/cancel")
def job_cancel(jid: str):
    jobs.cancel(jid)
    return RedirectResponse(f"/lab/job/{jid}", status_code=303)


@app.get("/lab/study/{name}", response_class=HTMLResponse)
def lab_study(request: Request, name: str):
    if name not in I.STUDIES:
        raise HTTPException(404)
    from nfl_pickem.app.present import present
    st = I.load_study(name)
    return T.TemplateResponse(request, "study.html", ctx(request, "lab", name=name, title=I.STUDIES[name][0], s=st, view=present(name, st)))


@app.post("/matchup/sensitivity")
async def matchup_sensitivity(request: Request):
    f = await request.form()
    gid = f["game_id"]
    g = S.games().set_index("game_id").loc[gid]
    items = []
    for side in ("home", "away"):
        if f.get(f"qb_{side}"):
            items.append({"type": "qb", "team": g[f"{side}_team"], "qb_id": f[f"qb_{side}"]})
    if str(f.get("temp_f", "")).strip():
        items.append({"type": "temp", "temp_f": float(f["temp_f"])})
    if f.get("inj_side"):
        items.append({"type": "injury", "side": f["inj_side"], "position": f.get("inj_pos", "WR"), "status": f.get("inj_status", "Out")})
    if not items:
        raise HTTPException(400, "choose at least one scenario change")
    jid = jobs.submit("sensitivity", {"game_id": gid, "items": items})
    return RedirectResponse(f"/lab/job/{jid}", status_code=303)


# ----------------------------------------------------------------------------- Performance tracker

@app.get("/tracker", response_class=HTMLResponse)
def tracker(request: Request, model: str | None = None, n: int = 5, weeks: str = "1:14"):
    m = _model(model)
    wk = tuple(int(x) for x in weeks.split(":"))
    rec = S.records(m, n=n, weeks=wk)
    series = S.weekly_series(m, n, list(range(2016, 2027)), wk)
    comp = []
    for mdl in R.list_models():
        try:
            r = S.records(mdl["id"], n=n, weeks=wk)
            comp.append({"id": mdl["id"], "name": mdl["name"], "family": mdl["family"],
                         **{k: r[k]["record"] for k in ("historical", "validation", "prospective")},
                         "hist_pct": r["historical"]["pct"], "val_pct": r["validation"]["pct"], "brier": r["historical"]["brier"]})
        except Exception:  # noqa: BLE001
            pass
    return T.TemplateResponse(request, "tracker.html", ctx(request, "tracker", model=m, n=n, weeks=weeks, rec=rec, comp=comp,
                              chart=charts.cumulative(series)))


# ----------------------------------------------------------------------------- Data center

@app.get("/data", response_class=HTMLResponse)
def data_center(request: Request):
    from nfl_pickem.app import verify, weather
    season, week = S.current_week()
    vlist = {}
    for (s, w) in S.tracked_weeks() + [(season, week)]:
        vlist[(s, w)] = {"versions": versions.list_versions(s, w), "official": versions.official(s, w)}
    return T.TemplateResponse(request, "data.html", ctx(request, "data", vlist=vlist, season=season, week=week,
                              wx=weather.load_week(season, week), qb=verify.qb_report(season, week),
                              jobs_data=[j for j in store.list_jobs(30) if j["kind"] in ("refresh", "weather", "predict_version")]))


@app.post("/data/job")
async def data_job(request: Request):
    f = await request.form()
    kind = f["kind"]
    params = {"season": int(f.get("season") or 0), "week": int(f.get("week") or 0), "note": f.get("note", "")}
    jid = jobs.submit(kind, params)
    return RedirectResponse(f"/lab/job/{jid}", status_code=303)


@app.post("/data/official")
async def data_official(request: Request):
    f = await request.form()
    try:
        versions.designate(int(f["season"]), int(f["week"]), f["version_id"], now=S.utcnow())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return RedirectResponse("/data", status_code=303)


@app.get("/data/version/{season}/{week}/{vid}", response_class=HTMLResponse)
def data_version(request: Request, season: int, week: int, vid: str):
    md = (versions.week_dir(season, week) / vid / "board.md").read_text()
    return T.TemplateResponse(request, "version.html", ctx(request, "data", md=md, vid=vid, season=season, week=week,
                              ok=versions.verify(season, week, vid)))


# ----------------------------------------------------------------------------- Settings

@app.api_route("/settings", methods=["GET", "POST"], response_class=HTMLResponse)
async def settings(request: Request):
    msg = None
    if request.method == "POST":
        f = await request.form()
        for k in store.DEFAULT_SETTINGS:
            if k in f:
                if k == "active_model":
                    _model(f[k])
                if k == "default_picks" and not str(f[k]).isdigit():
                    raise HTTPException(400, "default picks must be a whole number")
                if k == "display_tz":
                    pd.Timestamp.now(tz=f[k])  # validates the zone
                store.set_setting(k, f[k])
        msg = "Saved."
    return T.TemplateResponse(request, "settings.html", ctx(request, "settings", msg=msg))


# ----------------------------------------------------------------------------- JSON API

@app.get("/api/models")
def api_models():
    return R.list_models()


@app.get("/api/board")
def api_board(model: str | None = None, season: int | None = None, week: int | None = None, n: int = 5):
    m = _model(model)
    season, week = _week_args(season, week)
    b = S.week_board(m, season, week, store.get_contest_lines(season, week))
    p = select_picks(b, SelectionSpec(n=n), now=S.utcnow()) if len(b) else b
    return {"model": m, "season": season, "week": week, "board": _records(b), "picks": _records(p)}


@app.get("/api/jobs/{jid}")
def api_job(jid: str):
    j = store.get_job(jid)
    if not j:
        raise HTTPException(404)
    return JSONResponse({k: j[k] for k in ("id", "kind", "status", "progress", "message", "error", "finished_utc")})


def _clean(o):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


@app.get("/api/records")
def api_records(model: str | None = None, n: int = 5, weeks: str = "1:18"):
    return _clean(json.loads(json.dumps(S.records(_model(model), n=n, weeks=tuple(int(x) for x in weeks.split(":"))), default=str)))


@app.get("/healthz")
def healthz():
    s, w = S.current_week()
    return {"ok": True, "current_week": [s, w], "models": len(R.list_models())}
