// GRIDIRON OS - static (GitHub Pages) front end. All numbers come from data/*.json produced by the
// engines (python -m nfl_pickem.web export) or are computed here with core.js (verified against Python).
"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const N = G.isNum;
const pct = (x, d = 1) => N(x) ? (100 * x).toFixed(d) + "%" : "—";
const sgn = (x, d = 1) => N(x) ? (x >= 0 ? "+" : "") + x.toFixed(d) : "—";
const spr = x => !N(x) ? "—" : x === 0 ? "PK" : (x > 0 ? "+" : "") + (+x.toFixed(2));
const resPill = r => r === "W" ? '<span class="pill ok">W</span>' : r === "L" ? '<span class="pill bad">L</span>' : r === "P" ? '<span class="pill">P</span>' : '<span class="mut">pending</span>';
const recfmt = r => r ? `<b>${esc(r.record)}</b> <span class="mut">${pct(r.pct)}</span>` : "—";

// ----------------------------------------------------------------------------- local state
const LS = {
  get(k, d) { try { const v = localStorage.getItem("gridiron." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { localStorage.setItem("gridiron." + k, JSON.stringify(v)); },
};
let META, GAMES, GIDX;
const PRED = new Map(), WEEK = new Map(), STUDY = new Map();
const settings = () => Object.assign({}, META.defaults, LS.get("settings", {}));
const wkKey = (s, w) => `${s}_w${String(w).padStart(2, "0")}`;
const contestLines = (s, w) => LS.get("lines." + wkKey(s, w), {});
function setContestLines(s, w, lines) {
  const old = contestLines(s, w), hist = LS.get("lineHistory", []), now = new Date().toISOString();
  for (const g of new Set([...Object.keys(old), ...Object.keys(lines)]))
    if (old[g] !== lines[g]) hist.push({ entered_utc: now, game_id: g, home_spread: lines[g] ?? null });
  LS.set("lines." + wkKey(s, w), lines); LS.set("lineHistory", hist.slice(-2000));
}

async function getJSON(u) { const r = await fetch(u, { cache: "no-cache" }); if (!r.ok) throw new Error(u + ": " + r.status); return r.json(); }
async function pred(id) {
  if (!PRED.has(id)) PRED.set(id, getJSON(`data/pred/${id.replace(":", "__")}.json`).then(G.predRows).then(applyLive));
  return PRED.get(id);
}

// ----------------------------------------------------------------------------- live final scores
// The published data only changes when the refresh workflow runs. Final scores are read straight from the
// nflverse schedule file (the same source the pipeline uses) each time the page is open, and every 5 minutes.
const SCORES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv";
const LIVE = new Map();             // game_id -> home margin, for games final in nflverse but not yet in the build
let LIVE_AT = null, LIVE_ERR = null;
function parseCsv(text) {
  const rows = []; let row = [], f = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
    else if (c === '"') q = true;
    else if (c === ",") { row.push(f); f = ""; }
    else if (c === "\n") { row.push(f); rows.push(row); row = []; f = ""; }
    else if (c !== "\r") f += c;
  }
  if (f || row.length) { row.push(f); rows.push(row); }
  return rows;
}
function applyLive(rows) {
  for (const r of rows) if (!G.isNum(r.margin) && LIVE.has(r.game_id)) { r.margin = LIVE.get(r.game_id); r.cm = r.margin - r.line; r.live = true; }
  return rows;
}
async function refreshScores() {
  try {
    const r = await fetch(SCORES_URL + "?t=" + Math.floor(Date.now() / 60000), { cache: "no-cache" });
    if (!r.ok) throw new Error("scores feed " + r.status);
    const rows = parseCsv(await r.text()), h = rows[0], ix = k => h.indexOf(k);
    const [iG, iH, iA] = [ix("game_id"), ix("home_score"), ix("away_score")];
    let added = 0;
    for (const x of rows.slice(1)) {
      const g = GIDX.get(x[iG]);
      if (!g || G.isNum(g.home_score) || x[iH] === "" || x[iA] === "" || x[iH] === "NA" || x[iA] === "NA") continue;
      const hs = +x[iH], as = +x[iA];
      if (!Number.isFinite(hs) || !Number.isFinite(as)) continue;
      LIVE.set(x[iG], hs - as); g.home_score = hs; g.away_score = as; g.live = true; added++;
    }
    LIVE_AT = new Date(); LIVE_ERR = null;
    const sn = $("#scoresnote"); if (sn) sn.innerHTML = scoresNote();
    if (added) for (const p of PRED.values()) await p.then(applyLive);
    return added;
  } catch (e) { LIVE_ERR = e.message; const sn = $("#scoresnote"); if (sn) sn.innerHTML = scoresNote(); return 0; }
}
function liveResult(x) {
  if (x.result) return x.result;
  const g = game(x.game_id);
  if (!g || !G.isNum(g.home_score)) return "";
  const m = (x.pick_side === "home" ? 1 : -1) * (g.home_score - g.away_score) + x.pick_spread;
  return m > 0 ? "W" : m < 0 ? "L" : "P";
}
function scoresNote() {
  return LIVE_ERR ? `Live scores unavailable (${esc(LIVE_ERR)}); results appear after the next data refresh.`
    : LIVE_AT ? `Final scores checked ${LIVE_AT.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} (nflverse; usually posted within an hour of the final whistle).` : "";
}
async function weekDetail(s, w) {
  const k = wkKey(s, w);
  if (!META.weeks_detail.some(x => x.season === s && x.week === w)) return null;
  if (!WEEK.has(k)) WEEK.set(k, getJSON(`data/week/${k}.json`));
  return WEEK.get(k);
}
const model = id => META.models.find(m => m.id === id) || META.models[0];
const v2members = () => META.models.filter(m => m.id.startsWith("v2:") && m.id !== "v2:10_ensemble");
async function stackCtx() {
  const members = {};
  for (const m of v2members()) { const idx = new Map((await pred(m.id)).map(r => [r.game_id, r])); members[m.id.slice(3)] = g => idx.get(g); }
  return { members, weights: META.ensemble_weights };
}
const game = gid => GIDX.get(gid);

// ----------------------------------------------------------------------------- boards (port of services.week_board)
async function weekBoard(mid, season, week, contest) {
  const m = model(mid);
  let rows = (await pred(mid)).filter(r => r.season === season && r.week === week).map(r => Object.assign({}, r));
  if (!rows.length) return [];
  contest = contest || {};
  const ctx = m.link === "stack" && rows.some(r => N(contest[r.game_id])) ? await stackCtx() : null;
  const now = new Date();
  for (const r of rows) {
    const g = game(r.game_id) || {};
    Object.assign(r, { home_team: g.home, away_team: g.away, kickoff: g.kickoff, roof: g.roof, div_game: !!g.div, stadium: g.stadium,
      started: g.kickoff ? new Date(g.kickoff) <= now : false, market_home_spread: -r.line });
    const c = contest[r.game_id];
    r.contest_home_spread = N(c) ? c : NaN;
    r.line_used = N(c) ? -c : r.line;
    r.line_source = N(c) ? "contest" : "market";
    if (r.line_used !== r.line) {
      const p = G.price(m.link, r, r.line_used, ctx);
      if (p) Object.assign(r, p);
      r.cm = r.margin - r.line_used;
    } else r.ecm = r.mu - r.line;
    r.proj_home_spread = -r.mu; r.home_spread_used = -r.line_used;
    r.p_home_cond = r.p_home / (r.p_home + r.p_away);
  }
  rows = G.sideColumns(rows).map(r => {
    const home = r.pick_side === "home";
    r.pick_team = home ? r.home_team : r.away_team;
    r.pick_spread = home ? r.home_spread_used : -r.home_spread_used;
    r.exp_cover_margin = home ? r.ecm : -r.ecm;
    r.p_cover_cond = home ? r.p_home_cond : 1 - r.p_home_cond;
    const m2 = N(r.cm) ? (home ? r.cm : -r.cm) : NaN;
    r.result = !N(m2) ? "" : m2 > 0 ? "W" : m2 < 0 ? "L" : "P";
    return r;
  });
  return rows.sort((a, b) => (a.kickoff || "").localeCompare(b.kickoff || "") || a.game_id.localeCompare(b.game_id));
}
async function consensus(season, week, n) {
  const out = {};
  for (const m of META.models.filter(m => m.id.startsWith("v2:"))) {
    const b = await weekBoard(m.id, season, week);
    for (const p of G.selectPicks(b, { n, exclude_started: false })) { const k = p.game_id + "|" + p.pick_side; out[k] = (out[k] || 0) + 1; }
  }
  return out;
}
function pickRows(board, sel) {
  const byId = new Map(board.map(r => [r.game_id, r]));
  return sel.map(p => {
    const r = byId.get(p.game_id), home = p.pick_side === "home";
    return Object.assign({}, r, p, { pick_team: home ? r.home_team : r.away_team, pick_spread: home ? r.home_spread_used : -r.home_spread_used });
  });
}

// ----------------------------------------------------------------------------- charts (ports of app/charts.py)
const ACC = "#4ade80", ACC2 = "#60a5fa", GRID = "#263041", TXT = "#94a3b8";
const svg = (w, h, b) => `<svg viewBox="0 0 ${w} ${h}" class="chart" role="img" preserveAspectRatio="xMidYMid meet">${b}</svg>`;
function distBar(dist, w = 420, h = 150) {
  if (!dist || !dist.length) return "";
  const n = dist.length, bw = (w - 40) / n, mx = Math.max(...dist) || 1;
  return svg(w, h, dist.map((p, i) => {
    const bh = (h - 40) * p / mx, x = 30 + i * bw;
    return `<rect x="${(x + 2).toFixed(1)}" y="${(h - 22 - bh).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${bh.toFixed(1)}" rx="2" fill="${i === n - 1 ? ACC : ACC2}"><title>${i} wins: ${(100 * p).toFixed(1)}%</title></rect>` +
      `<text x="${(x + bw / 2).toFixed(1)}" y="${h - 8}" fill="${TXT}" font-size="10" text-anchor="middle">${i}</text>` +
      `<text x="${(x + bw / 2).toFixed(1)}" y="${(h - 26 - bh).toFixed(1)}" fill="${TXT}" font-size="9" text-anchor="middle">${(100 * p).toFixed(0)}%</text>`;
  }).join(""));
}
function lineSweep(sweep, market, w = 520, h = 200) {
  if (!sweep.length) return "";
  const xs = sweep.map(s => s.home_spread), x0 = Math.min(...xs), x1 = Math.max(...xs);
  const X = v => 40 + (w - 60) * (v - x0) / Math.max(x1 - x0, 1e-9), Y = p => 10 + (h - 40) * (1 - p);
  let o = `<line x1="40" x2="${w - 20}" y1="${Y(.5)}" y2="${Y(.5)}" stroke="${GRID}" stroke-dasharray="4 4"/>`;
  for (const [k, col, sw] of [["p_home", ACC, 2], ["p_away", ACC2, 2], ["p_push", "#f59e0b", 1.5]])
    o += `<polyline points="${sweep.map(s => X(s.home_spread).toFixed(1) + "," + Y(s[k]).toFixed(1)).join(" ")}" fill="none" stroke="${col}" stroke-width="${sw}"/>`;
  if (N(market) && market >= x0 && market <= x1) o += `<line x1="${X(market)}" x2="${X(market)}" y1="10" y2="${h - 30}" stroke="#e2e8f0" stroke-dasharray="2 3"/>`;
  const step = Math.max(1, Math.round((x1 - x0) / 8));
  for (let v = Math.ceil(x0); v <= x1 + .01; v += step) o += `<text x="${X(v).toFixed(1)}" y="${h - 12}" fill="${TXT}" font-size="10" text-anchor="middle">${v > 0 ? "+" : ""}${v}</text>`;
  for (const p of [.25, .5, .75]) o += `<text x="34" y="${(Y(p) + 3).toFixed(1)}" fill="${TXT}" font-size="10" text-anchor="end">${p * 100}%</text>`;
  return svg(w, h, o);
}
function cumulative(series, w = 760, h = 220) {
  if (!series.length) return "";
  const y = series.map(s => s.net), lo = Math.min(...y, 0), hi = Math.max(...y, 0);
  const X = i => 40 + (w - 60) * i / Math.max(y.length - 1, 1), Y = v => 10 + (h - 40) * (hi - v) / Math.max(hi - lo, 1);
  let o = `<line x1="40" x2="${w - 20}" y1="${Y(0)}" y2="${Y(0)}" stroke="${GRID}"/>`;
  o += `<polyline points="${y.map((v, i) => X(i).toFixed(1) + "," + Y(v).toFixed(1)).join(" ")}" fill="none" stroke="${ACC}" stroke-width="1.8"/>`;
  series.forEach((s, i) => { if (i === 0 || s.season !== series[i - 1].season)
    o += `<line x1="${X(i)}" x2="${X(i)}" y1="10" y2="${h - 30}" stroke="${GRID}" stroke-dasharray="2 4"/><text x="${X(i) + 2}" y="${h - 12}" fill="${TXT}" font-size="10">${s.season}</text>`; });
  for (const v of [lo, 0, hi]) o += `<text x="34" y="${Y(v) + 3}" fill="${TXT}" font-size="10" text-anchor="end">${v >= 0 ? "+" : ""}${v.toFixed(0)}</text>`;
  return svg(w, h, o);
}
function pctLines(series, w = 760, h = 220) { // [{label,color,points:[[x,pct]]}]
  const xs = series.flatMap(s => s.points.map(p => p[0])); if (!xs.length) return "";
  const x0 = Math.min(...xs), x1 = Math.max(...xs), ys = series.flatMap(s => s.points.map(p => p[1])).filter(N);
  const lo = Math.min(.4, ...ys), hi = Math.max(.65, ...ys);
  const X = v => 40 + (w - 60) * (v - x0) / Math.max(x1 - x0, 1), Y = p => 10 + (h - 40) * (hi - p) / (hi - lo);
  let o = `<line x1="40" x2="${w - 20}" y1="${Y(.5)}" y2="${Y(.5)}" stroke="${GRID}" stroke-dasharray="4 4"/>`;
  for (const s of series) o += `<polyline points="${s.points.filter(p => N(p[1])).map(p => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" ")}" fill="none" stroke="${s.color}" stroke-width="2"/>`;
  for (let v = x0; v <= x1; v++) o += `<text x="${X(v)}" y="${h - 12}" fill="${TXT}" font-size="10" text-anchor="middle">${v}</text>`;
  for (const p of [lo, .5, hi]) o += `<text x="34" y="${Y(p) + 3}" fill="${TXT}" font-size="10" text-anchor="end">${(p * 100).toFixed(0)}%</text>`;
  o += series.map((s, i) => `<text x="${50 + i * 150}" y="22" fill="${s.color}" font-size="11">■ ${esc(s.label)}</text>`).join("");
  return svg(w, h, o);
}

// ----------------------------------------------------------------------------- shared UI pieces
const fmtKick = iso => {
  if (!iso) return "—";
  try { return new Intl.DateTimeFormat("en-US", { timeZone: settings().display_tz, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(iso)); }
  catch (e) { return iso.slice(0, 16); }
};
const modelSelect = (sel, name = "model") => `<label>Model<select name="${name}">${META.models.map(m => `<option value="${esc(m.id)}" ${m.id === sel ? "selected" : ""}>${esc(m.name)}${m.id === settings().active_model ? " (active)" : ""}</option>`).join("")}</select></label>`;
function weekOptions(mid) {
  return pred(mid).then(rows => { const s = new Set(rows.map(r => r.season * 100 + r.week)); return [...s].sort((a, b) => b - a).map(k => [Math.floor(k / 100), k % 100]); });
}
const weekSelect = (weeks, s, w) => `<label>Week<select name="wk">${weeks.map(([a, b]) => `<option value="${a}-${b}" ${a === s && b === w ? "selected" : ""}>${a} W${b}</option>`).join("")}</select></label>`;
const nSelect = (n, name = "n", all = true) => `<label>Picks<select name="${name}">${Array.from({ length: 16 }, (_, i) => i + 1).map(k => `<option ${k === n ? "selected" : ""}>${k}</option>`).join("")}${all ? `<option value="all" ${n == null ? "selected" : ""}>all eligible</option>` : ""}</select></label>`;
const ghWorkflow = f => `https://github.com/${META.repo}/actions/workflows/${f}`;
const fd = form => Object.fromEntries(new FormData(form).entries());
function params() { const q = location.hash.split("?")[1] || ""; return Object.fromEntries(new URLSearchParams(q)); }
function go(page, p) { location.hash = "#/" + page + (p ? "?" + new URLSearchParams(p) : ""); }
function wkParam(p, fallback) { if (p.wk) { const [s, w] = p.wk.split("-").map(Number); return [s, w]; } if (p.season) return [+p.season, +p.week]; return fallback; }
const card = (title, body, extra = "") => `<div class="card ${extra}" style="margin-top:14px">${title ? `<h2>${title}</h2>` : ""}${body}</div>`;
const table = (heads, rows) => `<div class="tw"><table><tr>${heads.map(h => `<th>${h}</th>`).join("")}</tr>${rows.join("")}</table></div>`;
const KPI = (v, l) => `<div><div class="kpi">${v}</div><div class="mut">${l}</div></div>`;

// ----------------------------------------------------------------------------- pages
const PAGES = {};

PAGES.command = async () => {
  const st = settings(), { season, week } = META.current, m = model(st.active_model), n = +st.default_picks || 5;
  const lines = contestLines(season, week);
  const board = await weekBoard(m.id, season, week, lines);
  const picks = pickRows(board, G.selectPicks(board, { n, exclude_started: false }));
  const sm = G.selectionSummary(picks), cons = await consensus(season, week, 5);
  const rec = G.records(await pred(m.id), META.periods, n, st.contest_weeks || [1, 14]);
  const pro = META.tracker[m.id];
  const nLines = Object.keys(lines).length;
  return [`Command Center · ${season} Week ${week}`, `
  <div>
    ${card("This week's picks · " + esc(m.name), picks.length ? table(["#", "Pick", "Line", "Kickoff", "P(win)", "P(push)", "Edge", "Engines", "Result"], picks.map(p => `<tr><td>${p.rank}</td><td><b>${esc(p.pick_team)} ${spr(p.pick_spread)}</b></td><td class="num">${spr(p.home_spread_used)} <span class="mut">${p.line_source}</span></td><td class="mut">${fmtKick(p.kickoff)}${p.started ? " · started" : ""}</td><td class="num">${pct(p.p_win)}</td><td class="num">${pct(p.p_push)}</td><td class="num">${pct(p.edge)}</td><td class="num">${cons[p.game_id + "|" + p.pick_side] || 0}/10</td><td>${resPill(p.result)}</td></tr>`))
      + `<div class="grid g3" style="margin-top:10px">${KPI(sm.expected_wins.toFixed(2), "expected wins")}${KPI(pct(sm.p_perfect), "P(perfect)")}${KPI(pct(sm.p_at_least_majority), "P(majority)")}</div>
      <p class="mut">${nLines ? `Priced at your ${nLines} contest spread(s).` : "Priced at the market line — enter your contest spreads on the <a href='#/board'>board</a>."} <a href="#/pickem">Customise in the Pick'em Builder →</a></p>`
      : "<p class='mut'>No predictions for this week yet.</p>")}
    <div class="grid g2">
    ${card("Record · top " + n + " · " + esc(m.name), `<table style="width:100%">
      <tr><td>${esc(rec.historical.label)}</td><td class="num">${recfmt(rec.historical)}</td></tr>
      <tr><td>${esc(rec.validation.label)}</td><td class="num">${recfmt(rec.validation)}</td></tr>
      <tr><td>${esc((pro || {}).label || "Prospective")}</td><td class="num">${pro && pro.W + pro.L + pro.P ? recfmt(pro) : `<span class="mut">${pro && pro.pending ? pro.pending + " pending" : "none graded yet"}</span>`}</td></tr></table>
      ${m.id === "v1:retro_50_20" ? '<p class="alert">IN-SAMPLE: tuned on 2026 W1-14 outcomes.</p>' : ""}
      <p class="mut">Weeks ${(st.contest_weeks || [1, 14]).join("–")}. <a href="#/tracker">Performance Tracker →</a></p>`)}
    ${card("Data", `<table><tr><td>Site built</td><td>${fmtKick(META.generated_utc)}</td></tr>
      <tr><td>Schedules/lines retrieved</td><td>${fmtKick((META.prov.sources.schedules || {}).retrieved_at_utc)} ${META.prov.stale ? '<span class="pill warn">stale</span>' : '<span class="pill ok">fresh</span>'}</td></tr>
      <tr><td>Prediction versions this week</td><td>${(META.versions.find(v => v.season === season && v.week === week) || { versions: [] }).versions.length}</td></tr></table>
      <p class="mut">Data refreshes automatically (GitHub Actions) Tue, Thu, Sat and Sun. <a href="#/data">Data Center →</a></p>`)}
  </div></div>
  ${card("Engine consensus · how many of the 10 V2 engines have each side in their top 5", table(["Matchup", "Kickoff", "Home", "Away"], board.map(r => `<tr><td><a href="#/matchup?game=${r.game_id}">${esc(r.away_team)} @ ${esc(r.home_team)}</a></td><td class="mut">${fmtKick(r.kickoff)}</td><td class="num">${cons[r.game_id + "|home"] || 0}</td><td class="num">${cons[r.game_id + "|away"] || 0}</td></tr>`)))}`];
};

PAGES.board = async p => {
  const st = settings(), mid = p.model || st.active_model, weeks = await weekOptions(mid);
  const [season, week] = wkParam(p, [META.current.season, META.current.week]);
  const lines = contestLines(season, week), board = await weekBoard(mid, season, week, lines);
  const cons = board.length && season >= 2016 ? await consensus(season, week, 5) : {};
  const hist = LS.get("lineHistory", []).filter(h => (game(h.game_id) || {}).season === season && (game(h.game_id) || {}).week === week);
  setTimeout(() => {
    $("#selform").onsubmit = e => { e.preventDefault(); const f = fd(e.target); go("board", { model: f.model, wk: f.wk }); };
    const lf = $("#linesform"); if (lf) lf.onsubmit = e => {
      e.preventDefault(); const out = {};
      for (const [k, v] of new FormData(lf).entries()) { const t = String(v).trim().replace(/^pk$/i, "0"); if (t !== "" && t !== "-" && isFinite(+t)) out[k.slice(6)] = +t; }
      setContestLines(season, week, out); render();
    };
  });
  return [`Weekly Prediction Board · ${season} W${week}`, `
  <div class="card"><form id="selform" class="inline row">${modelSelect(mid)}${weekSelect(weeks, season, week)}<button>Show</button></form></div>
  ${!board.length ? card("", `<p class="mut">This model has no predictions for ${season} W${week}.</p>`) : `
  <form id="linesform"><div class="card tw" style="margin-top:14px"><h2>Every game · contest spreads re-price the model's probabilities</h2>
  ${table(["Kickoff", "Matchup", "Market home", "Contest home", "Proj. home spread", "SD", "P(home)", "P(push)", "P(away)", "Model side", "Edge", "Exp. margin", "Engines", "Result"],
    board.map(r => `<tr${r.started ? ' style="opacity:.55"' : ""}><td class="mut">${fmtKick(r.kickoff)}${r.started ? " · started" : ""}</td>
    <td><a href="#/matchup?game=${r.game_id}&model=${encodeURIComponent(mid)}">${esc(r.away_team)} @ ${esc(r.home_team)}</a>${r.div_game ? ' <span class="pill">div</span>' : ""}</td>
    <td class="num">${spr(r.market_home_spread)}</td><td><input class="sp" name="line__${r.game_id}" value="${N(r.contest_home_spread) ? r.contest_home_spread : ""}" placeholder="${spr(r.market_home_spread)}"></td>
    <td class="num">${sgn(r.proj_home_spread)}</td><td class="num">${N(r.sd) ? r.sd.toFixed(1) : "—"}</td><td class="num">${pct(r.p_home)}</td><td class="num">${pct(r.p_push)}</td><td class="num">${pct(r.p_away)}</td>
    <td><b>${esc(r.pick_team)} ${spr(r.pick_spread)}</b></td><td class="num">${pct(r.edge)}</td><td class="num">${sgn(r.exp_cover_margin, 2)}</td>
    <td class="num">${season >= 2016 ? (cons[r.game_id + "|" + r.pick_side] || 0) + "/10" : "—"}</td><td>${resPill(r.result)}</td></tr>`))}
  <p><button>Save contest spreads</button> <span class="mut">Enter the HOME team's contest spread (e.g. -3.5; PK = 0). Blank = market line. Saved in this browser with an append-only history (export it in Settings).</span></p></div></form>
  <div class="note" style="margin-top:14px"><b>Reading the probabilities.</b> P(home) + P(push) + P(away) = 100%. A push is only possible on a whole-number line;
  its probability comes from the model's predictive distribution N(projected margin, SD). P(win) elsewhere is <i>unconditional</i> (a push counts as not-a-win);
  P(cover | no push) = P(win) / (1 − P(push)) is shown in the Matchup Analyzer. Edge = P(win) − P(loss), the ranking score.
  Re-pricing uses each model's own link: forward-chained Platt slope (engines 1–9), stacked logits (ensemble), normal (V1).</div>
  ${hist.length ? `<details class="card" style="margin-top:14px"><summary>Contest spread history (${hist.length})</summary><table>${hist.slice().reverse().map(h => `<tr><td>${esc(h.entered_utc)}</td><td>${esc(h.game_id)}</td><td>${h.home_spread == null ? "cleared" : spr(h.home_spread)}</td></tr>`).join("")}</table></details>` : ""}`}`];
};

PAGES.matchup = async p => {
  const st = settings(), mid = p.model || st.active_model;
  let gid = p.game;
  if (!gid) { const b = await weekBoard(mid, META.current.season, META.current.week); gid = b.length ? b[0].game_id : GAMES.game_id[0]; }
  const g = game(gid); if (!g) return ["Matchup Analyzer", card("", "<p>Unknown game.</p>")];
  const lines = contestLines(g.season, g.week), override = N(+p.line) && p.line !== "" ? +p.line : null;
  const cl = override ?? lines[gid], ctx = await stackCtx();
  const models = [];
  for (const m of META.models) {
    const r = (await pred(m.id)).find(x => x.game_id === gid); if (!r) continue;
    const L = N(cl) ? -cl : r.line, pr = L === r.line ? r : Object.assign({}, r, G.price(m.link, r, L, ctx));
    const side = pr.p_home >= pr.p_away ? g.home : g.away;
    models.push({ m, r: pr, side, edge: Math.abs(pr.p_home - pr.p_away) });
  }
  const sel = models.find(x => x.m.id === mid) || models[0];
  const market = N(g.spread_line) ? -g.spread_line : NaN;
  let sweep = [];
  if (sel && N(market)) for (let h = market - 10; h <= market + 10.001; h += .5) { const q = G.price(sel.m.link, sel.r, -h, ctx); if (q) sweep.push(Object.assign({ home_spread: h }, q)); }
  const wd = await weekDetail(g.season, g.week), d = wd ? wd.games[gid] : null;
  const usedLine = N(cl) ? cl : market, sr = sel ? sel.r : null;
  const weekGames = GAMES.game_id.map((x, i) => i).filter(i => GAMES.season[i] === g.season && GAMES.week[i] === g.week);
  setTimeout(() => {
    $("#gform").onsubmit = e => { e.preventDefault(); const f = fd(e.target); go("matchup", { game: f.game, model: f.model, line: f.line }); };
    const sf = $("#scen"); if (sf) sf.oninput = sf.onchange = () => {
      const f = fd(sf), args = [`game=${gid}`];
      if (f.qb) { const [team, id] = f.qb.split("|"); args.push(`qb_team=${team}`, `qb_id=${id}`); }
      if (f.temp) args.push(`temp=${f.temp}`);
      if (f.inj_side) args.push(`inj_side=${f.inj_side}`, `inj_pos=${f.inj_pos}`, `inj_status=${f.inj_status}`);
      $("#scenout").value = args.join("\n");
    };
  });
  const integer = N(usedLine) && G.isInt(usedLine);
  return [`Matchup Analyzer · ${esc(g.away)} @ ${esc(g.home)}`, `
  <div class="card"><form id="gform" class="inline row"><label>Game<select name="game">${weekGames.map(i => `<option value="${GAMES.game_id[i]}" ${GAMES.game_id[i] === gid ? "selected" : ""}>${GAMES.away[i]} @ ${GAMES.home[i]}</option>`).join("")}</select></label>${modelSelect(mid)}
  <label title="Home team's spread to price at (blank = your saved contest line or market)">Home spread<input name="line" class="sp" value="${override ?? ""}" placeholder="${spr(N(lines[gid]) ? lines[gid] : market)}"></label><button>Analyze</button>
  <a class="btn sec" href="#/board?season=${g.season}&week=${g.week}">← ${g.season} W${g.week} board</a></form>
  <p class="mut">${fmtKick(g.kickoff)} · ${esc(g.stadium || "")} · ${esc(g.roof || "")}${g.div ? " · divisional" : ""} · market home ${spr(market)} · total ${N(g.total) ? g.total : "—"}
  ${N(g.home_score) ? ` · <b>Final: ${esc(g.away)} ${g.away_score} – ${esc(g.home)} ${g.home_score}</b>` : ""}</p></div>
  ${card("Every model at home " + spr(usedLine) + (N(cl) ? " (your line)" : " (market)"), table(["Model", "Proj. home spread", "SD", "P(home)", "P(push)", "P(away)", "Side", "Edge"],
    models.map(x => `<tr${x.m.id === mid ? ' style="background:#0f2a1a"' : ""}><td>${esc(x.m.name)}</td><td class="num">${sgn(-x.r.mu)}</td><td class="num">${N(x.r.sd) ? x.r.sd.toFixed(1) : "—"}</td><td class="num">${pct(x.r.p_home)}</td><td class="num">${pct(x.r.p_push)}</td><td class="num">${pct(x.r.p_away)}</td><td><b>${esc(x.side)}</b></td><td class="num">${pct(x.edge)}</td></tr>`)))}
  <div class="grid g2">
  ${card("Line sensitivity · " + esc(sel ? sel.m.name : ""), lineSweep(sweep, market) + `<p class="mut"><span style="color:${ACC}">■</span> P(${esc(g.home)} covers) <span style="color:${ACC2}">■</span> P(${esc(g.away)} covers) <span style="color:#f59e0b">■</span> P(push) as the home spread moves (a push is only possible on whole-number lines, hence the zigzag); dashed = market.</p>`)}
  ${sr ? card("Push, conditional and unconditional probabilities", `<p>At home ${spr(usedLine)} the model projects ${esc(g.home)} ${sgn(-sr.mu)} (SD ${sr.sd.toFixed(1)}).
   ${integer ? `The line is a whole number, so a push (exact margin) has probability <b>${pct(sr.p_push, 2)}</b>.` : "The line has a half point, so a push is impossible (P(push) = 0)."}</p>
   <div class="tw"><table><tr><th></th><th class="num">${esc(g.home)}</th><th class="num">${esc(g.away)}</th></tr>
   <tr><td>Unconditional P(win)<div class='mut' style='font-size:11px'>a push counts as not-a-win; used for ranking, records, parlays</div></td><td class="num">${pct(sr.p_home, 2)}</td><td class="num">${pct(sr.p_away, 2)}</td></tr>
   <tr><td>Conditional P(cover | no push) = P(win) / (1 − P(push))</td><td class="num">${pct(sr.p_home / (sr.p_home + sr.p_away), 2)}</td><td class="num">${pct(sr.p_away / (sr.p_home + sr.p_away), 2)}</td></tr></table></div>`) : ""}
  </div>
  ${d ? matchupDetail(g, d, wd) : card("Context", `<p class="mut">Feature, playoff, QB, injury and weather analysis is published for the current week (${META.current.season} W${META.current.week}) and tracked weeks.</p>`)}`];
};

function matchupDetail(g, d, wd) {
  const po = d.playoff, wx = d.weather;
  const qbRows = (d.qb || []).map(q => `<tr><td>${esc(q.team)}</td><td><b>${esc(q.expected_qb)}</b> <span class="mut">${esc(q.expected_src || "")}</span></td><td>${esc(q.depth_chart_qb || "—")}</td><td>${esc(q.schedule_qb || "—")}</td><td>${esc(q.last_starter || "—")}</td><td>${esc(q.injury_status || "—")}${q.practice_status ? " · " + esc(q.practice_status) : ""}</td><td>${q.verified ? '<span class="pill ok">consistent</span>' : `<span class="pill warn">check</span> <span class="mut">${esc((q.flags || []).join("; "))}</span>`}</td></tr>`);
  const inj = (rows, team) => rows.length ? table(["Player", "Pos", "Status", "Practice", "Injury"], rows.map(r => `<tr><td>${esc(r.player || "")}</td><td>${esc(r.position || "")}</td><td>${esc(r.status || "—")}</td><td class="mut">${esc(r.practice || "")}</td><td class="mut">${esc(r.injury || "")}</td></tr>`)) : `<p class="mut">No ${esc(team)} injury report entries.</p>`;
  const qbOpts = ["home", "away"].flatMap(s => (d.qb_opts[s] || []).map(o => `<option value="${esc((s === "home" ? g.home : g.away) + "|" + o.qb_id)}">${esc(s === "home" ? g.home : g.away)}: ${esc(o.name)} (${o.dropbacks} dropbacks)</option>`)).join("");
  return `<div class="grid g2">
  ${card("Key features (percentile vs 2016–2025)", table(["Feature", "Value", "Percentile", "In engines"], (d.features || []).map(f => `<tr><td>${esc(f.label)}</td><td class="num">${N(f.value) ? f.value.toFixed(3) : "—"}</td><td class="num">${pct(f.pctile, 0)}</td><td>${f.in_engines ? "yes" : '<span class="mut">removed by ablation</span>'}</td></tr>`)) + `<p class="mut">Positive = favours the home team.</p>`)}
  ${card("Playoff picture (Monte Carlo, 2,000 sims as of the lock)", po ? table(["", esc(g.home), esc(g.away)], [
    `<tr><td>P(make playoffs)</td><td class="num">${pct(po.home_p_playoff)}</td><td class="num">${pct(po.away_p_playoff)}</td></tr>`,
    `<tr><td>Leverage: P(playoffs | win) − P(playoffs | loss)</td><td class="num">${pct(po.home_leverage)}</td><td class="num">${pct(po.away_leverage)}</td></tr>`,
    `<tr><td>P(win division)</td><td class="num">${pct(po.home_p_div)}</td><td class="num">${pct(po.away_p_div)}</td></tr>`,
    `<tr><td>Status</td><td class="num">${esc(po.home_status || "—")}</td><td class="num">${esc(po.away_status || "—")}</td></tr>`]) +
    `<p class="mut">Elo (k=20, home advantage 48) simulation of the remaining schedule with the season's seeding format; ties broken randomly (approximation). Tested as engine features: not adopted (see Backtesting Lab).</p>` : "<p class='mut'>No playoff simulation for this game.</p>")}
  </div>
  ${card("Quarterback verification", table(["Team", "Engine's expected QB", "Depth chart", "Schedule listing", "Last starter", "Injury report", "Check"], qbRows) + `<p class="mut">Historical accuracy of the pre-lock expected QB: ${wd.qb_accuracy ? pct(wd.qb_accuracy.accuracy || wd.qb_accuracy.overall) : "see Data Center"}.</p>`)}
  <div class="grid g2">${card(esc(g.home) + " injury report", inj(d.inj_home || [], g.home))}${card(esc(g.away) + " injury report", inj(d.inj_away || [], g.away))}</div>
  ${card("Weather", g.roof === "indoor" ? "<p>Fixed roof: weather not applicable.</p>" : wx && wx.status === "ok" ? `<div class="grid g3">${KPI(wx.temp_f.toFixed(0) + "°F", "temperature (feels " + wx.feels_like_f.toFixed(0) + "°F)")}${KPI(wx.wind_mph.toFixed(0) + " mph", "wind (gusts " + wx.gust_mph.toFixed(0) + ")")}${KPI(N(wx.precip_prob) ? wx.precip_prob.toFixed(0) + "%" : "—", "precipitation chance")}</div><p class="mut">Open-Meteo forecast for ${esc(wx.forecast_hour_utc)}, fetched ${fmtKick(wd.weather_fetched)}. ${wx.retractable ? "Retractable roof — may be closed. " : ""}Venue climatology used by the engines: ${N(d.clim_temp) ? d.clim_temp.toFixed(0) + "°F" : "—"}. Forecasts are not engine inputs (no historical forecast archive to train on); use a scenario below.</p>` :
    `<p class="mut">${wx ? esc(wx.note || (wx.error ? "Forecast request failed: " + wx.error.split(" for url")[0] : wx.status)) : "No forecast fetched yet (fetched with each scheduled refresh within 16 days of kickoff)."} Venue climatology used by the engines: ${N(d.clim_temp) ? d.clim_temp.toFixed(0) + "°F" : "—"}.</p>`)}
  ${card("Sensitivity scenarios (features rebuilt with the production code; every V2 engine re-fitted at the lock)", ((d.sensitivity || []).length ? d.sensitivity.map(s => `<h3>${esc(s.params.label)}</h3><p class="mut">${esc(s.params.reason || "")} · computed ${fmtKick(s.created_utc)}</p>` +
    table(["Engine", "Stored P(home)", "Re-fit baseline", "Scenario", "Δ"], s.rows.map(r => `<tr><td>${esc(r.engine)}</td><td class="num">${pct(r.stored_p_home)}</td><td class="num">${pct(r.base_p_home)}</td><td class="num">${pct(r.scen_p_home)}</td><td class="num">${sgn(100 * (r.scen_p_home - r.base_p_home), 1)} pts</td></tr>`)) + `<p class="mut">${esc(s.note)}</p>`).join("")
    : "<p class='mut'>No scenarios computed for this game yet. QB scenarios are computed automatically when sources disagree or the expected starter is on the injury report.</p>") +
    `<details style="margin-top:10px"><summary>Run your own scenario (GitHub Actions)</summary><form id="scen" class="row" style="margin-top:8px">
     <label>Starting QB<select name="qb"><option value="">no change</option>${qbOpts}</select></label>
     <label>Temperature °F<input name="temp" type="number" step="1" placeholder="climatology"></label>
     <label>Injury<select name="inj_side"><option value="">none</option><option value="home">${esc(g.home)}</option><option value="away">${esc(g.away)}</option></select></label>
     <label>Position<select name="inj_pos">${["QB", "WR", "RB", "TE", "OL", "DL", "LB", "CB", "S"].map(x => `<option ${x === "WR" ? "selected" : ""}>${x}</option>`).join("")}</select></label>
     <label>Status<select name="inj_status"><option>Out</option><option>Doubtful</option><option>Questionable</option></select></label></form>
     <ol class="steps"><li>Copy these inputs:</li></ol><textarea id="scenout" class="copy" style="min-height:70px" readonly>game=${g.game_id}</textarea>
     <ol class="steps" start="2"><li>Open <a href="${ghWorkflow("sensitivity.yml")}" target="_blank" rel="noopener">the Sensitivity workflow</a> → <b>Run workflow</b> and fill in the same fields.</li><li>About 3–5 minutes later the result appears here (the site rebuilds itself).</li></ol></details>`)}`;
}

PAGES.pickem = async p => {
  const st = settings(), s0 = LS.get("pickem", {});
  const mid = p.model || s0.model || st.active_model, weeks = await weekOptions(mid);
  const [season, week] = wkParam(p, s0.wk || [META.current.season, META.current.week]);
  const key = wkKey(season, week), spec = Object.assign({ n: +st.default_picks || 5, locked: [], rejected: [], forced: {}, min_edge: null }, LS.get("spec." + key, {}));
  const lines = contestLines(season, week), board = await weekBoard(mid, season, week, lines);
  const picks = pickRows(board, G.selectPicks(board, spec, new Date())), sm = G.selectionSummary(picks);
  const boards = LS.get("boards", []);
  setTimeout(() => {
    $("#pform").onsubmit = e => {
      e.preventDefault(); const f = new FormData(e.target), get = k => f.get(k);
      const ns = { n: get("n") === "all" ? null : +get("n"), min_edge: get("min_edge") === "" ? null : +get("min_edge"), locked: [], rejected: [], forced: {} };
      const nl = {};
      for (const [k, v] of f.entries()) {
        if (k.startsWith("lock_")) ns.locked.push(k.slice(5));
        else if (k.startsWith("rej_")) ns.rejected.push(k.slice(4));
        else if (k.startsWith("side_") && v) ns.forced[k.slice(5)] = v;
        else if (k.startsWith("line__")) { const t = String(v).trim().replace(/^pk$/i, "0"); if (t !== "" && isFinite(+t)) nl[k.slice(6)] = +t; }
      }
      const [ws, ww] = get("wk").split("-").map(Number);
      LS.set("pickem", { model: get("model"), wk: [ws, ww] });
      if (ws === season && ww === week) { LS.set("spec." + key, ns); setContestLines(season, week, nl); }
      if (e.submitter && e.submitter.value === "save") {
        const name = get("name") || `${season} W${week} board`, bid = get("board_id");
        const snap = { created_utc: new Date().toISOString(), model: mid, spec: ns, lines: nl, summary: sm,
          picks: picks.map(x => ({ rank: x.rank, game_id: x.game_id, pick: `${x.pick_team} ${spr(x.pick_spread)}`, p_win: x.p_win, p_push: x.p_push, edge: x.edge, status: x.status })) };
        let b = boards.find(x => x.id === bid);
        if (!b) { b = { id: Date.now().toString(36), name, season, week, model: mid, snapshots: [] }; boards.push(b); }
        b.snapshots.push(snap); LS.set("boards", boards); go("saved", { id: b.id }); return;
      }
      go("pickem", { model: get("model"), wk: get("wk") });
    };
  });
  return [`Pick'em Builder · ${season} W${week}`, `<form id="pform">
  <div class="card"><div class="row">${modelSelect(mid)}${weekSelect(weeks, season, week)}${nSelect(spec.n)}
  <label title="Abstain from games whose edge P(win) − P(loss) is below this">Min edge<input type="number" step="0.01" min="0" max="1" name="min_edge" value="${spec.min_edge ?? ""}" placeholder="none"></label><button value="calc">Recalculate</button></div>
  <div class="prov">Locked games always stay in; rejected games never appear and the next-best game replaces them automatically; forcing a side scores your side's own edge (it can be negative). Games that have kicked off are excluded unless locked.</div></div>
  <div class="grid g2" style="margin-top:14px">
  <div class="card"><h2>Your selection · ${sm.n} pick(s)</h2>${picks.length ? table(["#", "Pick", "Line", "P(win)", "P(push)", "Edge", "Status", "Result"], picks.map(x => `<tr><td>${x.rank}</td><td><b>${esc(x.pick_team)} ${spr(x.pick_spread)}</b>${x.forced ? ' <span class="pill warn">your side</span>' : ""}</td><td class="num">${spr(x.home_spread_used)} <span class="mut">${x.line_source}</span></td><td class="num">${pct(x.p_win)}</td><td class="num">${pct(x.p_push)}</td><td class="num ${x.edge < 0 ? "bad" : ""}">${pct(x.edge)}</td><td><span class="pill ${x.status}">${x.status}</span></td><td>${resPill(x.result)}</td></tr>`)) +
    `<div class="grid g3" style="margin-top:10px">${KPI(sm.expected_wins.toFixed(2), "expected wins")}${KPI(pct(sm.p_perfect), "P(perfect)")}${KPI(sm.expected_pushes.toFixed(2), "expected pushes")}</div>${distBar(sm.win_distribution)}
    <p class="mut">Distribution of wins (exact, games assumed independent).</p>
    <div class="row" style="margin-top:8px"><label>Board name<input name="name" placeholder="${season} W${week} board"></label><label>Add to saved board<select name="board_id"><option value="">(new board)</option>${boards.map(b => `<option value="${b.id}">${esc(b.name)} · ${b.season} W${b.week}</option>`).join("")}</select></label><button value="save">Save snapshot</button></div>
    <div class="prov">A save is an immutable snapshot (rules, contest lines, picks, probabilities) kept in this browser; saving again adds a snapshot. Export/import in Settings.</div>` : "<p class='mut'>No eligible games.</p>"}</div>
  <div class="card"><h2>Saved boards</h2>${table(["Name", "Week", "Model", "Snapshots"], boards.length ? boards.map(b => `<tr><td><a href="#/saved?id=${b.id}">${esc(b.name)}</a></td><td>${b.season} W${b.week}</td><td class="mut">${esc(b.model)}</td><td class="num">${b.snapshots.length}</td></tr>`) : ['<tr><td colspan=4 class="mut">None yet.</td></tr>'])}</div></div>
  <div class="card tw" style="margin-top:14px"><h2>All games · lock, reject, choose a side, set contest spreads</h2>
  ${table(["Lock", "Reject", "Matchup", "Kickoff", "Market home", "Contest home", "Side", "P(home)", "P(push)", "P(away)", "Model edge"], board.map(r => `<tr${r.started ? ' style="opacity:.55"' : ""}><td><input type="checkbox" name="lock_${r.game_id}" ${spec.locked.includes(r.game_id) ? "checked" : ""}></td><td><input type="checkbox" name="rej_${r.game_id}" ${spec.rejected.includes(r.game_id) ? "checked" : ""}></td>
  <td><a href="#/matchup?game=${r.game_id}">${esc(r.away_team)} @ ${esc(r.home_team)}</a></td><td class="mut">${fmtKick(r.kickoff)}${r.started ? " · started" : ""}</td><td class="num">${spr(r.market_home_spread)}</td>
  <td><input class="sp" name="line__${r.game_id}" value="${N(lines[r.game_id]) ? lines[r.game_id] : ""}" placeholder="${spr(r.market_home_spread)}"></td>
  <td><select name="side_${r.game_id}"><option value="">model (${esc(r.pick_team)})</option><option value="home" ${spec.forced[r.game_id] === "home" ? "selected" : ""}>${esc(r.home_team)}</option><option value="away" ${spec.forced[r.game_id] === "away" ? "selected" : ""}>${esc(r.away_team)}</option></select></td>
  <td class="num">${pct(r.p_home)}</td><td class="num">${pct(r.p_push)}</td><td class="num">${pct(r.p_away)}</td><td class="num">${pct(r.edge)}</td></tr>`))}
  <p><button value="calc">Recalculate</button></p></div></form>`];
};

PAGES.saved = async p => {
  const b = LS.get("boards", []).find(x => x.id === p.id);
  if (!b) return ["Saved board", card("", "<p>Not found in this browser.</p>")];
  const graded = await weekBoard(b.model, b.season, b.week, {});
  const res = new Map(graded.map(r => [r.game_id, r]));
  return [`Saved board · ${esc(b.name)}`, b.snapshots.slice().reverse().map((s, i) => card(`Snapshot ${b.snapshots.length - i} · ${fmtKick(s.created_utc)} · ${esc(s.model)}`,
    table(["#", "Pick", "P(win)", "P(push)", "Edge", "Status", "Result"], s.picks.map(x => {
      const r = res.get(x.game_id), lineHome = N((s.lines || {})[x.game_id]) ? s.lines[x.game_id] : r ? r.market_home_spread : NaN;
      const side = x.pick.split(" ")[0] === (r || {}).home_team ? "home" : "away";
      const m = r && N(r.margin) ? (side === "home" ? r.margin + lineHome : -(r.margin + lineHome)) : NaN;
      return `<tr><td>${x.rank}</td><td><b>${esc(x.pick)}</b></td><td class="num">${pct(x.p_win)}</td><td class="num">${pct(x.p_push)}</td><td class="num">${pct(x.edge)}</td><td>${esc(x.status)}</td><td>${resPill(!N(m) ? "" : m > 0 ? "W" : m < 0 ? "L" : "P")}</td></tr>`;
    })) + `<p class="mut">Expected wins ${s.summary.expected_wins?.toFixed(2)} · P(perfect) ${pct(s.summary.p_perfect)} · rules ${esc(JSON.stringify(s.spec))} · graded at the line saved with the snapshot.</p>`)).join("")];
};

PAGES.parlay = async p => {
  const st = settings(), mid = p.model || st.active_model, weeks = await weekOptions(mid);
  const [season, week] = wkParam(p, [META.current.season, META.current.week]);
  const board = await weekBoard(mid, season, week, contestLines(season, week));
  const legsSel = (p.legs || "").split(",").filter(Boolean).map(x => x.split(":"));
  const rule = p.rule || st.parlay_push_rule;
  const legs = legsSel.map(([gid, side]) => { const r = board.find(x => x.game_id === gid); if (!r) return null; const h = side === "home";
    return { r, side, team: h ? r.home_team : r.away_team, spread: h ? r.home_spread_used : -r.home_spread_used, p_win: h ? r.p_home : r.p_away, p_push: r.p_push }; }).filter(Boolean);
  const res = legs.length ? G.parlay(legs, rule) : null;
  const odds = p.odds !== undefined && p.odds !== "" && isFinite(+p.odds) && Math.abs(+p.odds) >= 100 ? +p.odds : null;
  let ev = null; if (res && odds != null) { const dec = G.americanToDecimal(odds); ev = { be: 1 / dec, ev: res.p_hit * (dec - 1) - (1 - res.p_hit - (rule === "reduce" ? res.p_all_push_refund : 0)) }; }
  const k = Math.max(legs.length, 2), hist = G.parlayHistory(await pred(mid), k, Array.from({ length: 11 }, (_, i) => 2016 + i), [1, 18]);
  setTimeout(() => { $("#lform").onsubmit = e => { e.preventDefault(); const f = new FormData(e.target);
    const lg = [...f.entries()].filter(([a, v]) => a.startsWith("leg_") && v).map(([a, v]) => a.slice(4) + ":" + v);
    go("parlay", { model: f.get("model"), wk: f.get("wk"), legs: lg.join(","), rule: f.get("rule"), odds: f.get("odds") }); }; });
  return [`Parlay Builder · ${season} W${week}`, `<form id="lform"><div class="card"><div class="row">${modelSelect(mid)}${weekSelect(weeks, season, week)}
  <label>Push rule<select name="rule"><option value="reduce" ${rule === "reduce" ? "selected" : ""}>push removes the leg</option><option value="loss" ${rule === "loss" ? "selected" : ""}>push loses</option></select></label>
  <label>Offered American odds<input name="odds" type="number" value="${odds ?? ""}" placeholder="e.g. +600"></label><button>Price parlay</button></div></div>
  <div class="grid g2" style="margin-top:14px"><div class="card"><h2>${legs.length} leg(s)</h2>${res ? table(["Leg", "P(win)", "P(push)"], legs.map(l => `<tr><td><b>${esc(l.team)} ${spr(l.spread)}</b></td><td class="num">${pct(l.p_win)}</td><td class="num">${pct(l.p_push)}</td></tr>`)) +
    `<div class="grid g3" style="margin-top:10px">${KPI(pct(res.p_hit), "P(parlay pays)")}${KPI(res.fair_decimal_odds.toFixed(2), "fair decimal odds")}${KPI(sgn(res.fair_american_odds, 0), "fair American odds")}</div>
    ${ev ? `<div class="note" style="margin-top:10px">At ${sgn(odds, 0)} the break-even probability is ${pct(ev.be)}; the model's is ${pct(res.p_hit)} → expected value <b class="${ev.ev > 0 ? "good" : "bad"}">${sgn(ev.ev, 3)}</b> units per unit staked (model's view only).</div>` : ""}
    <p class="mut">Legs are different games and assumed independent. ${rule === "reduce" ? `If every leg pushes the stake is refunded (${pct(res.p_all_push_refund, 2)}).` : "Any push loses the parlay."}</p>` : "<p class='mut'>Choose a side in two or more games below.</p>"}</div>
  <div class="card"><h2>History · model's top ${k} every week, 2016–2026</h2><table><tr><td>Weeks</td><td class="num">${hist.weeks}</td></tr><tr><td>Parlay hit (no losses)</td><td class="num"><b>${hist.hits}</b> (${pct(hist.hit_rate)})</td></tr>
  <tr><td>Model's average predicted hit rate</td><td class="num">${pct(hist.mean_predicted)}</td></tr><tr><td>Coin-flip rate</td><td class="num">${pct(hist.coin_flip_rate)}</td></tr></table><p class="mut">Out-of-sample predictions, push removes the leg.</p></div></div>
  <div class="card tw" style="margin-top:14px"><h2>Choose legs</h2>${table(["Matchup", "Kickoff", "Leg", "P(home)", "P(push)", "P(away)"], board.map(r => { const cur = (legsSel.find(x => x[0] === r.game_id) || [])[1] || "";
    return `<tr${r.started ? ' style="opacity:.55"' : ""}><td>${esc(r.away_team)} @ ${esc(r.home_team)}</td><td class="mut">${fmtKick(r.kickoff)}</td><td><select name="leg_${r.game_id}"><option value="">—</option><option value="home" ${cur === "home" ? "selected" : ""}>${esc(r.home_team)} ${spr(r.home_spread_used)}</option><option value="away" ${cur === "away" ? "selected" : ""}>${esc(r.away_team)} ${spr(-r.home_spread_used)}</option></select></td><td class="num">${pct(r.p_home)}</td><td class="num">${pct(r.p_push)}</td><td class="num">${pct(r.p_away)}</td></tr>`; }))}
  <p><button>Price parlay</button> <span class="mut">Prices use your contest spreads where entered.</span></p></div></form>`];
};

PAGES.engines = async p => {
  const st = settings(), fam = p.family || "ridge", F = META.families[fam];
  const rows = [];
  for (const m of META.models) {
    const r = G.records(await pred(m.id), META.periods, 5, [1, 14]);
    rows.push(`<tr><td><b>${esc(m.name)}</b>${m.id === st.active_model ? ' <span class="pill ok">active</span>' : ""}<div class="mut" style="font-size:11px">${esc(m.honesty || "")}</div></td><td>${esc(m.family)}</td><td>${esc(m.link)}</td><td class="num">${recfmt(r.historical)}</td><td class="num">${recfmt(r.validation)}</td><td class="num">${N(r.historical.brier) ? r.historical.brier.toFixed(4) : "—"}</td>
    <td><button class="sec" data-act="${esc(m.id)}">${m.id === st.active_model ? "active" : "Make active"}</button></td></tr>`);
  }
  const groups = Object.keys(META.groups);
  setTimeout(() => {
    document.querySelectorAll("[data-act]").forEach(b => b.onclick = () => { LS.set("settings", Object.assign(LS.get("settings", {}), { active_model: b.dataset.act })); render(); });
    $("#famsel").onchange = e => go("engines", { family: e.target.value });
    const cf = $("#cform"), upd = () => {
      const f = new FormData(cf), cfg = { name: f.get("name") || `custom ${fam}`, engine: fam, params: {}, speed: f.get("speed"), lookback_seasons: +f.get("lookback") || 0 };
      for (const [k, d] of Object.entries(F.params)) cfg.params[k] = typeof d === "string" ? f.get("p_" + k) : +f.get("p_" + k);
      if (fam === "weighted") { cfg.weights = {}; for (const g of groups) { const v = +f.get("w_" + g); if (v) cfg.weights[g] = v; } }
      else cfg.groups = groups.filter(g => f.get("g_" + g));
      const ok = fam === "weighted" ? Object.keys(cfg.weights).length > 0 : (["elo", "bayes"].includes(fam) || cfg.groups.length > 0);
      $("#cfgout").value = JSON.stringify(cfg); $("#cfgerr").textContent = ok ? "" : (fam === "weighted" ? "Set at least one non-zero group weight." : "Select at least one feature group.");
    };
    cf.oninput = cf.onchange = upd; upd();
    $("#copy").onclick = e => { e.preventDefault(); $("#cfgout").select(); navigator.clipboard && navigator.clipboard.writeText($("#cfgout").value); e.target.textContent = "Copied"; };
  });
  return ["Prediction Engine Builder", `
  ${card("All models · top 5, Weeks 1–14", table(["Model", "Family", "Probability link", "Historical", "Validation", "Brier (hist.)", ""], rows) + `<p class="mut">The active engine drives the Command Center and is the default everywhere (stored in this browser). Brier 0.2500 = coin flip.</p>`)}
  ${card("Build a custom configuration", `<form id="cform"><div class="row"><label>Family<select id="famsel" name="family">${Object.entries(META.families).map(([k, v]) => `<option value="${k}" ${k === fam ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></label>
   <label>Name<input name="name" placeholder="custom ${fam}"></label>
   ${Object.entries(F.params).map(([k, d]) => k === "target" ? `<label>${k}<select name="p_${k}"><option ${d === "cover" ? "selected" : ""}>cover</option><option ${d === "margin" ? "selected" : ""}>margin</option></select></label>` : `<label>${k}<input name="p_${k}" type="number" step="any" value="${d}"></label>`).join("")}
   <label title="Decay speed of team-strength features">Speed<select name="speed">${META.speeds.map(s => `<option>${s}</option>`).join("")}</select></label>
   <label title="Use only the most recent N seasons in each weekly fit (0 = all)">Lookback seasons<input name="lookback" type="number" min="0" max="12" value="0"></label></div>
   <h3>${fam === "weighted" ? "Feature-group weights (signed)" : "Feature groups"}</h3><div class="grid g3">${groups.map(g => fam === "weighted"
    ? `<label>${esc(g)} <input name="w_${g}" type="number" step="0.1" value="${g === "market" ? 1 : 0}" style="width:70px"></label>`
    : `<label><input type="checkbox" name="g_${g}" ${["market", "elo", "qb_perf", "qb_avail", "sos_epa_sr"].includes(g) ? "checked" : ""}> ${esc(g)} <span class="mut" style="font-size:11px">(${META.groups[g].length})</span></label>`).join("")}</div>
   <h3>Run it</h3><p class="err" id="cfgerr"></p><textarea id="cfgout" class="copy" readonly></textarea>
   <ol class="steps"><li><a href="#" id="copy">Copy the configuration</a>.</li><li>Open <a href="${ghWorkflow("custom-backtest.yml")}" target="_blank" rel="noopener">the Custom backtest workflow</a> → <b>Run workflow</b> → paste it → <b>Run</b>. Progress shows live in the run log.</li>
   <li>About 3–8 minutes later the model appears in every model menu here, walk-forward out-of-sample from 2014 with the same calibration as V2.</li></ol></form>`)}`];
};

PAGES.lab = async p => {
  const mid = p.model || settings().active_model, rows = await pred(mid);
  const curve = { dev: [], val: [] };
  for (let n = 1; n <= 16; n++) {
    const r = G.records(rows, META.periods, n, [1, 14]);
    curve.dev.push([n, r.historical.pct]); curve.val.push([n, r.validation.pct]);
  }
  const ranks = [];
  const all = G.selectAllWeeks(rows.filter(r => r.week <= 14), null);
  for (let k = 1; k <= 10; k++) {
    const sel = all.filter(r => r.rank === k && r.result);
    ranks.push(`<tr><td>${k}</td><td class="num">${recfmt(G.rec(G.periodRows(sel, META.periods.historical)))}</td><td class="num">${recfmt(G.rec(G.periodRows(sel, META.periods.validation)))}</td></tr>`);
  }
  setTimeout(() => { $("#labm").onchange = e => go("lab", { model: e.target.value }); });
  return ["Backtesting Lab", `
  ${card("Statistical investigations", table(["Study", "Last run", "Re-run"], META.studies.map(s => `<tr><td><a href="#/study?name=${s.name}">${esc(s.title)}</a></td><td class="mut">${s.created_utc ? fmtKick(s.created_utc) : "never"}</td><td><a class="btn sec" href="${ghWorkflow("study.yml")}" target="_blank" rel="noopener">Run workflow</a> <span class="mut">study: ${s.name}</span></td></tr>`)) +
    `<div class="prov">Studies use stored out-of-sample predictions. Any rule that is <i>selected</i> (a threshold, a specialist) is chosen on an earlier block and judged on later seasons only. Re-running happens in GitHub Actions (enter the study name, optionally a model id); results publish automatically.</div>`)}
  ${card("Live: accuracy by number of picks and by rank (computed in your browser)", `<div class="row"><label>Model<select id="labm">${META.models.map(m => `<option value="${esc(m.id)}" ${m.id === mid ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></label></div>
   ${pctLines([{ label: "historical 2016–24", color: ACC2, points: curve.dev }, { label: "validation 2025–26", color: ACC, points: curve.val }])}
   <p class="mut">Top-n accuracy (wins / decisions), Weeks 1–14, n = 1…16. Dashed = 50%.</p>
   ${table(["Rank (alone)", "Historical", "Validation"], ranks)}`)}`];
};

PAGES.study = async p => {
  const name = p.name; if (!STUDY.has(name)) STUDY.set(name, getJSON(`data/studies/${name}.json`));
  const s = await STUDY.get(name);
  return [esc(s.title), (s.available ? "" : card("", "<p class='mut'>Not run yet.</p>")) + (s.headline ? `<div class="note">${esc(s.headline)}</div>` : "") +
    s.tables.map(t => card(esc(t.title), table(t.headers.map(esc), t.rows.map(r => `<tr>${r.map((c, i) => `<td${i ? ' class="num"' : ""}>${esc(c)}</td>`).join("")}</tr>`)) + (t.foot ? `<p class="mut">${esc(t.foot)}</p>` : ""))).join("") +
    `<p class="mut">Computed ${fmtKick(s.created_utc)} ${s.args ? "· " + esc(JSON.stringify(s.args)) : ""}. <a href="#/lab">← Lab</a></p>`];
};

PAGES.tracker = async p => {
  const st = settings(), mid = p.model || st.active_model, n = p.n === "all" ? null : +(p.n || st.default_picks || 5);
  const wk = p.weeks === "full" ? [1, 18] : [1, 14], rows = await pred(mid);
  const r = G.records(rows, META.periods, n == null ? 99 : n, wk);
  const series = G.weeklySeries(rows, n == null ? 99 : n, [...META.periods.historical.seasons, ...META.periods.validation.seasons], wk);
  const pro = META.tracker[mid];
  setTimeout(() => { $("#tform").onchange = e => { const f = fd(e.currentTarget); go("tracker", f); }; });
  const per = k => `<div class="card"><h2>${esc(r[k].label)}</h2><div class="kpi">${esc(r[k].record)}</div><div class="mut">${pct(r[k].pct)} · ${r[k].weeks} weeks · perfect weeks ${r[k].perfect_weeks} · Brier ${N(r[k].brier) ? r[k].brier.toFixed(4) : "—"}</div>
    ${table(["Season", "Record", "Pct", "Perfect"], r[k].by_season.map(s => `<tr><td>${s.season}</td><td class="num">${s.record}</td><td class="num">${pct(s.pct)}</td><td class="num">${s.perfect}</td></tr>`))}</div>`;
  return ["Performance Tracker", `<div class="card"><form id="tform" class="row">${modelSelect(mid)}${nSelect(n)}<label>Weeks<select name="weeks"><option value="contest" ${p.weeks !== "full" ? "selected" : ""}>1–14 (contest)</option><option value="full" ${p.weeks === "full" ? "selected" : ""}>1–18</option></select></label></form>
  ${mid === "v1:retro_50_20" ? '<p class="alert">IN-SAMPLE: this configuration was tuned on 2026 W1–14 outcomes; its validation record is not a prediction.</p>' : ""}</div>
  <div class="grid g3" style="margin-top:14px">${per("historical")}${per("validation")}
  <div class="card"><h2>${esc(pro ? pro.label : "Prospective")}</h2>${pro && (pro.W + pro.L + pro.P) ? `<div class="kpi">${esc(pro.record)}</div><div class="mut">${pct(pro.pct)}</div>` : `<p class="mut">${esc((pro && pro.note) || "No graded prospective picks yet.")} ${pro && pro.pending ? pro.pending + " pending." : ""}</p>`}
  ${pro && pro.picks && pro.picks.length ? table(["Week", "#", "Pick", "P(cover)", "Result"], pro.picks.map(x => `<tr><td>${x.season} W${x.week}</td><td>${x.rank}</td><td><b>${esc(x.pick_team)} ${spr(x.pick_spread)}</b></td><td class="num">${pct(x.p_cover)}</td><td>${resPill(liveResult(x))}</td></tr>`)) : ""}
  <p class="mut">Official pre-kickoff versions only (top 5). Never mixed with the periods to the left.</p></div></div>
  ${card("Cumulative wins − losses, week by week (historical + validation)", cumulative(series))}`];
};

PAGES.data = async () => {
  const pv = META.prov, src = Object.entries(pv.sources || {});
  const qa = META.qb_accuracy;
  return ["Data Center", `
  ${card("Raw sources · latest retrieval", table(["Source", "Retrieved (UTC)", "Last-Modified at source", "Files", "sha256"], src.map(([k, r]) => `<tr><td><b>${esc(k)}</b>${r.season ? " " + r.season : ""}<div class="mut" style="font-size:11px;max-width:320px;overflow:hidden;text-overflow:ellipsis">${esc(r.url)}</div></td><td>${esc((r.retrieved_at_utc || "").slice(0, 19))}</td><td class="mut">${esc(r.last_modified || "—")}</td><td class="num">${pv.counts[k]}</td><td class="mut" title="${esc(r.sha256)}">${esc((r.sha256 || "").slice(0, 12))}…</td></tr>`)) +
    `<p class="mut">Schedule data ${N(pv.schedule_age_hours) ? pv.schedule_age_hours.toFixed(0) + " h old at build" : "age unknown"} ${pv.stale ? '<span class="pill warn">stale (> 36 h)</span>' : '<span class="pill ok">fresh</span>'} · site built ${fmtKick(META.generated_utc)} from commit <a href="https://github.com/${META.repo}/commit/${META.commit}" target="_blank" rel="noopener">${esc((META.commit || "").slice(0, 7))}</a>.</p>`)}
  ${card("Immutable prediction versions", META.versions.map(v => `<h3>${v.season} Week ${v.week}</h3>` + table(["Version", "Generated (UTC)", "Lock (UTC)", "Source", "Checksums", "Official"], v.versions.map(x => `<tr><td><a href="${esc(x.url)}" target="_blank" rel="noopener"><code>${esc(x.version_id)}</code></a></td><td>${esc((x.generated_utc || "").slice(0, 19))}</td><td>${esc((x.lock_utc || "").slice(0, 16))}</td><td class="mut">${esc(x.source)}${x.note ? " · " + esc(x.note) : ""}</td><td>${x.verified ? '<span class="pill ok">verified</span>' : '<span class="pill bad">MISMATCH</span>'}</td><td>${x.official ? '<span class="pill ok">official</span>' : ""}</td></tr>`))).join("") +
    `<p class="mut">Every prediction run writes a new read-only version with SHA256SUMS, committed to git (so its timestamp is independently auditable). The official version for a week is the latest generated before the first kickoff, unless another pre-lock version is designated before the lock (<a href="${ghWorkflow("designate.yml")}" target="_blank" rel="noopener">Designate workflow</a>).</p>`)}
  ${card("Automation (GitHub Actions)", table(["Workflow", "What it does", ""], [
    ["refresh.yml", "Downloads nflverse data, rebuilds features, runs all engines, saves a prediction version, grades finished weeks, fetches weather, pre-computes QB scenarios, publishes the site. Scheduled Tue, Thu, Sat, Sun."],
    ["custom-backtest.yml", "Walk-forward backtest of a configuration from the Prediction Engine Builder."], ["study.yml", "Re-runs a statistical study."],
    ["sensitivity.yml", "QB / temperature / injury scenario for one game."], ["designate.yml", "Designates the official pre-lock version for a week."], ["pages.yml", "Builds and publishes this site."]]
    .map(([f, d]) => `<tr><td><code>${f}</code></td><td>${d}</td><td><a class="btn sec" href="${ghWorkflow(f)}" target="_blank" rel="noopener">Open</a></td></tr>`)))}
  ${card("Quarterback accuracy audit", qa ? `<p>Before the lock, the engines' expected starter was the actual starter in <b>${pct(qa.accuracy || qa.overall)}</b> of ${qa.n || qa.team_games || "?"} team-games.</p>${table(["Source of the expected QB", "Accuracy", "Team-games"], (qa.by_source || []).map(x => `<tr><td>${esc(x.source)}</td><td class="num">${pct(x.accuracy)}</td><td class="num">${x.n}</td></tr>`))}
   ${table(["Season", "Accuracy", "Team-games"], (qa.by_season || []).map(x => `<tr><td>${x.season}</td><td class="num">${pct(x.accuracy)}</td><td class="num">${x.n}</td></tr>`))}
   <p class="mut">Actual starter = the QB with the most dropbacks. Misses are why the Matchup Analyzer cross-checks depth charts, schedule listings, last starters and injury reports.</p>` : "<p class='mut'>Not computed.</p>")}`];
};

PAGES.settings = async () => {
  const st = settings();
  setTimeout(() => {
    $("#sform").onsubmit = e => { e.preventDefault(); const f = fd(e.target);
      LS.set("settings", { active_model: f.active_model, default_picks: +f.default_picks, contest_name: f.contest_name, display_tz: f.display_tz, parlay_push_rule: f.parlay_push_rule, contest_weeks: [+f.cw0, +f.cw1] }); render(); };
    $("#export").onclick = () => { const data = {}; for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k.startsWith("gridiron.")) data[k] = localStorage.getItem(k); }
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" })); a.download = "gridiron-local-data.json"; a.click(); };
    $("#import").onchange = async e => { const f = e.target.files[0]; if (!f) return; const data = JSON.parse(await f.text());
      for (const [k, v] of Object.entries(data)) if (k.startsWith("gridiron.")) localStorage.setItem(k, v); render(); };
    $("#clear").onclick = () => { if (confirm("Delete all GRIDIRON OS data stored in this browser (settings, contest lines, saved boards)?")) { Object.keys(localStorage).filter(k => k.startsWith("gridiron.")).forEach(k => localStorage.removeItem(k)); render(); } };
  });
  const tzs = ["America/New_York", "America/Chicago", "America/Denver", "America/Phoenix", "America/Los_Angeles", "America/Anchorage", "Pacific/Honolulu", "Europe/London", "UTC"];
  return ["Settings", `<div class="card" style="max-width:720px"><form id="sform"><div class="grid g2">
  ${modelSelect(st.active_model, "active_model")}
  <label>Default number of picks<input name="default_picks" type="number" min="1" max="16" value="${st.default_picks}"></label>
  <label>Contest name<input name="contest_name" value="${esc(st.contest_name)}"></label>
  <label>Display time zone<select name="display_tz">${tzs.map(t => `<option ${t === st.display_tz ? "selected" : ""}>${t}</option>`).join("")}</select></label>
  <label>Parlay push rule<select name="parlay_push_rule"><option value="reduce" ${st.parlay_push_rule === "reduce" ? "selected" : ""}>push removes the leg</option><option value="loss" ${st.parlay_push_rule === "loss" ? "selected" : ""}>push loses</option></select></label>
  <label>Contest weeks<span class="row"><input name="cw0" type="number" min="1" max="18" value="${(st.contest_weeks || [1, 14])[0]}" style="width:60px"> to <input name="cw1" type="number" min="1" max="18" value="${(st.contest_weeks || [1, 14])[1]}" style="width:60px"></span></label></div>
  <p><button>Save settings</button></p></form></div>
  ${card("Your data", `<p>Settings, contest spreads (with history) and saved boards live in this browser only. Move them between devices with export/import.</p>
   <p class="row"><button class="sec" id="export">Export</button><label class="sec">Import<input type="file" id="import" accept="application/json"></label><button class="sec" id="clear">Clear</button></p>`)}
  ${card("About", `<p class="mut">GRIDIRON OS publishes the nfl-pickem engines (V1 frozen, V2 ten engines, custom configurations) as a static site. Prediction data are produced by GitHub Actions from public nflverse data; every number shown is either a stored engine output or computed in your browser from them with code verified against the Python engine. Source: <a href="https://github.com/${META.repo}" target="_blank" rel="noopener">${META.repo}</a>.</p>`)}`];
};

// ----------------------------------------------------------------------------- shell
const NAV = [["command", "Command Center", "◎"], ["board", "Weekly Prediction Board", "▤"], ["matchup", "Matchup Analyzer", "⚔"], ["pickem", "Pick'em Builder", "✓"], ["parlay", "Parlay Builder", "⛓"],
  ["engines", "Prediction Engine Builder", "⚙"], ["lab", "Backtesting Lab", "⚗"], ["tracker", "Performance Tracker", "↗"], ["data", "Data Center", "⛁"], ["settings", "Settings", "☰"]];
const ALIAS = { saved: "pickem", study: "lab" };
let seq = 0;
async function render() {
  const my = ++seq, page = (location.hash.match(/^#\/(\w+)/) || [])[1] || "command", st = settings();
  $("#nav").innerHTML = NAV.map(([k, l, i]) => `<a href="#/${k}" class="${(ALIAS[page] || page) === k ? "on" : ""}"><span class="ico">${i}</span>${l}</a>`).join("");
  $("#sideinfo").innerHTML = `Active engine<br><b style="color:#e5e7eb">${esc(model(st.active_model).name)}</b><br><br>Current week: ${META.current.season} W${META.current.week}<br>Site built: ${fmtKick(META.generated_utc)}`;
  $("#chips").innerHTML = `<span class="chip">Engine <b>${esc(model(st.active_model).name)}</b></span><span class="chip ${META.prov.stale ? "warn" : "ok"}">Data ${META.prov.stale ? "STALE" : "fresh"} · schedules ${N(META.prov.schedule_age_hours) ? META.prov.schedule_age_hours.toFixed(0) + "h at build" : "?"}</span>`;
  $(".side").classList.remove("open");
  $("#view").classList.add("spin");
  try {
    const [h1, body] = await (PAGES[page] || PAGES.command)(params());
    if (my !== seq) return;
    $("#h1").innerHTML = h1; document.title = h1.replace(/<[^>]+>/g, "") + " · GRIDIRON OS"; $("#view").innerHTML = body;
  } catch (e) {
    console.error(e); if (my === seq) $("#view").innerHTML = card("Something went wrong", `<p class="err">${esc(e.message)}</p>`);
  }
  $("#view").classList.remove("spin");
}
(async function init() {
  $("#menu").onclick = () => $(".side").classList.toggle("open");
  try {
    [META, GAMES] = await Promise.all([getJSON("data/meta.json"), getJSON("data/games.json")]);
  } catch (e) { $("#view").innerHTML = card("Data unavailable", `<p class="err">${esc(e.message)}</p>`); return; }
  GIDX = new Map(GAMES.game_id.map((g, i) => [g, { game_id: g, season: GAMES.season[i], week: GAMES.week[i], home: GAMES.home[i], away: GAMES.away[i], kickoff: GAMES.kickoff[i],
    stadium: GAMES.stadium[i], roof: GAMES.roof[i], div: GAMES.div[i], spread_line: GAMES.spread_line[i] ?? NaN, total: GAMES.total[i] ?? NaN,
    home_score: GAMES.home_score[i] ?? NaN, away_score: GAMES.away_score[i] ?? NaN }]));
  $("#foot").innerHTML = `Sources: nflverse (schedules, consensus lines, play-by-play, injuries, depth charts, snap counts) · predictions: walk-forward out-of-sample engines · contest spreads: entered by you (stored in this browser) · weather: Open-Meteo.
   Built ${fmtKick(META.generated_utc)} · <a href="#/data">Data Center</a> lists every source, timestamp and checksum. Not betting advice: no engine has demonstrated a reliable edge. <span id="scoresnote"></span>`;
  window.addEventListener("hashchange", render);
  await Promise.race([refreshScores(), new Promise(r => setTimeout(r, 4000))]);
  render();
  setInterval(async () => { if (document.visibilityState === "visible" && await refreshScores()) render(); }, 5 * 60 * 1000);
  document.addEventListener("visibilitychange", async () => { if (document.visibilityState === "visible" && (!LIVE_AT || Date.now() - LIVE_AT > 60000) && await refreshScores()) render(); });
})();
