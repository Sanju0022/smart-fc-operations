/* Smart FC — replay index. Turns a task log (recorded Python run or a browser run from simcore.js) into
   fast "what is happening at minute t" queries. Every count is exact: it is read from the log with a binary
   search, not interpolated. Works in the browser and in Node (tests). */
(function (root) {
"use strict";
const RP = { ARR: 4, LEAVE: 4, BELT: 60, SORT: 90 };   // minutes to walk in / out, belt speeds in metres per simulated minute
const ROLES = ["pick", "pack", "sort", "receive", "stow", "stage"];   // index = task stage code (stage 5 = staging)
RP.ROLES = ROLES;

/* ---- decode the recorded run embedded in the page (base64 -> zlib -> byte un-shuffle -> typed arrays) */
RP.decode = function (pack, unzlib) {
  const bin = atob(pack.z), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  const raw = unzlib(u), A = {}, CT = { uint8: Uint8Array, uint16: Uint16Array, uint32: Uint32Array, float32: Float32Array };
  if (raw.length !== pack.head.bytes) throw new Error("replay block is damaged");
  for (const [name, dt, len, off, sh] of pack.head.arrays) {
    const C = CT[dt], w = C.BYTES_PER_ELEMENT, bytes = new Uint8Array(len * w);
    if (sh) for (let b = 0; b < w; b++) { const src = off + b * len; for (let i = 0; i < len; i++) bytes[i * w + b] = raw[src + i]; }
    else bytes.set(raw.subarray(off, off + len * w));
    A[name] = new C(bytes.buffer, 0, len);
  }
  const h = pack.head;
  return { workers: h.workers, shifts: h.shifts, inbound: h.inbound, outbound: h.outbound, window: h.window, breaks: h.breaks || [], jams: h.jams || { s: [], e: [] },
    tasks: { stage: A.t_stage, kind: A.t_kind, entity: A.t_entity, attempt: A.t_attempt, outcome: A.t_outcome, worker: A.t_worker, queued: A.t_queued, start: A.t_start, end: A.t_end },
    orders: { created: A.o_created, promised: A.o_promised, ready: A.o_ready, ship: A.o_ship, units: A.o_units,
      express: A.o_express, lineStart: A.o_line_start, lineBin: A.o_line_bin },
    cartons: { truck: A.c_truck, damaged: A.c_damaged, avail: A.c_avail } };
};

/* number of values <= t in an ascending array */
function cnt(a, t) { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] <= t) lo = m + 1; else hi = m; } return lo; }
RP.cnt = cnt;
const sorted = (arr, keep) => { const o = []; for (let i = 0; i < arr.length; i++) if (!keep || keep(i)) { const v = arr[i]; if (v === v) o.push(v); } return Float64Array.from(o).sort(); };

/* ---- build the index */
RP.index = function (rp, cutoffs) {
  const T = rp.tasks, O = rp.orders, C = rp.cartons, nT = T.start.length, nO = O.created.length, nC = C.avail.length;
  const X = { rp, nT, nO, nC, t0: rp.window.t0, t1: rp.window.t1, cutoffs: cutoffs || [600, 840, 1080, 1290] };
  const { t0, t1 } = X;
  X.q = []; X.s = []; X.e = [];
  for (let st = 0; st < ROLES.length; st++) { X.q.push(sorted(T.queued, i => T.stage[i] === st)); X.s.push(sorted(T.start, i => T.stage[i] === st)); X.e.push(sorted(T.end, i => T.stage[i] === st)); }
  X.created = sorted(O.created); X.ready = sorted(O.ready); X.ship = sorted(O.ship);
  const late = i => !(O.ship[i] <= O.promised[i]), meas = i => O.created[i] >= t0 && O.created[i] < t1;
  X.lateDue = sorted(O.promised, late); X.lateShip = sorted(O.ship, late);
  X.dueM = sorted(O.promised, meas); X.lateDueM = sorted(O.promised, i => meas(i) && late(i));
  X.stowBase = cnt(X.e[4], t0);
  X.damEnd = sorted(T.end, i => T.stage[i] === 3 && T.outcome[i] === 3); X.damBase = cnt(X.damEnd, t0);

  /* shifts per worker, station slot per shift, real end of each shift (overtime to finish a task) */
  const nW = rp.workers.length;
  X.wShifts = Array.from({ length: nW }, () => []);
  const absS = {}, absE = {}; ROLES.forEach(r => { absS[r] = []; absE[r] = []; });
  for (const s of rp.shifts) { const r = s.role || rp.workers[s.worker].role;
    if (s.present === 0) { absS[r].push(s.s); absE[r].push(s.e); continue; }          // no-show: nobody walks in
    X.wShifts[s.worker].push({ worker: s.worker, role: r, shift: s.shift || rp.workers[s.worker].shift, s: s.s, e: s.e, end2: s.e, slot: 0, n: 0, busy: 0, first: -1,
      nh: s.nh || 0, speed: s.speed || 1, brk: [] }); }
  for (const l of X.wShifts) l.sort((a, b) => a.s - b.s);
  X.absS = {}; X.absE = {}; for (const r of ROLES) { X.absS[r] = Float64Array.from(absS[r]).sort(); X.absE[r] = Float64Array.from(absE[r]).sort(); }
  /* breaks: attached to the shift they fall in; per role sorted starts / ends for "how many are on a break now" */
  const brS = {}, brE = {}; ROLES.forEach(r => { brS[r] = []; brE[r] = []; });
  for (const b of rp.breaks || []) { const l = X.wShifts[b.worker]; let sh = null; for (const x of l) if (x.s <= b.s + 1e-6 && b.s < x.e + 600) sh = x;
    if (!sh) continue; sh.brk.push([b.s, b.e]); brS[sh.role].push(b.s); brE[sh.role].push(b.e); }
  X.brS = {}; X.brE = {}; for (const r of ROLES) { X.brS[r] = Float64Array.from(brS[r]).sort(); X.brE[r] = Float64Array.from(brE[r]).sort(); }
  X.jamS = Float64Array.from((rp.jams && rp.jams.s) || []); X.jamE = Float64Array.from((rp.jams && rp.jams.e) || []);
  const wCount = new Int32Array(nW); for (let k = 0; k < nT; k++) wCount[T.worker[k]]++;
  X.wTasks = Array.from({ length: nW }, (_, w) => new Int32Array(wCount[w])); wCount.fill(0);
  for (let k = 0; k < nT; k++) { const w = T.worker[k]; X.wTasks[w][wCount[w]++] = k; }
  for (let w = 0; w < nW; w++) X.wTasks[w].sort((a, b) => T.start[a] - T.start[b]);
  X.tShift = new Array(nT);
  for (let w = 0; w < nW; w++) { const sl = X.wShifts[w]; let j = 0;
    for (const k of X.wTasks[w]) { while (j + 1 < sl.length && sl[j + 1].s <= T.start[k]) j++; const sh = sl[j]; X.tShift[k] = sh;
      if (sh) { if (T.end[k] > sh.end2) sh.end2 = T.end[k]; if (sh.first < 0) sh.first = k; sh.n++; sh.busy += T.end[k] - T.start[k]; } } }
  X.slots = {}; X.onS = {}; X.onE = {};
  for (const r of ROLES) { const list = []; for (const l of X.wShifts) for (const s of l) if (s.role === r) list.push(s); list.sort((a, b) => a.s - b.s);
    const free = []; for (const s of list) { let i = 0; while (i < free.length && free[i] > s.s - RP.ARR - 1e-9) i++; s.slot = i; free[i] = s.end2 + RP.LEAVE; }
    X.slots[r] = free.length; X.onS[r] = Float64Array.from(list.map(s => s.s)).sort(); X.onE[r] = Float64Array.from(list.map(s => s.e)).sort(); }

  /* order -> its pack tasks (in time order), conveyor emissions */
  const pOff = new Int32Array(nO + 1); for (let k = 0; k < nT; k++) if (T.stage[k] === 1) pOff[T.entity[k] + 1]++;
  for (let i = 0; i < nO; i++) pOff[i + 1] += pOff[i];
  const pFill = pOff.slice(0, nO), packs = new Int32Array(pOff[nO]);
  for (let k = 0; k < nT; k++) if (T.stage[k] === 1) packs[pFill[T.entity[k]]++] = k;      // tasks are in start order already
  X.packOf = (o, a) => { const j = pOff[o] + a - 1; return j < pOff[o + 1] ? packs[j] : -1; };
  const byEnd = st => { const ix = []; for (let k = 0; k < nT; k++) if (T.stage[k] === st) ix.push(k); ix.sort((a, b) => T.end[a] - T.end[b]); return Int32Array.from(ix); };
  X.pickByEnd = byEnd(0); X.pickEnd = Float64Array.from(X.pickByEnd, k => T.end[k]);
  X.packByEnd = byEnd(1).filter(k => T.outcome[k] === 0); X.packEnd = Float64Array.from(X.packByEnd, k => T.end[k]);
  const stowByEnd = byEnd(4); X.stowRank = new Int32Array(nT).fill(-1); stowByEnd.forEach((k, i) => { X.stowRank[k] = i - X.stowBase; });

  /* inbound trucks: by id, per door, visual rig per truck, yard queue position */
  X.truckById = {}; X.inbound = rp.inbound.map(t => Object.assign({}, t)).sort((a, b) => a.arr - b.arr);
  const rigFree = [];
  for (const t of X.inbound) { X.truckById[t.id] = t; t.avail = t.de; t.hold = 0;
    if (!(t.ds === t.ds)) continue;
    for (const o of X.inbound) if (o !== t && o.arr <= t.arr && o.ds > t.arr + 1e-6 && o.ds === o.ds) t.hold++;
    let i = 0; while (i < rigFree.length && rigFree[i] > t.arr - 3) i++; t.rig = i; rigFree[i] = t.de + 4; }
  X.rigs = Math.max(1, rigFree.length);
  X.doors = Math.max(1, ...X.inbound.map(t => (t.door | 0) + 1));
  X.dAvail = []; X.dRecv = [];
  for (let d = 0; d < X.doors; d++) { const door = j => { const tr = X.truckById[C.truck[j] + 1]; return tr && tr.door === d; };
    X.dAvail.push(sorted(C.avail, door)); X.dRecv.push(sorted(T.start, k => T.stage[k] === 3 && door(T.entity[k]))); }

  /* outbound trucks with lane, promised and missed orders */
  const prom = new Map(), miss = new Map();
  for (let i = 0; i < nO; i++) { const p = O.promised[i]; prom.set(p, (prom.get(p) || 0) + 1); if (late(i)) miss.set(p, (miss.get(p) || 0) + 1); }
  X.outbound = rp.outbound.map(o => ({ t: o.t, pkgs: o.pkgs, lane: o.lane !== undefined ? o.lane : Math.max(0, X.cutoffs.indexOf(Math.round(o.t % 1440))),
    promised: o.promised !== undefined ? o.promised : (prom.get(o.t) || 0), missed: o.missed !== undefined ? o.missed : (miss.get(o.t) || 0) })).sort((a, b) => a.t - b.t);
  X.outT = Float64Array.from(X.outbound, o => o.t);
  X.laneOf = t => Math.max(0, X.cutoffs.indexOf(Math.round(((t % 1440) + 1440) % 1440)));
  return X;
};

/* ---- everything the dashboard shows for minute t */
RP.state = function (X, t) {
  const q = {}; ROLES.forEach((r, i) => { q[r] = cnt(X.q[i], t) - cnt(X.s[i], t); });
  q.open = cnt(X.created, t) - cnt(X.ready, t); q.staged = cnt(X.ready, t) - cnt(X.ship, t);
  const on = {}, busy = {}, rate = {}, brk = {}, absent = {};
  ROLES.forEach((r, i) => { on[r] = cnt(X.onS[r], t) - cnt(X.onE[r], t); busy[r] = cnt(X.s[i], t) - cnt(X.e[i], t); rate[r] = cnt(X.e[i], t) - cnt(X.e[i], t - 60);
    brk[r] = cnt(X.brS[r], t) - cnt(X.brE[r], t); absent[r] = cnt(X.absS[r], t) - cnt(X.absE[r], t); });
  const jx = cnt(X.jamS, t) - 1, jam = jx >= 0 && X.jamE[jx] > t ? { s: X.jamS[jx], e: X.jamE[jx] } : null;
  const due = cnt(X.dueM, t), lateDue = cnt(X.lateDueM, t);
  const docked = X.inbound.filter(x => x.ds <= t && t < x.de), waiting = X.inbound.filter(x => x.arr <= t && t < x.ds);
  const ni = cnt(X.outT, t), next = X.outbound[ni] || null, lastOut = ni > 0 ? X.outbound[ni - 1] : null;
  return { t, q, on, busy, rate, brk, absent, jam, stowed: cnt(X.e[4], t) - X.stowBase, damaged: cnt(X.damEnd, t) - X.damBase,
    lateOpen: cnt(X.lateDue, t) - cnt(X.lateShip, t), due, lateDue, onTimeSoFar: due ? 1 - lateDue / due : null,
    placed: cnt(X.created, t) - cnt(X.created, X.t0), shipped: cnt(X.ship, t) - cnt(X.ship, X.t0), docked, waiting, next, lastOut, nextLane: next ? next.lane : 0 };
};

/* ---- what one worker is doing at minute t: phase 0 off, 1 walking in, 2 on a task, 3 waiting, 4 walking out, 5 on a break */
RP.workerAt = function (X, w, t, out) {
  out = out || {}; out.phase = 0; out.k = -1; out.prev = -1; out.u = 0; out.sh = null;
  const sl = X.wShifts[w]; let lo = 0, hi = sl.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (sl[m].s - RP.ARR <= t) lo = m + 1; else hi = m; }
  if (!lo) return out; const sh = sl[lo - 1]; if (t >= sh.end2 + RP.LEAVE) return out;
  out.sh = sh;
  const T = X.rp.tasks, wt = X.wTasks[w]; let a = 0, b = wt.length;
  while (a < b) { const m = (a + b) >> 1; if (T.start[wt[m]] <= t) a = m + 1; else b = m; }
  const k = a ? wt[a - 1] : -1, inShift = k >= 0 && X.tShift[k] === sh;
  if (t < sh.s) { out.phase = 1; out.u = (t - (sh.s - RP.ARR)) / RP.ARR; return out; }
  if (inShift && T.end[k] > t) { out.phase = 2; out.k = k; out.u = (t - T.start[k]) / Math.max(1e-6, T.end[k] - T.start[k]); out.prev = a >= 2 && X.tShift[wt[a - 2]] === sh ? wt[a - 2] : -1; return out; }
  out.prev = inShift ? k : -1;
  if (t >= sh.end2) { out.phase = 4; out.u = (t - sh.end2) / RP.LEAVE; return out; }
  for (const b of sh.brk) if (t >= b[0] && t < b[1]) { out.phase = 5; out.b0 = b[0]; out.b1 = b[1]; out.u = (t - b[0]) / (b[1] - b[0]); return out; }   // on a break
  out.phase = 3; return out;
};
/* tasks done and busy minutes of a shift up to minute t (for the inspector) */
RP.shiftProgress = function (X, sh, t) {
  const T = X.rp.tasks, wt = X.wTasks[sh.worker]; let n = 0, busy = 0;
  for (const k of wt) { if (X.tShift[k] !== sh) continue; if (T.start[k] > t) break; n += T.end[k] <= t ? 1 : 0; busy += Math.min(t, T.end[k]) - T.start[k]; }
  return { done: n, busy, util: t > sh.s ? busy / (Math.min(t, sh.end2) - sh.s) : 0 };
};
/* hourly table (same definitions as sql/08_hourly_backlog.sql) */
RP.hourly = function (X) { const H = []; for (let t = X.t0; t < X.t1; t += 60) { const s = RP.state(X, t); H.push({ t, open: s.q.open, pick: s.q.pick, pack: s.q.pack, sort: s.q.sort, stage: s.q.stage, staged: s.q.staged, receive: s.q.receive, stow: s.q.stow }); } return H; };

if (typeof module !== "undefined" && module.exports) module.exports = RP; else root.FCReplay = RP;
})(typeof self !== "undefined" ? self : globalThis);
