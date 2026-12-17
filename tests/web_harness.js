// Runs the browser calculation core on exported data for tests/test_web.py.
const fs = require("fs"), path = require("path");
const [, , coreFile, siteDir, taskFile] = process.argv;
const G = require(path.resolve(coreFile));
const task = JSON.parse(fs.readFileSync(taskFile, "utf8"));
const meta = JSON.parse(fs.readFileSync(path.join(siteDir, "data/meta.json"), "utf8"));
const load = id => G.predRows(JSON.parse(fs.readFileSync(path.join(siteDir, "data/pred", id.replace(":", "__") + ".json"), "utf8")));
const out = {};
out.cdf = task.cdf.map(G.normCdf);
out.records = task.records.map(([id, n, w]) => G.records(load(id), meta.periods, n, w));
const members = {};
for (const m of meta.models) if (m.id.startsWith("v2:") && m.id !== "v2:10_ensemble") {
  const idx = new Map(load(m.id).map(r => [r.game_id, r])); members[m.id.slice(3)] = g => idx.get(g);
}
out.reprice = task.reprice.map(([id, gid, L]) => {
  const m = meta.models.find(x => x.id === id); const r = load(id).find(x => x.game_id === gid);
  return G.price(m.link, r, L, { members, weights: meta.ensemble_weights });
});
out.select = task.select.map(([id, s, w, spec]) => G.selectPicks(load(id).filter(r => r.season === s && r.week === w), spec, null)
  .map(r => [r.game_id, r.pick_side, r.status, r.rank]));
out.dist = G.winDistribution(task.dist);
out.parlay = task.parlay.map(([legs, rule]) => G.parlay(legs, rule));
out.history = task.history.map(([id, k, seasons, w]) => G.parlayHistory(load(id), k, seasons, w));
process.stdout.write(JSON.stringify(out, (k, v) => (typeof v === "number" && !isFinite(v)) ? null : v));
