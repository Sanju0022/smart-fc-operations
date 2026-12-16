/* Smart FC — browser simulation engine (JavaScript port of fc_sim/model.py) + KPI rules (port of sql/*.sql).
   Runs in a Web Worker, on the main thread, or in Node (for tests). Same process logic as the Python model;
   random numbers come from a different generator, so results match the Python model statistically, not draw-for-draw. */
(function (root) {
"use strict";

/* ------------------------------------------------------------------ random numbers (sfc32 + helpers) */
function RNG(seed) {
  let a = 0x9e3779b9 ^ seed, b = 0x243f6a88 + seed * 7, c = 0xb7e15162 ^ (seed * 13), d = 1 ^ seed;
  const next = () => { a >>>= 0; b >>>= 0; c >>>= 0; d >>>= 0; let t = (a + b) | 0; a = b ^ (b >>> 9); b = (c + (c << 3)) | 0; c = (c << 21) | (c >>> 11); d = (d + 1) | 0; t = (t + d) | 0; c = (c + t) | 0; return (t >>> 0) / 4294967296; };
  for (let i = 0; i < 20; i++) next();
  let spare = null;
  const r = {
    random: next,
    uniform: (lo, hi) => lo + (hi - lo) * next(),
    normal: (mu = 0, sd = 1) => { if (spare !== null) { const v = spare; spare = null; return mu + sd * v; }
      let u, v, s; do { u = 2 * next() - 1; v = 2 * next() - 1; s = u * u + v * v; } while (s >= 1 || s === 0);
      const m = Math.sqrt(-2 * Math.log(s) / s); spare = v * m; return mu + sd * u * m; },
    lognormal: (mean, cv) => { const sg = Math.sqrt(Math.log(1 + cv * cv)), mu = Math.log(mean) - 0.5 * sg * sg; return Math.exp(mu + sg * r.normal()); },
    poisson: lam => { if (lam < 30) { const L = Math.exp(-lam); let k = 0, p = 1; do { k++; p *= next(); } while (p > L); return k - 1; }
      // normal approximation with continuity correction is too crude; use the PTRS transformed-rejection method (Hörmann 1993)
      const slam = Math.sqrt(lam), loglam = Math.log(lam), b = 0.931 + 2.53 * slam, a = -0.059 + 0.02483 * b, invalpha = 1.1239 + 1.1328 / (b - 3.4), vr = 0.9277 - 3.6224 / (b - 2);
      for (;;) { const U = next() - 0.5, V = next(), us = 0.5 - Math.abs(U), k = Math.floor((2 * a / us + b) * U + lam + 0.43);
        if (us >= 0.07 && V <= vr) return k; if (k < 0 || (us < 0.013 && V > us)) continue;
        if (Math.log(V) + Math.log(invalpha) - Math.log(a / (us * us) + b) <= -lam + k * loglam - lgamma(k + 1)) return k; } },
    geometric: p => Math.max(1, Math.ceil(Math.log(1 - next()) / Math.log(1 - p))),
    integers: (lo, hiIncl) => lo + Math.floor(next() * (hiIncl - lo + 1)),
  };
  return r;
}
function lgamma(x) { const c = [76.18009172947146, -86.50532032941677, 24.01409824083091, -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
  let y = x, tmp = x + 5.5; tmp -= (x + 0.5) * Math.log(tmp); let ser = 1.000000000190015; for (const cc of c) ser += cc / ++y; return -tmp + Math.log(2.5066282746310005 * ser / x); }

/* ------------------------------------------------------------------ binary heap */
class Heap {
  constructor(less) { this.a = []; this.less = less; }
  get size() { return this.a.length; }
  push(x) { const a = this.a; a.push(x); let i = a.length - 1; while (i > 0) { const p = (i - 1) >> 1; if (this.less(a[i], a[p])) { [a[i], a[p]] = [a[p], a[i]]; i = p; } else break; } }
  pop() { const a = this.a, top = a[0], last = a.pop(); if (a.length) { a[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i;
    if (l < a.length && this.less(a[l], a[m])) m = l; if (r < a.length && this.less(a[r], a[m])) m = r; if (m === i) break; [a[i], a[m]] = [a[m], a[i]]; i = m; } } return top; }
  peek() { return this.a[0]; }
}

/* ------------------------------------------------------------------ default configuration (mirrors fc_sim/config.py) */
const DEFAULT = {
  seed: 42, start_weekday: 6, warmup_days: 1, measure_days: 21, drain_days: 2,
  base_orders_per_day: 3050, hourly_weights: [0.5595, 0.2723, 0.1191, 0.065, 0.0488, 0.0443, 0.1213, 0.2965, 0.7187, 1.1586, 1.4917, 1.5949, 1.4509, 1.5767, 1.5939, 1.5615, 1.619, 1.4902, 1.398, 1.4509, 1.4969, 1.5012, 1.3936, 0.9765],   // Olist shape (data/reference/olist_demand_profile.json)
  weekday_multiplier: { 0: 1.1464, 1: 1.1446, 2: 1.1161, 3: 1.0504, 4: 0.9396, 5: 0.7623, 6: 0.8406 }, units_geometric_p: 0.55, max_units_per_order: 10,
  cutoffs_min: [600, 840, 1080, 1290], min_lead_time_min: 150, task_priority: "cutoff",
  express_share: 0.15, express_lead_time_min: 90, release_interval_min: 15,
  n_skus: 5000, sku_popularity_s: 0.8, lines_extra_p: 0.4, n_aisles: 8, n_bays: 12, n_levels: 4,
  shifts: [{ name: "A", start: 360, end: 840 }, { name: "B", start: 840, end: 1320 }],
  headcount: { pick: { A: 12, B: 11 }, pack: { A: 6, B: 6 }, sort: { A: 2, B: 2 }, stage: { A: 2, B: 2 }, receive: { A: 3, B: 3 }, stow: { A: 4, B: 4 } },
  headcount_by_day: null, day_multiplier: null, hourly_rate_aed: 30, night_premium: { N: 0.25 },
  pick_base_min: 2.0, pick_per_unit_min: 0.4, pick_cv: 0.35, pack_base_min: 1.0, pack_per_unit_min: 0.15, pack_cv: 0.30, sort_mean_min: 0.30, sort_cv: 0.25, stage_mean_min: 0.35, stage_cv: 0.30,
  pick_error_rate: 0.010, pick_error_check_min: 0.5, pack_defect_rate: 0.005,
  break_plan: [[150, 30], [300, 30]], break_waves: 2, break_wave_offset_min: 30, max_continuous_work_min: 300,
  absence_rate: 0.034, new_hire_share: 0.10, new_hire_start_hours_max: 70, new_hire_cycle_h: 70, new_hire_start_mult: 1.5, new_hire_error_mult: 2.0, learning_tau_h: 30,
  sorter_hours: [360, 1320], sorter_mtbf_h: 8, sorter_mttr_min: 12, sorter_mttr_cv: 0.6, extra_cost_aed_per_day: 0,
  inbound_trucks_per_day: 7, inbound_window_min: [360, 1080], truck_lateness_sd_min: 30, cartons_per_truck: [120, 200], dock_doors: 3,
  unload_min_per_carton: 0.25, unload_cv: 0.20, receive_mean_min: 1.5, receive_cv: 0.30, damage_rate: 0.02, stow_mean_min: 2.5, stow_cv: 0.35,
};
const ROLES = ["pick", "pack", "sort", "stage", "receive", "stow"];
const STAGE = { pick: 0, pack: 1, sort: 2, receive: 3, stow: 4, stage: 5 };   // codes 0-4 unchanged; staging added as 5
const OUT = { ok: 0, reject_pick_error: 1, repack: 2, damaged: 3 };

/* ------------------------------------------------------------------ SKU master + ABC slotting (same rules as fc_sim/model.py) */
// bin code = (aisle-1)*96 + (side R?48:0) + (bay-1)*4 + (level-1)
function skuMaster(c) {
  const n = c.n_skus, p = new Float64Array(n); let tot = 0; for (let i = 0; i < n; i++) { p[i] = Math.pow(i + 1, -c.sku_popularity_s); tot += p[i]; }
  const cum = new Float64Array(n); let acc = 0; for (let i = 0; i < n; i++) { acc += p[i] / tot; cum[i] = acc; }
  const faces = []; for (let a = 1; a <= c.n_aisles; a++) for (const sd of ["L", "R"]) if (!(a === 1 && sd === "L") && !(a === c.n_aisles && sd === "R")) faces.push([a, sd]);
  const lc = { 1: 1.0, 2: 0.0, 3: 0.3, 4: 1.5 }, bins = [];
  for (const [a, sd] of faces) for (let b = 1; b <= c.n_bays; b++) for (let lv = 1; lv <= c.n_levels; lv++) bins.push([a, sd, b, lv]);
  const key = x => (c.n_bays - x[2]) * 3.0 + Math.abs(x[0] - (c.n_aisles + 1) / 2) * 1.5 + (lc[x[3]] ?? 1.0) * 2.0 + 1e-3 * (x[0] * 100 + (x[1] === "R" ? 10 : 0) + x[3]);
  bins.sort((u, v) => key(u) - key(v));
  const bin = new Uint16Array(n);
  for (let i = 0; i < n; i++) { const [a, sd, b, lv] = bins[i % bins.length]; bin[i] = (a - 1) * 96 + (sd === "R" ? 48 : 0) + (b - 1) * 4 + (lv - 1); }
  const draw = u => { let lo = 0, hi = n - 1; while (lo < hi) { const m = (lo + hi) >> 1; if (cum[m] < u) lo = m + 1; else hi = m; } return lo; };
  return { bin, cum, draw };
}

/* small integer hash -> seed for per-position random streams (stable when other positions are added) */
function hseed(...xs) { let h = 0x811c9dc5; for (const x of xs) { h ^= x & 0xffff; h = Math.imul(h, 0x01000193); h ^= x >>> 16; h = Math.imul(h, 0x01000193); } return (h >>> 0) % 2147483647; }

/* ------------------------------------------------------------------ the simulation */
function simulate(cfgIn, onProgress) {
  const c = Object.assign({}, DEFAULT, cfgIn || {});
  // independent streams like the Python model (demand, process times, quality, inbound)
  const rD = RNG(c.seed * 4 + 1), rP = RNG(c.seed * 4 + 2), rQ = RNG(c.seed * 4 + 3), rI = RNG(c.seed * 4 + 4);
  const totalDays = c.warmup_days + c.measure_days + c.drain_days, arrivalDays = c.warmup_days + c.measure_days;
  const cutoffs = []; for (let d = 0; d <= totalDays; d++) for (const m of c.cutoffs_min) cutoffs.push(d * 1440 + m);
  const promised = (t, lead) => { const target = t + lead; for (const ct of cutoffs) if (ct >= target) return ct; return cutoffs[cutoffs.length - 1]; };
  const rA = RNG((c.seed * 4 + 5) ^ 0x5bd1e995);   // order attributes (express, lines, SKUs): own stream
  const rS = RNG((c.seed * 4 + 6) ^ 0x27d4eb2f);   // staging times: own stream (added with the staging station)
  const rE = RNG((c.seed * 4 + 7) ^ 0x165667b1);   // sorter jams: own stream
  const ROLE_IX = { pick: 0, pack: 1, sort: 2, stage: 3, receive: 4, stow: 5 };   // role code for the per-position seed

  /* sorter jams (exponential running time between jams, lognormal time to clear) */
  const jS = [], jE = [];
  if (c.sorter_mtbf_h > 0) for (let d = 0; d < totalDays; d++) { let t = d * 1440 + c.sorter_hours[0]; const end = d * 1440 + c.sorter_hours[1];
    for (;;) { t += -Math.log(1 - rE.random()) * c.sorter_mtbf_h * 60; if (t >= end) break; const du = rE.lognormal(c.sorter_mttr_min, c.sorter_mttr_cv); jS.push(t); jE.push(t + du); t += du; } }
  const sorterFreeAt = t => { let lo = 0, hi = jS.length; while (lo < hi) { const m = (lo + hi) >> 1; if (jS[m] <= t) lo = m + 1; else hi = m; } return lo > 0 && jE[lo - 1] > t ? jE[lo - 1] : t; };

  /* orders */
  const wsum = c.hourly_weights.reduce((a, b) => a + b, 0);
  let times = [];
  for (let d = 0; d < arrivalDays; d++) {
    let mult = c.weekday_multiplier[(c.start_weekday + d) % 7]; if (c.day_multiplier) mult *= c.day_multiplier[Math.min(d, c.day_multiplier.length - 1)];
    for (let h = 0; h < 24; h++) { const n = rD.poisson(c.base_orders_per_day * mult * c.hourly_weights[h] / wsum); for (let i = 0; i < n; i++) times.push(d * 1440 + h * 60 + rD.uniform(0, 60)); }
  }
  times.sort((a, b) => a - b);
  const N = times.length;
  const O = { created: new Float64Array(times), units: new Uint8Array(N), promised: new Float64Array(N), ready: new Float64Array(N).fill(NaN), ship: new Float64Array(N).fill(NaN),
    pickErr: new Uint8Array(N), pickErrU: new Float64Array(N), packDef: new Uint8Array(N), pickT: new Float64Array(2 * N), packT: new Float64Array(2 * N), sortT: new Float64Array(N), stageT: new Float64Array(N),
    pickAttempts: new Uint8Array(N), packAttempts: new Uint8Array(N), express: new Uint8Array(N), released: new Float64Array(N) };
  for (let i = 0; i < N; i++) { const u = Math.min(rD.geometric(c.units_geometric_p), c.max_units_per_order); O.units[i] = u; }
  const sk = skuMaster(c), lineStart = new Uint32Array(N + 1), lineBin = [];
  for (let i = 0; i < N; i++) {
    const ex = rA.random() < c.express_share ? 1 : 0; O.express[i] = ex;
    O.promised[i] = promised(O.created[i], ex ? c.express_lead_time_min : c.min_lead_time_min);
    O.released[i] = c.release_interval_min > 0 ? Math.ceil(O.created[i] / c.release_interval_min - 1e-9) * c.release_interval_min : O.created[i];
    let nl = 1; for (let u = 1; u < O.units[i]; u++) if (rA.random() < c.lines_extra_p) nl++;
    const seen = new Set(); lineStart[i] = lineBin.length;
    for (let j = 0; j < nl; j++) { const s = sk.draw(rA.random()); if (!seen.has(s)) { seen.add(s); lineBin.push(sk.bin[s]); } }
  }
  lineStart[N] = lineBin.length; O.lineStart = lineStart; O.lineBin = Uint16Array.from(lineBin);
  for (let i = 0; i < N; i++) { const pm = c.pick_base_min + c.pick_per_unit_min * O.units[i], km = c.pack_base_min + c.pack_per_unit_min * O.units[i];
    O.pickT[2 * i] = rP.lognormal(pm, c.pick_cv); O.pickT[2 * i + 1] = rP.lognormal(pm, c.pick_cv); O.packT[2 * i] = rP.lognormal(km, c.pack_cv); O.packT[2 * i + 1] = rP.lognormal(km, c.pack_cv);
    O.sortT[i] = rP.lognormal(c.sort_mean_min, c.sort_cv); }
  for (let i = 0; i < N; i++) O.stageT[i] = rS.lognormal(c.stage_mean_min, c.stage_cv);
  for (let i = 0; i < N; i++) O.pickErrU[i] = rQ.random();   // wrong pick if u < error rate of the picker (decided at pick time)
  for (let i = 0; i < N; i++) O.packDef[i] = rQ.random() < c.pack_defect_rate ? 1 : 0;

  /* inbound trucks + cartons */
  const IT = [], C = { truck: [], damaged: [], recT: [], stowT: [], avail: [], received: [], stowed: [] };
  for (let d = 0; d < arrivalDays; d++) for (let s = 0; s < c.inbound_trucks_per_day; s++) {
    const slot = c.inbound_window_min[0] + (c.inbound_window_min[1] - c.inbound_window_min[0]) * (c.inbound_trucks_per_day === 1 ? 0 : s / (c.inbound_trucks_per_day - 1));
    const sched = d * 1440 + slot, arr = Math.max(d * 1440, sched + rI.normal(0, c.truck_lateness_sd_min)), k = rI.integers(c.cartons_per_truck[0], c.cartons_per_truck[1]);
    const tr = { id: IT.length + 1, sched, arr, day: d, cartons: k, unload: rI.lognormal(c.unload_min_per_carton * k, c.unload_cv), ds: NaN, de: NaN, first: C.truck.length, door: -1 };
    for (let j = 0; j < k; j++) { C.truck.push(IT.length); C.recT.push(rI.lognormal(c.receive_mean_min, c.receive_cv)); C.stowT.push(rI.lognormal(c.stow_mean_min, c.stow_cv)); }
    for (let j = 0; j < k; j++) C.damaged.push(rI.random() < c.damage_rate ? 1 : 0);
    for (let j = 0; j < k; j++) { C.avail.push(NaN); C.received.push(NaN); C.stowed.push(NaN); }
    IT.push(tr);
  }
  IT.sort((a, b) => a.arr - b.arr);

  /* event engine */
  let now = 0, seq = 0;
  const ev = new Heap((a, b) => a.t < b.t || (a.t === b.t && a.s < b.s));
  const at = (t, fn) => ev.push({ t, s: seq++, fn });
  const prio = c.task_priority === "cutoff";
  const queues = {}; for (const r of ROLES) queues[r] = new Heap((a, b) => a.k1 < b.k1 || (a.k1 === b.k1 && (a.k2 < b.k2 || (a.k2 === b.k2 && (a.k3 < b.k3 || (a.k3 === b.k3 && a.k4 < b.k4))))));
  const idle = {}; for (const r of ROLES) idle[r] = [];          // workers waiting for work (FIFO, like SimPy getters)
  const T = { stage: [], kind: [], entity: [], attempt: [], outcome: [], worker: [], queued: [], start: [], end: [], shiftEnd: [], shiftDay: [] };
  const workers = [], shiftLog = [];

  function enqueue(stage, kind, id, attempt, dur, outcome) {
    const item = { stage, kind, id, attempt, dur, outcome, queued: now, k1: 0, k2: 0, k3: 0, k4: seq++ };
    // earliest promised truck first; on the same truck express first, then the oldest order (as in the Python model)
    if (kind === 0 && prio) { item.k1 = O.promised[id]; item.k2 = O.express[id] ? 0 : 1; item.k3 = O.created[id]; } else { item.k1 = now; }
    const w = idle[stage]; while (w.length && !w[0].onShift) w.shift();
    if (w.length) { const wk = w.shift(); startTask(wk, item); } else queues[stage].push(item);
  }
  const breakLog = [];
  function startTask(wk, item) {
    if (wk.role === "sort") { const free = sorterFreeAt(now);          // sorter jammed: package back in the queue, wait for the restart
      if (free > now) { queues.sort.push(item); wk.busy = true; const until = Math.min(free, wk.shiftEnd), w0 = now;
        at(until, () => { wk.busy = false; wk.blocked += now - w0; if (now < wk.shiftEnd - 1e-9) nextTask(wk); else endShift(wk); }); return; } }
    if (item.stage === "pick" && item.kind === 0 && item.attempt === 1) O.pickErr[item.id] = O.pickErrU[item.id] < c.pick_error_rate * wk.errMult ? 1 : 0;
    wk.busy = true; wk.cur = item; item.start = now; at(now + item.dur * wk.speed, () => finishTask(wk, item)); }
  function finishTask(wk, item) {
    wk.busy = false; wk.cur = null; wk.busyFull += now - item.start; wk.tasks++; wk.lastEnd = now;
    T.stage.push(STAGE[item.stage]); T.kind.push(item.kind); T.entity.push(item.id); T.attempt.push(item.attempt); T.outcome.push(OUT[item.outcome]);
    T.worker.push(wk.idx); T.queued.push(item.queued); T.start.push(item.start); T.end.push(now); T.shiftEnd.push(wk.shiftEnd); T.shiftDay.push(wk.day);
    route(item);
    if (now < wk.shiftEnd) nextTask(wk); else endShift(wk);
  }
  function takeBreak(wk) {
    const [planned, ln] = wk.pend.shift(); wk.maxStretch = Math.max(wk.maxStretch, now - wk.stretchStart); wk.onBreak = true; const b0 = now;
    at(now + ln, () => { wk.onBreak = false; wk.brk += ln; wk.stretchStart = now;
      breakLog.push({ worker: wk.idx, role: wk.role, shift: wk.shift, day: wk.day, planned, s: b0, e: now });
      if (now < wk.shiftEnd - 1e-9) nextTask(wk); else endShift(wk); });
  }
  function nextTask(wk) {
    if (wk.pend.length && now >= wk.pend[0][0] - 1e-9) { takeBreak(wk); return; }
    const q = queues[wk.role]; if (q.size) startTask(wk, q.pop()); else idle[wk.role].push(wk); }
  function endShift(wk) {
    wk.onShift = false; wk.maxStretch = Math.max(wk.maxStretch, Math.max(wk.lastEnd, wk.shiftEnd) - wk.stretchStart);
    wk.hours += (wk.shiftEnd - wk.shiftStart - wk.brk) / 60;
    shiftLog.push({ worker: wk.idx, role: wk.role, shift: wk.shift, day: wk.day, s: wk.shiftStart, e: wk.shiftEnd, busy: wk.busyFull, tasks: wk.tasks,
      overtime: Math.max(0, wk.lastEnd - wk.shiftEnd), present: 1, nh: wk.newHire ? 1 : 0, speed: wk.speed, brk: wk.brk, blocked: wk.blocked, maxStretch: wk.maxStretch });
  }
  function sendToPick(i, attempt) { O.pickAttempts[i] = attempt; enqueue("pick", 0, i, attempt, O.pickT[2 * i + attempt - 1], "ok"); }
  function sendToPack(i, forceOk) {
    O.packAttempts[i]++; const good = O.packAttempts[i] - (O.pickErr[i] ? 1 : 0);
    const repack = O.packDef[i] && good === 1 && !forceOk; enqueue("pack", 0, i, O.packAttempts[i], O.packT[2 * i + (good === 1 ? 0 : 1)], repack ? "repack" : "ok");
  }
  const staged = [];
  function route(it) {
    if (it.kind === 1) { const j = it.id; if (it.stage === "receive") { C.received[j] = now; if (!C.damaged[j]) enqueue("stow", 1, j, 1, C.stowT[j], "ok"); } else C.stowed[j] = now; return; }
    const i = it.id;
    if (it.stage === "pick") { if (O.pickErr[i] && it.attempt === 1) { O.packAttempts[i] = 1; enqueue("pack", 0, i, 1, c.pick_error_check_min, "reject_pick_error"); } else sendToPack(i, false); }
    else if (it.stage === "pack") { if (it.outcome === "reject_pick_error") sendToPick(i, 2); else if (it.outcome === "repack") sendToPack(i, true); else enqueue("sort", 0, i, 1, O.sortT[i], "ok"); }
    else if (it.stage === "sort") enqueue("stage", 0, i, 1, O.stageT[i], "ok");
    else if (it.stage === "stage") { O.ready[i] = now; staged.push(i); }   // in its truck lane
  }
  // order arrivals
  for (let i = 0; i < N; i++) at(O.released[i], () => sendToPick(i, 1));     // released to the floor in waves
  // inbound trucks and the dock doors (first come, first served)
  const doorFree = new Array(c.dock_doors).fill(0), dockWait = [];
  function dock(tr) { const d = doorFree.findIndex(f => f <= now + 1e-9); if (d < 0) { dockWait.push(tr); return; }
    tr.ds = now; tr.door = d; doorFree[d] = Infinity;
    at(now + tr.unload, () => { tr.de = now; doorFree[d] = now; for (let j = tr.first; j < tr.first + tr.cartons; j++) { C.avail[j] = now; enqueue("receive", 1, j, 1, C.recT[j], C.damaged[j] ? "damaged" : "ok"); }
      if (dockWait.length) dock(dockWait.shift()); }); }
  for (const tr of IT) at(tr.arr, () => dock(tr));
  // carrier trucks
  const OT = [];
  for (const ct of cutoffs) if (ct <= totalDays * 1440) at(ct, () => { let ex = 0, late = 0; for (const i of staged) { O.ship[i] = now; ex += O.express[i]; late += O.promised[i] < now ? 1 : 0; }
    OT.push({ t: now, pkgs: staged.length, express: ex, late }); staged.length = 0; });
  // workers and shifts (per-position stream: new hire? hours already on the floor, daily attendance)
  const hbd = c.headcount_by_day, nWaves = Math.max(1, c.break_waves);
  for (const role of ROLES) for (const sh of c.shifts) {
    const counts = hbd && hbd[role] ? (hbd[role][sh.name] || [0]) : null; const n = counts ? Math.max(0, ...counts) : (((c.headcount[role] || DEFAULT.headcount[role] || {})[sh.name]) || 0);
    for (let k = 0; k < n; k++) {
      const rW = RNG(hseed(c.seed, 7919, ROLE_IX[role], sh.name.charCodeAt(0), k)), newHire = rW.random() < c.new_hire_share, startH = rW.random() * c.new_hire_start_hours_max;
      const absent = []; for (let d = 0; d < totalDays; d++) absent.push(rW.random() < c.absence_rate);
      const wk = { idx: workers.length, id: `${role === "stage" ? "SG" : role.slice(0, 2).toUpperCase()}-${sh.name}-${String(k + 1).padStart(2, "0")}`, role, shift: sh.name, k, busy: false, onShift: false,
        newHire, hours: newHire ? startH : 0, speed: 1, errMult: 1, pend: [], onBreak: false };
      const offs = (c.break_plan || []).map(([o, l]) => [o + (k % nWaves) * c.break_wave_offset_min, l]).filter(([o]) => o < sh.end - sh.start);
      workers.push(wk);
      for (let d = 0; d < totalDays; d++) {
        if (counts && k >= counts[Math.min(d, counts.length - 1)]) continue;
        const s = d * 1440 + sh.start, e = d * 1440 + sh.end;
        at(s, () => {
          const hh = c.new_hire_cycle_h > 0 ? wk.hours % c.new_hire_cycle_h : wk.hours, f = wk.newHire ? Math.exp(-hh / c.learning_tau_h) : 0; wk.speed = 1 + (c.new_hire_start_mult - 1) * f; wk.errMult = 1 + (c.new_hire_error_mult - 1) * f;
          if (absent[d]) { shiftLog.push({ worker: wk.idx, role, shift: sh.name, day: d, s, e, busy: 0, tasks: 0, overtime: 0, present: 0, nh: wk.newHire ? 1 : 0, speed: wk.speed, brk: 0, blocked: 0, maxStretch: 0 }); return; }
          wk.onShift = true; wk.day = d; wk.shiftStart = s; wk.shiftEnd = e; wk.busyFull = 0; wk.tasks = 0; wk.lastEnd = s;
          wk.pend = offs.map(([o, l]) => [s + o, l]); wk.brk = 0; wk.blocked = 0; wk.stretchStart = s; wk.maxStretch = 0;
          if (!wk.busy) nextTask(wk); });
        for (const [o] of offs) at(s + o, () => {   // break time: an idle worker leaves now, a busy one after the task in hand
          if (!wk.onShift || wk.busy || wk.onBreak || !wk.pend.length || now < wk.pend[0][0] - 1e-9) return;
          const q = idle[role], ix = q.indexOf(wk); if (ix >= 0) { q.splice(ix, 1); takeBreak(wk); } });
        at(e, () => { if (!wk.busy && wk.onShift && !wk.onBreak) { const q = idle[role], ix = q.indexOf(wk); if (ix >= 0) q.splice(ix, 1); endShift(wk); } });   // busy workers finish their task first
      }
    }
  }
  const end = totalDays * 1440 + 1; let steps = 0;
  while (ev.size && ev.peek().t <= end) { const e = ev.pop(); now = e.t; e.fn(); if (onProgress && (++steps % 50000 === 0)) onProgress(now / end); }

  return { cfg: c, orders: O, nOrders: N, cartons: C, inbound: IT, outbound: OT, tasks: T, workers, shifts: shiftLog, breaks: breakLog, jams: { s: jS, e: jE },
    window: { t0: c.warmup_days * 1440, t1: (c.warmup_days + c.measure_days) * 1440 } };
}

/* ------------------------------------------------------------------ KPI rules (ports of sql/*.sql) */
function kpis(R) {
  const { t0, t1 } = R.window, O = R.orders, c = R.cfg, out = {};
  const meas = []; for (let i = 0; i < R.nOrders; i++) if (O.created[i] >= t0 && O.created[i] < t1) meas.push(i);
  const onTime = i => O.ship[i] <= O.promised[i] ? 1 : 0;
  // never-shipped orders count as late (onTime = 0); time averages use the orders that reached that step (like SQL AVG)
  let ot = 0, units = 0, cts = [], ctr = 0, nr = 0; for (const i of meas) { ot += onTime(i); units += O.units[i];
    if (O.ship[i] === O.ship[i]) cts.push((O.ship[i] - O.created[i]) / 60); if (O.ready[i] === O.ready[i]) { ctr += (O.ready[i] - O.created[i]) / 60; nr++; } }
  cts.sort((a, b) => a - b);
  const p90 = a => a.length ? a[Math.ceil(0.9 * a.length) - 1] : NaN;
  const shiftsM = R.shifts.filter(s => Math.floor(s.s / 1440) >= c.warmup_days && Math.floor(s.s / 1440) < c.warmup_days + c.measure_days);
  // paid hours: every rostered shift (no-shows are paid sick leave) + overtime; available = on the floor and not on a break
  const avail = s => (s.present === 0 ? 0 : s.e - s.s - (s.brk || 0));
  const paidH = shiftsM.reduce((a, s) => a + (s.e - s.s + s.overtime) / 60, 0);
  const premCost = shiftsM.reduce((a, s) => a + (s.e - s.s + s.overtime) / 60 * c.hourly_rate_aed * (1 + ((c.night_premium || {})[s.shift] || 0)), 0);
  out.summary = { orders: meas.length, units, on_time_rate: ot / meas.length, late_orders: meas.length - ot, avg_click_to_ship_h: cts.reduce((a, b) => a + b, 0) / cts.length,
    p90_click_to_ship_h: p90(cts), avg_click_to_ready_h: nr ? ctr / nr : NaN, paid_labor_hours: paidH, labor_cost_aed: paidH * c.hourly_rate_aed,
    labor_cost_with_premium_aed: premCost, labor_cost_per_order_aed: paidH * c.hourly_rate_aed / meas.length,
    other_cost_aed: (c.extra_cost_aed_per_day || 0) * c.measure_days };
  out.summary.total_cost_aed = premCost + out.summary.other_cost_aed;
  // safety and people (port of sql/13_safety_people.sql, headline numbers) and equipment (sql/14_equipment.sql)
  const pres = shiftsM.filter(s => s.present !== 0), lim = c.max_continuous_work_min;
  out.safety = { rostered_shifts: shiftsM.length, absent_shifts: shiftsM.length - pres.length, absence_rate: shiftsM.length ? 1 - pres.length / shiftsM.length : 0,
    break_compliance: pres.length ? pres.filter(s => (s.maxStretch || 0) <= lim + 1e-9 && (s.brk || 0) >= 60).length / pres.length : 1,
    longest_stretch_h: pres.reduce((a, s) => Math.max(a, s.maxStretch || 0), 0) / 60, avg_break_min: pres.reduce((a, s) => a + (s.brk || 0), 0) / Math.max(1, pres.length),
    new_hire_shifts: pres.filter(s => s.nh).length };
  { const J = R.jams || { s: [], e: [] }; let n = 0, down = 0; for (let i = 0; i < J.s.length; i++) if (J.s[i] >= t0 && J.s[i] < t1) { n++; down += J.e[i] - J.s[i]; }
    const runH = (c.sorter_hours[1] - c.sorter_hours[0]) / 60 * c.measure_days;
    out.equipment = { jams: n, jams_per_day: n / c.measure_days, downtime_hours: down / 60, availability: 1 - down / 60 / runH,
      sort_hours_blocked: shiftsM.filter(s => s.role === "sort").reduce((a, s) => a + (s.blocked || 0), 0) / 60 }; }
  // by order priority (port of sql/12_priority_service.sql, on-time part)
  out.priority = {}; for (const k of ["express", "standard"]) out.priority[k] = { orders: 0, late_orders: 0 };
  for (const i of meas) { const g = out.priority[O.express && O.express[i] ? "express" : "standard"]; g.orders++; g.late_orders += 1 - onTime(i); }
  for (const k in out.priority) { const g = out.priority[k]; g.on_time_rate = g.orders ? 1 - g.late_orders / g.orders : NaN; }
  // daily on-time (by order day) and by promised wave
  const days = {}, waves = {};
  for (const i of meas) { const d = Math.floor(O.created[i] / 1440); (days[d] = days[d] || { orders: 0, late: 0 }).orders++; days[d].late += 1 - onTime(i);
    const w = ((O.promised[i] % 1440) + 1440) % 1440; (waves[w] = waves[w] || { orders: 0, late: 0 }).orders++; waves[w].late += 1 - onTime(i); }
  out.daily = Object.entries(days).map(([d, v]) => ({ day: +d, orders: v.orders, late_orders: v.late, on_time_rate: 1 - v.late / v.orders }));
  out.waves = Object.entries(waves).map(([w, v]) => ({ wave: +w, orders: v.orders, late_orders: v.late, on_time_rate: 1 - v.late / v.orders }));
  // utilisation by role (time on tasks inside the shift / scheduled time), measured shifts
  const T = R.tasks;
  const util = {}; for (const r of ROLES) util[r] = { sched: 0, busy: 0, headcount: new Set() };
  for (const s of shiftsM) { util[s.role].sched += avail(s); util[s.role].headcount.add(s.worker); }
  const dLo = c.warmup_days, dHi = c.warmup_days + c.measure_days;
  for (let k = 0; k < T.start.length; k++) { const d = T.shiftDay[k]; if (d < dLo || d >= dHi) continue;
    util[R.workers[T.worker[k]].role].busy += Math.min(T.end[k], T.shiftEnd[k]) - T.start[k]; }
  out.utilisation = {}; for (const r of ROLES) out.utilisation[r] = { utilization: util[r].sched ? util[r].busy / util[r].sched : 0, headcount: util[r].headcount.size, available_hours: util[r].sched / 60 };
  // hourly backlog snapshots
  const H = []; const hours = []; for (let t = t0; t < t1; t += 60) hours.push(t);
  const open = new Int32Array(hours.length), staged = new Int32Array(hours.length), pickQ = new Int32Array(hours.length);
  const addSpan = (arr, a, b) => { const i0 = Math.max(0, Math.ceil((a - t0) / 60 - 1e-12)), i1 = Math.min(hours.length - 1, Math.ceil((b - t0) / 60 - 1e-12) - 1); for (let i = i0; i <= i1; i++) arr[i]++; };
  const end = v => v === v ? v : Infinity;   // never reached by the end of the run = still in that state (like the SQL)
  for (let i = 0; i < R.nOrders; i++) { addSpan(open, O.created[i], end(O.ready[i])); if (O.ready[i] === O.ready[i]) addSpan(staged, O.ready[i], end(O.ship[i])); }
  for (let k = 0; k < T.start.length; k++) if (T.stage[k] === 0) addSpan(pickQ, T.queued[k], T.start[k]);
  for (let i = 0; i < hours.length; i++) H.push({ t: hours[i], open: open[i], pick: pickQ[i], staged: staged[i] });
  out.hourly = H;
  return out;
}

/* ------------------------------------------------------------------ compact replay format shared with the Python export */
function toReplay(R) {
  const T = R.tasks, n = T.start.length, order = Array.from({ length: n }, (_, i) => i).sort((a, b) => T.start[a] - T.start[b]);
  const pick = (arr, Ctor) => { const o = new Ctor(n); for (let k = 0; k < n; k++) o[k] = arr[order[k]]; return o; };
  return { workers: R.workers.map(w => ({ id: w.id, role: w.role, shift: w.shift })),
    tasks: { stage: pick(T.stage, Uint8Array), kind: pick(T.kind, Uint8Array), entity: pick(T.entity, Uint32Array), attempt: pick(T.attempt, Uint8Array),
      outcome: pick(T.outcome, Uint8Array), worker: pick(T.worker, Uint16Array), queued: pick(T.queued, Float64Array), start: pick(T.start, Float64Array), end: pick(T.end, Float64Array) },
    orders: { created: R.orders.created, promised: R.orders.promised, ready: R.orders.ready, ship: R.orders.ship, units: R.orders.units,
      express: R.orders.express, lineStart: R.orders.lineStart, lineBin: R.orders.lineBin },
    cartons: { truck: Uint16Array.from(R.cartons.truck), damaged: Uint8Array.from(R.cartons.damaged), avail: Float64Array.from(R.cartons.avail) },
    inbound: R.inbound.map(t => ({ id: t.id, arr: t.arr, ds: t.ds, de: t.de, cartons: t.cartons, door: t.door })),
    outbound: R.outbound, window: R.window,
    shifts: R.shifts.map(s => ({ worker: s.worker, role: s.role, shift: s.shift, s: s.s, e: s.e, day: s.day, overtime: s.overtime, busy: s.busy, tasks: s.tasks,
      present: s.present === 0 ? 0 : 1, nh: s.nh || 0, speed: s.speed || 1 })),
    breaks: (R.breaks || []).map(b => ({ worker: b.worker, s: b.s, e: b.e })), jams: R.jams ? { s: Array.from(R.jams.s), e: Array.from(R.jams.e) } : { s: [], e: [] } };
}

const api = { simulate, kpis, toReplay, skuMaster, DEFAULT, RNG, ROLES, STAGE };
if (typeof module !== "undefined" && module.exports) module.exports = api; else root.FCSim = api;
})(typeof self !== "undefined" ? self : globalThis);
