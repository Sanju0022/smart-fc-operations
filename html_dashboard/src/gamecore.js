/* Smart FC — game rules ("FC Manager"): levels, the plan the player can change, how a plan becomes a simulation config,
   scoring and the coach's diagnosis. Pure functions, no DOM: used by the page (game.js) and by Node
   (tools/game_reference.js builds the coach's reference plan for each level with the same simulation engine). */
(function (root) {
"use strict";

const TARGET = 0.98;
const RATE = 30;                               // AED per paid hour (same as the simulation)
const SHIFT_COST = 8 * RATE;                   // a rostered 8-hour shift
const TRAINING_AED_WEEK = 600;                 // illustrative: buddy-training programme for new hires
const MAINT_AED_DAY = 150;                     // illustrative: preventive maintenance of the sorter (5 technician-hours)
const LIMITS = { pick: 24, pack: 10, sort: 4, stage: 6, early: 8, night: 8 };
const ROLES = ["pick", "pack", "sort", "stage"];
const ROLE_NAME = { pick: "Pickers", pack: "Packers", sort: "Sorters", stage: "Dispatch (stagers)" };
const BREAKS = {
  waves: { name: "Two waves (standard)", plan: [[150, 30], [300, 30]], waves: 2, legal: true,
           note: "Half the team goes at 08:30 and 11:00, the other half 30 min later. Nobody works more than about 3 hours without a break." },
  truck: { name: "After the trucks leave", plan: [[240, 30], [360, 30]], waves: 2, legal: true,
           note: "First break at 10:00 / 18:00, right after a truck has left, when the rush is over. Longest stretch about 4.5 hours (legal limit 5)." },
  once:  { name: "Everyone at the same time", plan: [[150, 30], [300, 30]], waves: 1, legal: true,
           note: "Legal, but the whole station stops for 30 minutes twice a shift." },
  none:  { name: "No breaks", plan: [], waves: 1, legal: false,
           note: "Not allowed: UAE law (Federal Decree-Law 33/2021, Art. 18) — no more than 5 hours of work without breaks of at least 1 hour in total." },
};
/* day multipliers are per simulated day: warm-up Sunday, Mon..Sun measured, two drain days */
const LEVELS = [
  { id: 1, name: "Your first week", icon: "🏁", seed: 105, story: "A normal week. Orders follow the usual pattern: busiest on Monday and Tuesday, quiet at the weekend.",
    goal: "Ship 98% on time without overspending.", change: {}, curve: "No surprises — learn the controls." },
  { id: 2, name: "Flu season", icon: "🤧", seed: 102, story: "A flu is going round: on any day, 8 in every 100 people call in sick (normally about 3).",
    goal: "Keep 98% on time when people do not show up.", change: { absence_rate: 0.08 }, curve: "No-shows: 8% instead of 3.4%." },
  { id: 3, name: "Peak hiring", icon: "🧑‍🎓", seed: 103, story: "Demand is up 10% and 30% of your team are brand-new hires starting this week. New people are 50% slower at first and make twice as many picking mistakes.",
    goal: "Get through the learning curve on time.", change: { new_hire_share: 0.30, new_hire_start_hours_max: 0, new_hire_cycle_h: 0, demand: 1.10 }, curve: "30% new hires, demand +10%." },
  { id: 4, name: "Sorter trouble", icon: "🛠️", seed: 104, story: "The sorter is old: it jams about every 2.5 running hours (normally every 8) and each jam takes about 12 minutes to clear.",
    goal: "Ship on time even when the machine stops.", change: { sorter_mtbf_h: 2.5 }, curve: "Sorter jams 3x more often." },
  { id: 5, name: "White Friday sale", icon: "🛍️", seed: 101, story: "Sale week: demand builds from +10% on Monday to +50% on Friday, then eases off over the weekend.",
    goal: "Survive the sale with 98% on time.", change: { day_multiplier: [1.0, 1.10, 1.10, 1.15, 1.35, 1.50, 1.30, 1.15, 1.0, 1.0] }, curve: "Demand +10% to +50% by day." },
];

/* ---- the plan the player edits */
function todayPlan(base) {
  const h = base.headcount;
  return { pickA: h.pick.A, pickB: h.pick.B, packA: h.pack.A, packB: h.pack.B, sortA: h.sort.A, sortB: h.sort.B, stageA: h.stage.A, stageB: h.stage.B,
           early: 0, night: 0, breaks: "waves", training: false, maintenance: false, rule: "cutoff" };
}
const clone = x => JSON.parse(JSON.stringify(x));
function config(base, level, plan) {
  const c = clone(base), L = level.change || {};
  c.seed = level.seed; c.headcount_by_day = null;
  for (const r of ROLES) c.headcount[r] = { A: plan[r + "A"], B: plan[r + "B"] };
  const add = (n, a, b, v) => { if (v > 0) { if (!c.shifts.some(x => x.name === n)) c.shifts.push({ name: n, start: a, end: b }); c.headcount.pick[n] = v; } };
  add("E", 240, 720, plan.early); add("N", 1320, 1800, plan.night);
  if (L.absence_rate !== undefined) c.absence_rate = L.absence_rate;
  if (L.new_hire_share !== undefined) c.new_hire_share = L.new_hire_share;
  if (L.new_hire_start_hours_max !== undefined) c.new_hire_start_hours_max = L.new_hire_start_hours_max;
  if (L.new_hire_cycle_h !== undefined) c.new_hire_cycle_h = L.new_hire_cycle_h;
  if (L.sorter_mtbf_h !== undefined) c.sorter_mtbf_h = L.sorter_mtbf_h;
  if (L.demand) c.base_orders_per_day *= L.demand;
  if (L.day_multiplier) c.day_multiplier = L.day_multiplier.slice();
  const b = BREAKS[plan.breaks] || BREAKS.waves; c.break_plan = clone(b.plan); c.break_waves = b.waves;
  let extra = 0;
  if (plan.training) { c.new_hire_start_mult = 1.3; c.learning_tau_h = 15; extra += TRAINING_AED_WEEK / 7; }
  if (plan.maintenance) { c.sorter_mtbf_h = (c.sorter_mtbf_h || 8) * 2; extra += MAINT_AED_DAY; }
  c.extra_cost_aed_per_day = extra; c.task_priority = plan.rule === "fifo" ? "fifo" : "cutoff";
  return c;
}
/* weekly cost before running (labour + extras); the result screen uses the simulated cost (overtime included) */
function estimateCost(plan) {
  const day = (plan.pickA + plan.pickB + plan.packA + plan.packB + plan.sortA + plan.sortB + plan.stageA + plan.stageB + plan.early) * SHIFT_COST + plan.night * SHIFT_COST * 1.25;
  const inbound = (3 + 3 + 4 + 4) * SHIFT_COST;          // receive 3/3 and stow 4/4 (fixed in the game)                    // receive and stow are not part of the game, but they are paid
  return 7 * (day + inbound) + (plan.training ? TRAINING_AED_WEEK : 0) + (plan.maintenance ? MAINT_AED_DAY * 7 : 0);
}
/* rough workload of each team before running: average daily work / available minutes (teaching aid, not the result) */
function estimateLoad(base, level, plan) {
  const L = level.change || {}, dm = L.day_multiplier ? L.day_multiplier.slice(1, 8) : null;
  const demandDay = base.base_orders_per_day * (L.demand || 1) * (dm ? dm.reduce((a, b) => a + b, 0) / 7 : 1);
  const units = 1 / base.units_geometric_p, show = 1 - (L.absence_rate !== undefined ? L.absence_rate : base.absence_rate);
  const brk = (BREAKS[plan.breaks] || BREAKS.waves).plan.reduce((a, b) => a + b[1], 0), availMin = (480 - brk) * show;
  const nh = L.new_hire_share !== undefined ? L.new_hire_share : base.new_hire_share, slow = 1 + nh * ((plan.training ? 1.3 : base.new_hire_start_mult) - 1) * (L.new_hire_start_hours_max === 0 ? 0.55 : 0.25);
  const mins = { pick: (base.pick_base_min + base.pick_per_unit_min * units) * 1.012, pack: (base.pack_base_min + base.pack_per_unit_min * units) * 1.02, sort: base.sort_mean_min, stage: base.stage_mean_min };
  const out = {};
  for (const r of ROLES) { const people = plan[r + "A"] + plan[r + "B"] + (r === "pick" ? plan.early + plan.night : 0); out[r] = people ? demandDay * mins[r] * slow / (people * availMin) : Infinity; }
  return out;
}

/* ---- scoring */
function score(K, plan, budget) {
  const s = K.summary, cost = s.total_cost_aed !== undefined ? s.total_cost_aed : s.labor_cost_with_premium_aed, legal = (BREAKS[plan.breaks] || BREAKS.waves).legal;
  const safe = legal && K.safety && K.safety.break_compliance >= 0.9999;
  const service = Math.round(600 * Math.max(0, Math.min(1, (s.on_time_rate - 0.90) / (TARGET - 0.90))));
  const money = cost <= budget ? 250 : Math.round(250 * Math.max(0, 1 - (cost - budget) / budget * 5));
  const safety = safe ? 150 : 0;
  const stars = { service: s.on_time_rate >= TARGET, budget: cost <= budget, safety: safe };
  return { points: service + money + safety, service, money, safety, stars, nStars: (stars.service ? 1 : 0) + (stars.budget ? 1 : 0) + (stars.safety ? 1 : 0), cost, legal };
}

/* ---- coach: what happened, in plain words, and what to try next (rules on the simulated KPIs) */
const pctS = (v, d = 1) => (v * 100).toFixed(d) + "%";
const WD = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
function diagnose(K, plan, level, budget, cost, startIso) {
  const s = K.summary, U = K.utilisation, out = [], tips = [];
  const util = ROLES.map(r => [r, U[r] ? U[r].utilization : 0]).sort((a, b) => b[1] - a[1]), [bn, bu] = util[0];
  const waves = (K.waves || []).slice().sort((a, b) => a.on_time_rate - b.on_time_rate), worstW = waves[0];
  const days = (K.daily || []).slice().sort((a, b) => a.on_time_rate - b.on_time_rate), worstD = days[0];
  out.push(s.on_time_rate >= TARGET ? `✔ ${pctS(s.on_time_rate, 2)} of orders made their truck — target met.` : `✖ Only ${pctS(s.on_time_rate, 2)} of orders made their truck (${Math.round(s.late_orders).toLocaleString("en-US")} late). Target: 98%.`);
  out.push(`Busiest team: <b>${ROLE_NAME[bn].toLowerCase()}</b>, working ${pctS(bu, 0)} of the time they were on the floor${bu > 0.92 ? " — that is the bottleneck: the queue in front of them grows faster than they can clear it" : ""}.`);
  if (worstW && worstW.on_time_rate < TARGET) { const h = Math.round(worstW.wave), hh = String(Math.floor(h / 60)).padStart(2, "0") + ":" + String(h % 60).padStart(2, "0");
    out.push(`Worst truck: the <b>${hh}</b> carrier (${pctS(worstW.on_time_rate)} on time). ${h <= 840 ? "Its orders are worked by the morning shift A (06:00-14:00)." : "Its orders are worked by the afternoon shift B (14:00-22:00)."}`); }
  if (worstD && worstD.on_time_rate < TARGET) { const nm = startIso ? WD[new Date(Date.parse(startIso + "T00:00:00Z") + worstD.day * 864e5).getUTCDay()] : `day ${worstD.day}`;
    out.push(`Worst day: ${nm} (${pctS(worstD.on_time_rate)} of that day's orders on time).`); }
  if (K.safety) out.push(`People: ${K.safety.absent_shifts} shifts were no-shows (${pctS(K.safety.absence_rate)})${K.safety.new_hire_shifts ? `, ${K.safety.new_hire_shifts} shifts were worked by new hires` : ""}.`);
  if (K.equipment && K.equipment.jams) out.push(`Sorter: ${K.equipment.jams} jams, ${K.equipment.downtime_hours.toFixed(1)} hours stopped (${pctS(K.equipment.availability)} available).`);
  const b = BREAKS[plan.breaks] || BREAKS.waves;
  out.push(b.legal ? `Safety: everyone had 1 hour of breaks; longest stretch without a break ${K.safety ? K.safety.longest_stretch_h.toFixed(1) : "?"} h (limit 5 h).` : `✖ Safety: no breaks — this plan breaks the law, so it cannot win the safety star.`);
  // tips: the most useful next move
  const late = s.on_time_rate < TARGET, over = cost > budget;
  if (!b.legal) tips.push("Bring the breaks back (two waves or after the trucks). Breaks are not optional.");
  if (late) {
    if (plan.breaks === "once") tips.push("Try breaks in two waves so the station never empties.");
    if (bn === "sort" && K.equipment && K.equipment.jams > 14 && !plan.maintenance) tips.push("The sorter keeps stopping: switch on preventive maintenance (fewer jams for AED 150 a day).");
    if (level.change && level.change.new_hire_share && !plan.training) tips.push("Many new hires: buddy training makes them faster sooner (AED 600 a week).");
    const sh = worstW && Math.round(worstW.wave) > 840 ? "B" : "A", one = { pick: "picker", pack: "packer", sort: "sorter", stage: "stager" };
    if (bu > 0.85) tips.push(`Add one ${one[bn]} on shift ${sh} — ${ROLE_NAME[bn].toLowerCase()} are the busiest team and the worst truck is worked by shift ${sh}.`);
    if (plan.rule === "fifo") tips.push("Switch the work order rule back to 'earliest truck first' — oldest-first makes urgent orders wait.");
    if (!tips.length) tips.push(`Add a picker on shift ${sh} (the shift of the worst truck), then run again.`);
  } else if (over) {
    const low = util.filter(([r]) => plan[r + "A"] + plan[r + "B"] > 2).slice(-1)[0];
    tips.push(`On time, but over budget by AED ${Math.round(cost - budget).toLocaleString("en-US")}. Remove someone from the least busy team (${low ? ROLE_NAME[low[0]].toLowerCase() + ", " + pctS(low[1], 0) + " busy" : "check each team"}) and run again.`);
    if (plan.training && !(level.change && level.change.new_hire_share)) tips.push("Buddy training only helps when you have many new hires.");
    if (plan.maintenance && !(level.change && level.change.sorter_mtbf_h)) tips.push("Preventive maintenance may not pay off when the sorter rarely jams.");
  } else tips.push("All three stars are within reach — can you do it for less than the coach?");
  return { lines: out, tips: tips.slice(0, 3) };
}

/* ---- describe a plan in one line, and the difference between two plans */
function describe(plan) {
  return `Pick ${plan.pickA}/${plan.pickB}${plan.early ? ` +${plan.early} early` : ""}${plan.night ? ` +${plan.night} night` : ""} · Pack ${plan.packA}/${plan.packB} · Sort ${plan.sortA}/${plan.sortB} · Stage ${plan.stageA}/${plan.stageB}`
    + ` · ${BREAKS[plan.breaks].name.toLowerCase()}${plan.training ? " · training" : ""}${plan.maintenance ? " · maintenance" : ""}${plan.rule === "fifo" ? " · oldest first" : ""}`;
}
function changes(a, b) {
  const out = [], n = { pickA: "pickers A", pickB: "pickers B", packA: "packers A", packB: "packers B", sortA: "sorters A", sortB: "sorters B", stageA: "stagers A", stageB: "stagers B", early: "early pickers", night: "night pickers" };
  for (const k in n) if (a[k] !== b[k]) out.push(`${b[k] > a[k] ? "+" : ""}${b[k] - a[k]} ${n[k]}`);
  if (a.breaks !== b.breaks) out.push(`breaks: ${BREAKS[b.breaks].name.toLowerCase()}`);
  if (a.training !== b.training) out.push(b.training ? "training on" : "training off");
  if (a.maintenance !== b.maintenance) out.push(b.maintenance ? "maintenance on" : "maintenance off");
  if (a.rule !== b.rule) out.push(b.rule === "fifo" ? "oldest first" : "earliest truck first");
  return out.length ? out.join(", ") : "no change";
}
/* moves the coach (tools/game_reference.js) tries: add one person / switch on a fix */
function moves(plan) {
  const m = [];
  for (const r of ROLES) for (const s of ["A", "B"]) if (plan[r + s] < LIMITS[r]) m.push({ k: r + s, d: +1 });
  if (plan.early < LIMITS.early) m.push({ k: "early", d: +1 });
  if (!plan.training) m.push({ k: "training", v: true }); if (!plan.maintenance) m.push({ k: "maintenance", v: true });
  if (plan.breaks !== "truck") m.push({ k: "breaks", v: "truck" }); if (plan.breaks !== "waves") m.push({ k: "breaks", v: "waves" });
  return m;
}
function apply(plan, mv) { const p = Object.assign({}, plan); if (mv.d !== undefined) p[mv.k] += mv.d; else p[mv.k] = mv.v; return p; }

const api = { TARGET, RATE, SHIFT_COST, TRAINING_AED_WEEK, MAINT_AED_DAY, LIMITS, ROLES, ROLE_NAME, BREAKS, LEVELS,
  todayPlan, config, estimateCost, estimateLoad, score, diagnose, describe, changes, moves, apply };
if (typeof module !== "undefined" && module.exports) module.exports = api; else root.FCGameCore = api;
})(typeof self !== "undefined" ? self : globalThis);
