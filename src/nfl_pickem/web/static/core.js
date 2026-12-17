// GRIDIRON OS calculation core: ports of nfl_pickem.v2.selection / pricing and app.services.
// Pure functions, no DOM. Verified against the Python implementation by tests/test_web.py.
(function (root) {
  "use strict";

  // Standard normal CDF, Hart (1968) / West (2005) double-precision algorithm (|error| < 1e-14).
  function normCdf(x) {
    const a = Math.abs(x);
    let c;
    if (a > 37) c = 0;
    else {
      const e = Math.exp(-a * a / 2);
      if (a < 7.07106781186547) {
        let b = 3.52624965998911e-02 * a + 0.700383064443688;
        b = b * a + 6.37396220353165; b = b * a + 33.912866078383; b = b * a + 112.079291497871;
        b = b * a + 221.213596169931; b = b * a + 220.206867912376;
        c = e * b;
        b = 8.83883476483184e-02 * a + 1.75566716318264;
        b = b * a + 16.064177579207; b = b * a + 86.7807322029461; b = b * a + 296.564248779674;
        b = b * a + 637.333633378831; b = b * a + 793.826512519948; b = b * a + 440.413735824752;
        c = c / b;
      } else {
        let b = a + 0.65; b = a + 4 / b; b = a + 3 / b; b = a + 2 / b; b = a + 1 / b;
        c = e / b / 2.506628274631;
      }
    }
    return x > 0 ? 1 - c : c;
  }

  const isNum = v => typeof v === "number" && isFinite(v);
  const isInt = L => Math.abs(L - Math.round(L)) < 1e-9;

  function pushProb(mu, sd, L) {
    if (!isInt(L)) return 0;
    const ecm = mu - L;
    return normCdf((0.5 - ecm) / sd) - normCdf((-0.5 - ecm) / sd);
  }

  function condPlatt(mu, sd, L, b) {
    const z = (mu - L) / Math.max(sd, 1);
    return 1 / (1 + Math.exp(-b * z));
  }

  // Price one game for one model at line L (spread_line convention: home expected margin).
  // row: {mu, sd, cal_b, season, game_id}; ctx for stack: {members: {name: rowLookup}, weights: {season: {name: w}}}
  function price(link, row, L, ctx) {
    const mu = row.mu, sd = row.sd;
    if (!isNum(mu) || !isNum(sd) || !isNum(L)) return null;
    const ecm = mu - L;
    if (link === "normal") {
      let ph, pa;
      if (isInt(L)) { ph = 1 - normCdf((0.5 - ecm) / sd); pa = normCdf((-0.5 - ecm) / sd); }
      else { ph = 1 - normCdf((0 - ecm) / sd); pa = normCdf((0 - ecm) / sd); }
      return { p_home: ph, p_away: pa, p_push: 1 - ph - pa, ecm };
    }
    const pp = pushProb(mu, sd, L);
    let pc;
    if (link === "platt") pc = condPlatt(mu, sd, L, row.cal_b);
    else if (link === "stack") {
      const w = (ctx.weights || {})[row.season] || {};
      let logit = 0;
      for (const name of Object.keys(ctx.members)) {
        const m = ctx.members[name](row.game_id);
        let pm = m ? condPlatt(m.mu, m.sd, L, m.cal_b) : NaN;
        pm = Math.min(Math.max(pm, 1e-4), 1 - 1e-4);
        logit += (isNum(w[name]) ? w[name] : 0) * Math.log(pm / (1 - pm));
      }
      pc = 1 / (1 + Math.exp(-logit));
    } else throw new Error("unknown link " + link);
    if (!isNum(pc)) return null;
    return { p_home: (1 - pp) * pc, p_away: (1 - pp) * (1 - pc), p_push: pp, ecm };
  }

  function sideColumns(rows, forced) {
    forced = forced || {};
    return rows.map(r => {
      const engine_side = r.p_home >= r.p_away ? "home" : "away";
      const side = forced[r.game_id] || engine_side;
      const home = side === "home";
      const p_win = home ? r.p_home : r.p_away, p_loss = home ? r.p_away : r.p_home;
      return Object.assign({}, r, { engine_side, pick_side: side, forced: !!forced[r.game_id] && forced[r.game_id] !== engine_side,
        p_win, p_loss, edge: p_win - p_loss });
    });
  }

  const byEdge = (a, b) => (b.edge - a.edge) || (a.game_id < b.game_id ? -1 : a.game_id > b.game_id ? 1 : 0);

  function grade(r) {
    if (!isNum(r.cm)) return Object.assign(r, { pick_cover_margin: NaN, result: "" });
    const m = r.pick_side === "home" ? r.cm : -r.cm;
    return Object.assign(r, { pick_cover_margin: m, result: m > 0 ? "W" : m < 0 ? "L" : "P" });
  }

  // spec: {n (null = all), locked:[], rejected:[], forced:{}, exclude_started, min_edge}
  function selectPicks(board, spec, now) {
    spec = Object.assign({ n: 5, locked: [], rejected: [], forced: {}, exclude_started: true, min_edge: null }, spec || {});
    const locked = new Set(spec.locked), rejected = new Set(spec.rejected);
    let b = sideColumns(board.filter(r => isNum(r.p_home) && isNum(r.p_away)), spec.forced);
    if (spec.exclude_started && now) b = b.filter(r => !(r.kickoff && new Date(r.kickoff) <= now) || locked.has(r.game_id));
    b = b.filter(r => !rejected.has(r.game_id));
    const lk = b.filter(r => locked.has(r.game_id)).map(r => Object.assign(r, { status: "locked" }));
    let pool = b.filter(r => !locked.has(r.game_id));
    if (isNum(spec.min_edge)) pool = pool.filter(r => r.edge >= spec.min_edge);
    pool.sort(byEdge);
    const n = spec.n == null ? b.length : spec.n;
    const k = Math.max(n - lk.length, 0);
    const out = lk.concat(pool.slice(0, k).map(r => Object.assign(r, { status: "model" }))).sort(byEdge);
    out.forEach((r, i) => { r.rank = i + 1; grade(r); });
    return out;
  }

  function groupWeeks(rows) {
    const m = new Map();
    for (const r of rows) {
      const k = r.season * 100 + r.week;
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(r);
    }
    return [...m.entries()].sort((a, b) => a[0] - b[0]).map(e => e[1]);
  }

  function selectAllWeeks(rows, n, minEdge) {
    const ok = rows.filter(r => isNum(r.p_home) && isNum(r.p_away) && isNum(r.line));
    const out = [];
    for (const wk of groupWeeks(ok)) out.push(...selectPicks(wk, { n: n === undefined ? 5 : n, min_edge: minEdge, exclude_started: false }));
    return out;
  }

  function rec(p) {
    let W = 0, L = 0, P = 0;
    for (const r of p) { if (r.result === "W") W++; else if (r.result === "L") L++; else if (r.result === "P") P++; }
    return { W, L, P, pct: W + L ? W / (W + L) : NaN, record: `${W}-${L}-${P}` };
  }

  function periodRows(rows, period) {
    const s = new Set(period.seasons);
    return rows.filter(r => s.has(r.season) && !(period.max_week_2026 && r.season === 2026 && r.week > period.max_week_2026));
  }

  function records(rows, periods, n, weeks) {
    rows = rows.filter(r => r.week >= weeks[0] && r.week <= weeks[1]);
    const out = {};
    for (const [key, per] of Object.entries(periods)) {
      const pr = periodRows(rows, per);
      const p = selectAllWeeks(pr, n).filter(r => r.result !== "");
      let perfect = 0, weeksN = 0;
      const bySeason = new Map();
      for (const wk of groupWeeks(p)) {
        weeksN++;
        const w = wk.filter(r => r.result === "W").length;
        if (w === n) perfect++;
        const s = wk[0].season;
        if (!bySeason.has(s)) bySeason.set(s, { rows: [], perfect: 0 });
        bySeason.get(s).rows.push(...wk);
        if (w === n) bySeason.get(s).perfect++;
      }
      const dec = pr.filter(r => isNum(r.cm) && r.cm !== 0 && isNum(r.p_home) && isNum(r.p_away));
      let brier = NaN;
      if (dec.length) {
        let s = 0;
        for (const r of dec) { const pc = r.p_home / (r.p_home + r.p_away); const y = r.cm > 0 ? 1 : 0; s += (pc - y) ** 2; }
        brier = s / dec.length;
      }
      out[key] = Object.assign({ label: per.label, perfect_weeks: perfect, weeks: weeksN, brier }, rec(p),
        { by_season: [...bySeason.entries()].map(([s, v]) => Object.assign({ season: s, perfect: v.perfect }, rec(v.rows))) });
    }
    return out;
  }

  function weeklySeries(rows, n, seasons, weeks) {
    const s = new Set(seasons);
    const p = selectAllWeeks(rows.filter(r => s.has(r.season) && r.week >= weeks[0] && r.week <= weeks[1]), n).filter(r => r.result !== "");
    let net = 0;
    return groupWeeks(p).map(wk => {
      const x = rec(wk); net += x.W - x.L;
      return { season: wk[0].season, week: wk[0].week, W: x.W, L: x.L, P: x.P, net };
    });
  }

  // Exact distribution of the number of wins (pushes count as not-a-win), independence assumed.
  function winDistribution(pw) {
    let d = [1];
    for (const w of pw) {
      const nd = new Array(d.length + 1).fill(0);
      d.forEach((v, i) => { nd[i] += v * (1 - w); nd[i + 1] += v * w; });
      d = nd;
    }
    return d;
  }

  function selectionSummary(picks) {
    if (!picks.length) return { n: 0 };
    const pw = picks.map(p => p.p_win), pp = picks.map(p => p.p_push);
    const dist = winDistribution(pw);
    return { n: picks.length, expected_wins: pw.reduce((a, b) => a + b, 0), expected_pushes: pp.reduce((a, b) => a + b, 0),
      p_perfect: pw.reduce((a, b) => a * b, 1), win_distribution: dist,
      p_at_least_majority: dist.slice(Math.floor(pw.length / 2) + 1).reduce((a, b) => a + b, 0) };
  }

  const decimalToAmerican = d => !isFinite(d) ? NaN : d >= 2 ? (d - 1) * 100 : -100 / (d - 1);
  const americanToDecimal = a => 1 + (a > 0 ? a / 100 : 100 / -a);

  function parlay(legs, pushRule) {
    const prod = xs => xs.reduce((a, b) => a * b, 1);
    const pw = legs.map(l => l.p_win), pp = legs.map(l => l.p_push);
    let pHit, pAllPush;
    if (pushRule === "loss") { pHit = prod(pw); pAllPush = 0; }
    else { pHit = prod(pw.map((w, i) => w + pp[i])) - prod(pp); pAllPush = prod(pp); }
    const fair = pHit > 0 ? 1 / pHit : Infinity;
    return { legs: legs.length, p_hit: pHit, p_all_push_refund: pAllPush, p_all_win: prod(pw),
      fair_decimal_odds: fair, fair_american_odds: decimalToAmerican(fair) };
  }

  function parlayHistory(rows, legs, seasons, weeks) {
    const s = new Set(seasons);
    const p = selectAllWeeks(rows.filter(r => s.has(r.season) && r.week >= weeks[0] && r.week <= weeks[1]), legs).filter(r => r.result !== "");
    let hits = 0, n = 0, predSum = 0;
    for (const wk of groupWeeks(p)) {
      n++;
      const L = wk.filter(r => r.result === "L").length, W = wk.filter(r => r.result === "W").length;
      if (L === 0 && W > 0) hits++;
      predSum += wk.reduce((a, r) => a * (r.p_win + r.p_push), 1) - wk.reduce((a, r) => a * r.p_push, 1);
    }
    return { weeks: n, hits, hit_rate: n ? hits / n : NaN, mean_predicted: n ? predSum / n : NaN, coin_flip_rate: 0.5 ** legs };
  }

  // Columnar prediction file -> row objects (cm = margin - line, conf = |p_home - p_away|).
  function predRows(P) {
    const out = new Array(P.game_id.length);
    for (let i = 0; i < out.length; i++) {
      const r = { game_id: P.game_id[i], season: P.season[i], week: P.week[i], line: P.line[i], margin: P.margin[i],
        mu: P.mu[i], sd: P.sd[i], cal_b: P.cal_b[i], p_home: P.p_home[i], p_away: P.p_away[i], p_push: P.p_push[i] };
      for (const k of ["line", "margin", "mu", "sd", "cal_b", "p_home", "p_away", "p_push"]) if (r[k] === null) r[k] = NaN;
      r.cm = r.margin - r.line;
      r.conf = Math.abs(r.p_home - r.p_away);
      out[i] = r;
    }
    return out;
  }

  const G = { normCdf, pushProb, condPlatt, price, sideColumns, selectPicks, selectAllWeeks, records, rec, periodRows,
    weeklySeries, winDistribution, selectionSummary, parlay, parlayHistory, decimalToAmerican, americanToDecimal,
    predRows, groupWeeks, isNum, isInt };
  if (typeof module !== "undefined" && module.exports) module.exports = G; else root.G = G;
})(typeof window !== "undefined" ? window : globalThis);
