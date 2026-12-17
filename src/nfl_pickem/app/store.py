"""Persistent application state (SQLite): settings, saved selection boards (immutable snapshots), jobs."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from nfl_pickem import paths

HOME = Path(os.environ.get("GRIDIRON_HOME", paths.ARTIFACTS / "app" / "state"))
DB = HOME / "gridiron.db"
_lock = threading.Lock()

DEFAULT_SETTINGS = {
    "active_model": "v2:10_ensemble",
    "default_picks": "5",
    "contest_name": "CBS Sports pick'em",
    "display_tz": "America/New_York",
    "parlay_push_rule": "reduce",   # reduce = pushed leg drops out; loss = pushed leg loses the parlay
    "contest_weeks": "1:14",
}

SCHEMA = """
create table if not exists settings (key text primary key, value text not null, updated_utc text not null);
create table if not exists boards (
  id text primary key, name text not null, kind text not null, season int not null, week int not null,
  model_id text not null, created_utc text not null);
create table if not exists board_snapshots (
  id text primary key, board_id text not null, created_utc text not null, spec_json text not null,
  lines_json text not null, picks_json text not null, summary_json text not null);
create table if not exists contest_lines (
  season int not null, week int not null, game_id text not null, home_spread real, entered_utc text not null);
create table if not exists jobs (
  id text primary key, kind text not null, params_json text not null, status text not null,
  progress real not null default 0, message text default '', created_utc text not null,
  started_utc text, finished_utc text, result_json text, error text);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    HOME.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        c.executescript(SCHEMA)
        yield c
        c.commit()
    finally:
        c.close()


# ----------------------------------------------------------------------------- settings

def get_settings() -> dict:
    with conn() as c:
        rows = {r["key"]: r["value"] for r in c.execute("select key, value from settings")}
    return {**DEFAULT_SETTINGS, **rows}


def set_setting(key: str, value: str) -> None:
    if key not in DEFAULT_SETTINGS:
        raise KeyError(key)
    with _lock, conn() as c:
        c.execute("insert into settings values (?,?,?) on conflict(key) do update set value=excluded.value, "
                  "updated_utc=excluded.updated_utc", (key, str(value), now()))


# ----------------------------------------------------------------------------- boards

def create_board(name: str, kind: str, season: int, week: int, model_id: str) -> str:
    bid = uuid.uuid4().hex[:10]
    with _lock, conn() as c:
        c.execute("insert into boards values (?,?,?,?,?,?,?)", (bid, name, kind, season, week, model_id, now()))
    return bid


def save_snapshot(board_id: str, spec: dict, lines: dict, picks: list, summary: dict) -> str:
    """Snapshots are append-only: a saved board is never edited, a new snapshot is added."""
    sid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with _lock, conn() as c:
        c.execute("insert into board_snapshots values (?,?,?,?,?,?,?)",
                  (sid, board_id, now(), json.dumps(spec), json.dumps(lines), json.dumps(picks, default=str),
                   json.dumps(summary, default=str)))
    return sid


def list_boards(kind: str | None = None) -> list[dict]:
    q = ("select b.*, (select count(*) from board_snapshots s where s.board_id=b.id) n_snap, "
         "(select max(created_utc) from board_snapshots s where s.board_id=b.id) last_snap from boards b")
    with conn() as c:
        rows = [dict(r) for r in c.execute(q + (" where kind=?" if kind else "") + " order by created_utc desc",
                                           (kind,) if kind else ())]
    return rows


def get_board(board_id: str) -> dict | None:
    with conn() as c:
        b = c.execute("select * from boards where id=?", (board_id,)).fetchone()
        if not b:
            return None
        snaps = [dict(r) for r in c.execute("select * from board_snapshots where board_id=? order by id", (board_id,))]
    out = dict(b)
    for s in snaps:
        for k in ("spec_json", "lines_json", "picks_json", "summary_json"):
            s[k[:-5]] = json.loads(s.pop(k))
    out["snapshots"] = snaps
    return out


# ----------------------------------------------------------------------------- jobs

def create_job(kind: str, params: dict) -> str:
    jid = uuid.uuid4().hex[:12]
    with _lock, conn() as c:
        c.execute("insert into jobs (id, kind, params_json, status, created_utc) values (?,?,?,?,?)",
                  (jid, kind, json.dumps(params), "queued", now()))
    return jid


def update_job(jid: str, **kw) -> None:
    if "result" in kw:
        kw["result_json"] = json.dumps(kw.pop("result"), default=str)
    cols = ", ".join(f"{k}=?" for k in kw)
    with _lock, conn() as c:
        c.execute(f"update jobs set {cols} where id=?", (*kw.values(), jid))


def get_job(jid: str) -> dict | None:
    with conn() as c:
        r = c.execute("select * from jobs where id=?", (jid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["params"] = json.loads(d.pop("params_json"))
    d["result"] = json.loads(d.pop("result_json")) if d.get("result_json") else None
    return d


def list_jobs(limit: int = 50, kind: str | None = None) -> list[dict]:
    with conn() as c:
        rows = c.execute("select id from jobs" + (" where kind=?" if kind else "") + " order by created_utc desc limit ?",
                         ((kind, limit) if kind else (limit,))).fetchall()
    return [get_job(r["id"]) for r in rows]


def next_queued() -> dict | None:
    with conn() as c:
        r = c.execute("select id from jobs where status='queued' order by created_utc limit 1").fetchone()
    return get_job(r["id"]) if r else None


def fail_interrupted() -> None:
    """Jobs left 'running' by a previous server process are marked interrupted at start-up."""
    with _lock, conn() as c:
        c.execute("update jobs set status='interrupted', error='server restarted while running', finished_utc=? "
                  "where status='running'", (now(),))


# ----------------------------------------------------------------------------- contest lines (append-only history)

def set_contest_lines(season: int, week: int, lines: dict[str, float | None]) -> None:
    cur = get_contest_lines(season, week)
    ts = now()
    with _lock, conn() as c:
        for gid, v in lines.items():
            if cur.get(gid) != v:
                c.execute("insert into contest_lines values (?,?,?,?,?)", (season, week, gid, v, ts))


def get_contest_lines(season: int, week: int) -> dict[str, float]:
    with conn() as c:
        rows = c.execute("select game_id, home_spread from contest_lines where season=? and week=? order by rowid",
                         (season, week)).fetchall()
    out = {}
    for r in rows:
        out[r["game_id"]] = r["home_spread"]
    return {k: v for k, v in out.items() if v is not None}


def contest_line_history(season: int, week: int) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("select * from contest_lines where season=? and week=? order by rowid",
                                           (season, week))]
