"""Background jobs: each job runs in its own process (so the web server stays responsive and a crash cannot
take it down), reports progress to SQLite, and stores its result persistently."""
from __future__ import annotations

import multiprocessing as mp
import threading
import time
import traceback

from nfl_pickem.app import store

KINDS = {
    "custom_backtest": "Custom model walk-forward backtest",
    "study": "Statistical investigation",
    "predict_version": "Create immutable prediction version",
    "refresh": "Refresh data + rebuild engines (network required)",
    "weather": "Fetch game-time weather forecasts",
    "sensitivity": "Scenario sensitivity (re-fit and re-predict)",
}


def _progress(jid):
    last = {"t": 0.0}

    def cb(frac: float, msg: str = ""):
        now = time.time()
        if now - last["t"] > 0.5 or frac >= 1:
            last["t"] = now
            j = store.get_job(jid)
            if j and j["status"] == "cancel_requested":
                raise KeyboardInterrupt("cancelled")
            store.update_job(jid, progress=float(min(max(frac, 0), 1)), message=msg[:200])
    return cb


def execute(jid: str) -> None:
    """Runs in the child process."""
    j = store.get_job(jid)
    p, cb = j["params"], _progress(jid)
    try:
        if j["kind"] == "custom_backtest":
            from nfl_pickem.v2 import custom
            res = custom.run(p["config"], progress=cb)
        elif j["kind"] == "study":
            from nfl_pickem.v2 import investigate
            res = investigate.run_study(p["study"], p.get("args", {}), progress=cb)
        elif j["kind"] == "predict_version":
            from nfl_pickem.v2 import live
            cb(0.1, "building board")
            _, vid = live.predict(int(p["season"]), int(p["week"]), note=p.get("note", ""))
            res = {"version_id": vid}
        elif j["kind"] == "refresh":
            res = refresh_pipeline(p, cb)
        elif j["kind"] == "weather":
            from nfl_pickem.app import weather
            res = weather.fetch_week(int(p["season"]), int(p["week"]), progress=cb)
        elif j["kind"] == "sensitivity":
            from nfl_pickem.app import sensitivity
            res = sensitivity.run(p, progress=cb)
        else:
            raise ValueError(j["kind"])
        store.update_job(jid, status="done", progress=1.0, finished_utc=store.now(), result=res, message="done")
    except KeyboardInterrupt:
        store.update_job(jid, status="cancelled", finished_utc=store.now(), message="cancelled")
    except Exception as e:  # noqa: BLE001 - surfaced to the user verbatim
        store.update_job(jid, status="failed", finished_utc=store.now(), error=f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}")


def refresh_pipeline(p: dict, cb) -> dict:
    """Full weekly refresh: nflverse download -> V2 features -> 10 engines walk-forward -> registry -> version."""
    from nfl_pickem.v2 import build, live, registry, run
    season = int(p.get("season", 2026))
    out = {}
    cb(0.02, "downloading nflverse data + rebuilding features")
    build.build(list(range(2012, season + 1)), season)
    out["features"] = "rebuilt"
    cb(0.35, "walk-forward: 10 engines (several minutes)")
    run.run_all()
    cb(0.85, "rebuilding model registry (V1 + V2)")
    registry.rebuild(verbose=False)
    if p.get("week"):
        cb(0.95, "writing prediction version")
        _, vid = live.predict(season, int(p["week"]), note="automatic after refresh")
        out["version_id"] = vid
    return out


class Worker:
    """Single worker thread: one job at a time (jobs are CPU-heavy)."""

    def __init__(self):
        self.thread = None
        self.stop = threading.Event()
        self.current: dict = {}

    def start(self):
        store.fail_interrupted()
        self.thread = threading.Thread(target=self.loop, daemon=True, name="gridiron-jobs")
        self.thread.start()

    def loop(self):
        ctx = mp.get_context("spawn")
        while not self.stop.is_set():
            j = store.next_queued()
            if not j:
                time.sleep(1.0)
                continue
            store.update_job(j["id"], status="running", started_utc=store.now(), message="starting")
            proc = ctx.Process(target=execute, args=(j["id"],), daemon=True)
            proc.start()
            self.current = {"id": j["id"], "proc": proc}
            while proc.is_alive():
                proc.join(1.0)
                cur = store.get_job(j["id"])
                if cur["status"] == "cancel_requested" and proc.is_alive():
                    time.sleep(3)
                    if proc.is_alive():
                        proc.terminate()
                        store.update_job(j["id"], status="cancelled", finished_utc=store.now(), message="terminated")
            cur = store.get_job(j["id"])
            if cur["status"] == "running":
                store.update_job(j["id"], status="failed", finished_utc=store.now(),
                                 error=f"worker process exited with code {proc.exitcode}")
            self.current = {}


def submit(kind: str, params: dict) -> str:
    if kind not in KINDS:
        raise ValueError(kind)
    return store.create_job(kind, params)


def cancel(jid: str) -> None:
    j = store.get_job(jid)
    if j and j["status"] == "queued":
        store.update_job(jid, status="cancelled", finished_utc=store.now())
    elif j and j["status"] == "running":
        store.update_job(jid, status="cancel_requested")
