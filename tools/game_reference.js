/* Builds the coach's reference plan for every level of the "FC Manager" game, with the same simulation engine the
   player uses (html_dashboard/src/simcore.js) and the same rules (gamecore.js).

   Method (greedy search, simulation-based):
     1. start from today's staffing;
     2. while the week misses 98% on time: try every single move (one more person on one team and shift, an early
        picker, buddy training, sorter maintenance, a different break plan) and keep the move with the biggest on-time
        gain per extra dirham (a move that costs nothing and helps is taken first);
     3. then remove people / fixes one at a time while the week still makes 98%, biggest saving first.
   Every candidate is a full simulated week (same seed as the level), so the coach's plan is tested, not estimated.

   Usage: node tools/game_reference.js <base_config.json> <out.json>     (called by build_3d_dashboard.py) */
"use strict";
const fs = require("fs"), path = require("path");
const S = require(path.join(__dirname, "..", "html_dashboard", "src", "simcore.js"));
const G = require(path.join(__dirname, "..", "html_dashboard", "src", "gamecore.js"));

const base = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const outPath = process.argv[3];
let evals = 0;
const cache = new Map();
function run(level, plan) {
  const key = level.id + "|" + JSON.stringify(plan); if (cache.has(key)) return cache.get(key);
  const K = S.kpis(S.simulate(G.config(base, level, plan))); evals++;
  const r = { on_time: K.summary.on_time_rate, late: K.summary.late_orders, cost: K.summary.total_cost_aed, orders: K.summary.orders,
    compliance: K.safety.break_compliance, util: Object.fromEntries(G.ROLES.map(x => [x, K.utilisation[x].utilization])), jams: K.equipment.jams };
  cache.set(key, r); return r;
}
const t0 = Date.now(), levels = [];
for (const level of G.LEVELS) {
  const today = G.todayPlan(base), r0 = run(level, today), steps = [{ change: "today's staffing", plan: today, ...r0 }];
  let plan = today, cur = r0;
  const seenBreaks = new Set([plan.breaks]);             // never switch back to a break plan already tried on this path
  for (let it = 0; it < 40 && cur.on_time < G.TARGET; it++) {
    let best = null;
    for (const mv of G.moves(plan)) {
      if (mv.k === "breaks" && seenBreaks.has(mv.v)) continue;
      const p = G.apply(plan, mv), r = run(level, p), dOt = r.on_time - cur.on_time, dC = G.estimateCost(p) - G.estimateCost(plan);
      if (dOt <= 1e-4) continue;
      const value = dC <= 0 ? 1e9 + dOt : dOt / dC;
      if (!best || value > best.value) best = { p, r, value, mv };
    }
    if (!best) break;
    if (best.p.breaks !== plan.breaks) seenBreaks.add(best.p.breaks);
    steps.push({ change: G.changes(plan, best.p), plan: best.p, ...best.r }); plan = best.p; cur = best.r;
  }
  // prune: drop what is not needed, biggest saving first
  for (let it = 0; it < 30 && cur.on_time >= G.TARGET; it++) {
    let best = null;
    const cands = [];
    for (const r of G.ROLES) for (const s of ["A", "B"]) if (plan[r + s] > 1) cands.push({ k: r + s, d: -1 });
    if (plan.early > 0) cands.push({ k: "early", d: -1 });
    if (plan.training) cands.push({ k: "training", v: false }); if (plan.maintenance) cands.push({ k: "maintenance", v: false });
    for (const mv of cands) {
      const p = G.apply(plan, mv), r = run(level, p); if (r.on_time < G.TARGET) continue;
      const save = G.estimateCost(plan) - G.estimateCost(p); if (save <= 0) continue;
      if (!best || save > best.save) best = { p, r, save };
    }
    if (!best) break;
    steps.push({ change: G.changes(plan, best.p), plan: best.p, ...best.r }); plan = best.p; cur = best.r;
  }
  const budget = Math.ceil(cur.cost * 1.04 / 500) * 500;
  levels.push({ id: level.id, today: { plan: today, ...r0 }, coach: { plan, ...cur }, budget, steps });
  console.error(`level ${level.id}: today ${(r0.on_time * 100).toFixed(2)}% AED ${Math.round(r0.cost)} -> coach ${(cur.on_time * 100).toFixed(2)}% AED ${Math.round(cur.cost)} (${steps.length - 1} steps, budget ${budget})`);
}
fs.writeFileSync(outPath, JSON.stringify({ method: "greedy simulation search (tools/game_reference.js)", evaluations: evals, seconds: (Date.now() - t0) / 1000, levels }, null, 1));
console.error(`done: ${evals} simulated weeks in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
