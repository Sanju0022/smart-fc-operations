/* Smart FC — exact replay actors. A Crew is every moving thing for one simulation run: people, forklifts, trucks,
   totes, parcels and stock. Each pose is a pure function of (task log, minute t): the picker walking to a rack is the
   picker who really did that task in the log, for exactly as long as the task took. Two crews can be shown side by side. */
(function () {
"use strict";
const T = window.THREE, FC = window.FCScene, RP = window.FCReplay, M = FC.models, H = FC.h;
const { mat, clamp, lerp, ease, damp } = H, L = FC.L, PI = Math.PI;
const MAN = 2.5, GAP = 20, LOAD = 30;      // truck manoeuvre, gap before the next carrier arrives, loading window (simulated minutes)
const CROSS = 3.2, CAGE = 50, PER_TOTE = 10, PER_BUFFER = 20;
let PER_PALLET = 10;   // cartons per green pallet; raised for long runs so the racks never overflow (see bind)
const VEST = { pick: 0xeb6834, pack: 0x1baf7a, sort: 0x9085e9, receive: 0x3987e5, stage: 0xe8c547 };
const hash = (n, s) => { let x = Math.imul(n + 1, 0x9E3779B1) ^ Math.imul(s + 7, 0x85EBCA6B); x ^= x >>> 15; x = Math.imul(x, 0x2C1B3C6D); x ^= x >>> 12; x = Math.imul(x, 0x297A2D39); x ^= x >>> 15; return (x >>> 0) / 4294967296; };
const smooth = k => { k = clamp(k, 0, 1); return k * k * (3 - 2 * k); };
const M4 = new T.Matrix4(), Qt = new T.Quaternion(), Eu = new T.Euler(), V1 = new T.Vector3(), V2 = new T.Vector3(), COL = new T.Color();
const P = { x: 0, z: 0, yaw: 0 };
function along(pts, k) {   // point at fraction k (by distance) of a polyline [x0, z0, x1, z1, ...]
  const n = pts.length >> 1; let tot = 0; for (let i = 1; i < n; i++) tot += Math.hypot(pts[2 * i] - pts[2 * i - 2], pts[2 * i + 1] - pts[2 * i - 1]);
  P.yaw = 0; if (tot < 1e-6) { P.x = pts[0]; P.z = pts[1]; return; }
  let d = clamp(k, 0, 1) * tot;
  for (let i = 1; i < n; i++) { const ax = pts[2 * i - 2], az = pts[2 * i - 1], bx = pts[2 * i], bz = pts[2 * i + 1], l = Math.hypot(bx - ax, bz - az);
    if (d <= l || i === n - 1) { const f = l ? Math.min(1, d / l) : 1; P.x = ax + (bx - ax) * f; P.z = az + (bz - az) * f; if (l > 1e-3) P.yaw = Math.atan2(-(bz - az), bx - ax); return; } d -= l; }
}
const bridgeY = (x, z) => (Math.abs(x - L.bridgeX) < 0.75 && Math.abs(z - L.mainZ) < 1.6) ? 1.12 * (1 - Math.pow(Math.abs(z - L.mainZ) / 1.6, 2)) : 0;

/* ------------------------------------------------------------------ where things are */
const rows = new Set(L.rackRows);
function pickSpot(o) { const a = L.aisles[(hash(o, 1) * L.aisles.length) | 0]; let side = hash(o, 2) < 0.5 ? -1 : 1; if (!rows.has(a + 3 * side)) side = -side;
  return [L.rackX0 + 1 + hash(o, 3) * (L.bays * L.bayW - 2), a + side * 1.05, a, side, 2]; }
/* real storage location of an order line: bin code = (aisle-1)*96 + (side R?48:0) + (bay-1)*4 + (level-1) */
function binSpot(code) { const ai = Math.floor(code / 96), r = code % 96, side = r >= 48 ? 1 : -1, bay = Math.floor((r % 48) / 4) + 1, lv = (r % 4) + 1, a = L.aisles[ai];
  return [L.rackX0 + (bay - 0.5) * L.bayW, a + side * 1.05, a, side, lv]; }
const MAX_STOPS = 3;
/* the stops of one pick task: the order's lines (max 3 shown), in walking order (aisle by aisle, far end first) */
function pickStops(X, o) {
  const OR = X.rp.orders; if (!OR.lineStart) return [pickSpot(o)];
  const a = OR.lineStart[o], b = Math.min(OR.lineStart[o + 1], a + MAX_STOPS), st = [];
  for (let k = a; k < b; k++) st.push(binSpot(OR.lineBin[k]));
  return st.sort((u, v) => u[2] - v[2] || u[0] - v[0]);
}
const benchX = slot => L.benchX[slot % L.benchX.length];
function station(role, slot) {
  if (role === "pick") return [CROSS - 0.9 * Math.floor(slot / L.aisles.length), L.aisles[slot % L.aisles.length] + 0.7];
  if (role === "pack") return [benchX(slot) + (slot >= L.benchX.length ? 0.75 : 0), L.packerZ];
  if (role === "sort") return [L.sorter.x0 - 1.3, 12.9 - (slot % 5) * 1.4];
  if (role === "stage") return [L.laneX0 + 0.4, L.outDoors[slot % L.outDoors.length] + 1.9 - Math.floor(slot / L.outDoors.length) * 3.8];
  return [-45.6 - Math.floor(slot / 3) * 1.1, L.inDoors[slot % 3] + 3.2];
}
function routeIn(role, slot) { const s = station(role, slot), ex = L.entrance.x + (slot % 5 - 2) * 0.55;
  if (role === "pick") return [ex, 31, ex, 26.4, s[0], 26.4, s[0], s[1]];
  if (role === "pack") return [ex, 31, ex, 26.4, L.bridgeX, 26.4, L.bridgeX, L.packerZ, s[0], s[1]];
  if (role === "sort") return [ex, 31, ex, 26.4, L.bridgeX, 26.4, L.bridgeX, 13.4, s[0], 13.4, s[0], s[1]];
  if (role === "stage") return [ex, 31, ex, 26.4, L.laneX0 - 1.0, 26.4, L.laneX0 - 1.0, s[1], s[0], s[1]];
  return [ex, 31, ex, 26.4, -35.6, 22.6, s[0], 22.6, s[0], s[1]]; }
const forkPark = slot => [-38.3, -21 + (slot % 9) * 4.4];
const forkHome = slot => [L.charge.x - 2.4 + slot * 1.6, L.charge.z + 2.5];
const bufferZ = j => -26 + (j % 20) * 1.35;

/* ------------------------------------------------------------------ truck paths (trailer rear is the reference point) */
function bez(p0, p1, p2, p3, u, o) { const a = 1 - u; o.x = a * a * a * p0.x + 3 * a * a * u * p1.x + 3 * a * u * u * p2.x + u * u * u * p3.x; o.z = a * a * a * p0.z + 3 * a * a * u * p1.z + 3 * a * u * u * p2.z + u * u * u * p3.z; return o; }
const R1 = { x: 0, z: 0 }, R2 = { x: 0, z: 0 };
function rigPose(side, laneZ, phase, u, out) {   // side -1 west (inbound), +1 east (outbound); phase "arrive" | "leave" | "docked"
  const dock = { x: side * 60.6, z: laneZ }, far = { x: side * 190, z: 48 }; let rev = false;
  if (phase === "arrive") {
    if (u < 0.55) { const k = u / 0.55, A = far, B = { x: side * 110, z: 48 }, C = { x: side * 84, z: 52 }, Dd = { x: side * 84, z: laneZ - 12 }; bez(A, B, C, Dd, k, R1); bez(A, B, C, Dd, Math.min(1, k + 0.01), R2); }
    else { const k = (u - 0.55) / 0.45; rev = true; const A = { x: side * 84, z: laneZ - 12 }, B = { x: side * 84, z: laneZ - 2 }, C = { x: side * 74, z: laneZ }; bez(A, B, C, dock, k, R1); bez(A, B, C, dock, Math.min(1, k + 0.01), R2); }
  } else if (phase === "leave") {
    const A = dock, B = { x: side * 76, z: laneZ }, C = { x: side * 86, z: laneZ + 8 }, Dd = { x: side * 86, z: 48 };
    if (u < 0.6) { const k = u / 0.6; bez(A, B, C, Dd, k, R1); bez(A, B, C, Dd, Math.min(1, k + 0.01), R2); }
    else { const k = (u - 0.6) / 0.4, B2 = { x: side * 92, z: 48 }, C2 = { x: side * 130, z: 48 }; bez(Dd, B2, C2, far, k, R1); bez(Dd, B2, C2, far, Math.min(1, k + 0.01), R2); }
  } else { R1.x = dock.x; R1.z = dock.z; R2.x = dock.x + side; R2.z = dock.z; }
  let dx = R2.x - R1.x, dz = R2.z - R1.z; if (rev) { dx = -dx; dz = -dz; } if (phase === "docked" || Math.hypot(dx, dz) < 1e-5) { dx = side; dz = 0; }
  out.position.set(R1.x, L.yard, R1.z); out.rotation.y = Math.atan2(-dz, dx);
}

/* ------------------------------------------------------------------ instanced helpers */
function pool(geo, material, max, parent, colour) { const m = new T.InstancedMesh(geo, material, max); m.count = 0; m.castShadow = true; m.receiveShadow = true; m.frustumCulled = false;
  if (colour) { for (let i = 0; i < max; i++) m.setColorAt(i, COL.set(0xffffff)); m.instanceColor.needsUpdate = true; } parent.add(m); return m; }
function put(m, i, x, y, z, ry = 0, sx = 1, sy = 1, sz = 1) { Eu.set(0, ry, 0); M4.compose(V1.set(x, y, z), Qt.setFromEuler(Eu), V2.set(sx, sy, sz)); m.setMatrixAt(i, M4); }
function stack(m, n, ox, oy, oz, cols, rws, dx, dy, dz) {
  const k = Math.min(m.instanceMatrix.count, Math.max(0, Math.ceil(n - 1e-9))); if (m.userData.k === k) return k; m.userData.k = k;
  for (let i = 0; i < k; i++) { const lay = Math.floor(i / (cols * rws)), j = i % (cols * rws); put(m, i, ox + (j % cols) * dx, oy + lay * dy, oz + Math.floor(j / cols) * dz); }
  m.count = k; m.instanceMatrix.needsUpdate = true; return k;
}

/* ------------------------------------------------------------------ the crew */
class Crew {
  constructor(idx) {
    this.idx = idx; this.run = null; this.lastT = null; this.clock = 0;
    const g = this.g = new T.Group(); g.name = "crew" + idx; FC.root.add(g); const MAT = FC.MAT;
    this.people = { pick: [], pack: [], sort: [], receive: [], stage: [] }; this.forks = []; this.rigsIn = []; this.rigsOut = []; this.all = [];
    const carriers = [["CARRIER · 10:00", "#2a78d6", 0x1c5cab], ["CARRIER · 14:00", "#eb6834", 0xb1452a], ["CARRIER · 18:00", "#199e70", 0x0f6b4c], ["CARRIER · 21:30", "#6250d6", 0x4a3aa7]];
    L.outDoors.forEach((z, i) => { const [lab, col, cab] = carriers[i % 4]; this.rigsOut.push(this.actor(M.truck(lab, col, cab), { kind: "outTruck", lane: i })); });
    const door = (x, z) => { const d = new T.Mesh(new T.BoxGeometry(0.12, 4.2, 3.6), MAT.door); d.position.set(x, 2.1, z); d.castShadow = true; g.add(d); return { mesh: d, open: 0 }; };
    this.doors = { in: L.inDoors.map(z => door(-60.05, z)), out: L.outDoors.map(z => door(60.05, z)) };
    this.signals = pool(new T.SphereGeometry(0.16, 10, 8), new T.MeshBasicMaterial({ toneMapped: false }), 7, g, true); this.signals.castShadow = false;
    L.inDoors.forEach((z, i) => put(this.signals, i, -59.82, 4.9, z + 2.35)); L.outDoors.forEach((z, i) => put(this.signals, 3 + i, 59.82, 4.9, z + 2.35)); this.signals.count = 7;
    const tote = new T.BoxGeometry(0.55, 0.3, 0.4), parcel = new T.BoxGeometry(0.42, 0.28, 0.34), carton = new T.BoxGeometry(0.55, 0.42, 0.45);
    this.totes = pool(tote, MAT.toteW, 96, g, true); this.parcels = pool(parcel, MAT.parcel, 128, g);
    this.backlog = pool(new T.BoxGeometry(0.58, 0.34, 0.42), MAT.toteRed, 400, g); this.packBuf = pool(tote, MAT.tote, 240, g); this.sortBuf = pool(parcel, MAT.parcel, 60, g);
    this.recv = L.inDoors.map(() => pool(carton, MAT.box, 252, g)); this.damaged = pool(carton, MAT.boxDamaged, 120, g);
    this.bufPal = pool(FC.geo.pallet, MAT.pallet, 20, g); this.bufLoad = pool(new T.BoxGeometry(1.08, 1.0, 0.95), MAT.box, 20, g);
    this.cages = pool(M.cageGeo(), MAT.cage, 32 * L.outDoors.length, g); this.cageFill = pool(new T.BoxGeometry(0.74, 1.0, 0.64), MAT.parcel, 32 * L.outDoors.length, g);
    this.benchBox = pool(new T.BoxGeometry(0.42, 0.3, 0.34), MAT.parcel, L.benchX.length * 2, g);
    const fr = FC.slots.fresh; this.fresh = { pal: pool(FC.geo.pallet, MAT.pallet, fr.length, g), load: pool(FC.geo.load, MAT.boxNew, fr.length, g), shown: -1, part: -1 };
    fr.forEach((s, i) => { put(this.fresh.pal, i, s.x, s.y + 0.07, s.z); put(this.fresh.load, i, s.x, s.y + 0.64, s.z); });
    this.ws = {}; this.Q = {};
  }
  actor(obj, a) { a.g = obj; a.crew = this; a.cx = null; obj.visible = false; this.g.add(obj); obj.traverse(o => { if (o.isMesh) o.userData.pickRoot = a; }); this.all.push(a); return a; }
  bind(run) {
    this.run = run; this.lastT = null; const X = run.X;
    PER_PALLET = Math.max(10, Math.ceil(X.nC / FC.slots.fresh.length / 10) * 10); FC.PER_PALLET = PER_PALLET;
    for (const role of ["pick", "pack", "sort", "receive", "stage"]) while (this.people[role].length < (X.slots[role] || 0)) {
      const i = this.people[role].length, p = M.person(VEST[role], i * 3 + role.length + this.idx * 5), a = this.actor(p, { kind: "worker", role, slot: i, w: -1, walk: 0 });
      if (role === "pick") { a.cart = M.cart(); p.add(a.cart); }
      if (role === "receive") { a.box = new T.Mesh(new T.BoxGeometry(0.5, 0.38, 0.42), FC.MAT.box); a.box.position.set(0.38, 1.02, 0); a.box.castShadow = true; a.box.visible = false; p.add(a.box); a.box.userData.pickRoot = a; }
      this.people[role].push(a); }
    while (this.forks.length < Math.max(4, X.slots.stow)) { const i = this.forks.length; const a = this.actor(M.forklift(i + 2), { kind: "forklift", role: "stow", slot: i, w: -1 }); a.g.visible = true; this.forks.push(a); }
    while (this.rigsIn.length < X.rigs) this.rigsIn.push(this.actor(M.truck("SUPPLIER INBOUND", "#c98500", 0x8a8f96), { kind: "inTruck", truck: null }));
    for (const k of ["backlog", "packBuf", "sortBuf", "damaged", "bufPal", "bufLoad", "cages", "cageFill"]) this[k].userData.k = -1; this.recv.forEach(m => { m.userData.k = -1; });
  }

  /* --- one frame: put everything where the log says it is at minute S.t */
  pose(S, dt) {
    const run = this.run, X = run.X, Tk = X.rp.tasks, t = S.t, st = S.states[this.idx];
    const rate = S.playing ? S.speed : 0, snap = S.snap || !S.motion || this.lastT === null;
    const lam = clamp(16 / Math.max(0.25, rate), 2, 40), fast = rate > 4; this.lastT = t; this.clock += dt * (S.playing && S.motion ? Math.min(1, 0.35 + rate) : 0);
    const Q = this.Q, ws = this.ws;
    for (const a of this.all) if (a.kind === "worker") { a.used = false; }
    for (const a of this.forks) { a.used = false; }
    let nb = 0;
    /* people and forklifts */
    for (let w = 0; w < X.rp.workers.length; w++) {
      RP.workerAt(X, w, t, ws); if (!ws.phase) continue;
      const sh = ws.sh, role = sh.role, a = role === "stow" ? this.forks[sh.slot] : (this.people[role] || [])[sh.slot]; if (!a) continue;
      a.used = true; a.w = w; a.phase = ws.phase; a.k = ws.k; a.sh = sh; Q.mode = "idle"; Q.y = 0; Q.lift = 0.05; Q.load = false; Q.tote = false; Q.box = false; Q.yaw = 0;
      if (role === "stow") this.poseFork(X, ws, sh.slot, Q);
      else {
        const stn = station(role, sh.slot);
        if (ws.phase === 1) { along(routeIn(role, sh.slot), smooth(ws.u)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = role === "pick" ? "push" : "walk"; }
        else if (ws.phase === 4) { const r = routeIn(role, sh.slot), last = this.lastSpot(X, role, ws, stn); const back = [last[0], last[1]]; for (let i = r.length - 4; i >= 0; i -= 2) back.push(r[i], r[i + 1]);
          along(back, smooth(ws.u)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = role === "pick" ? "push" : "walk"; }
        else if (ws.phase === 5) {   // break: walk to the break area by the staff entrance, sit out the break, walk back
          const r = routeIn(role, sh.slot), last = this.lastSpot(X, role, ws, stn), wlk = Math.min(RP.ARR, (ws.b1 - ws.b0) / 3), tin = t - ws.b0, tl = ws.b1 - t;
          const k = (({ pick: 0, pack: 1, sort: 2, stage: 3, receive: 4 })[role] * 11 + sh.slot) % 24, spot = [L.entrance.x - 5.5 + (k % 8) * 1.1, 28.4 + Math.floor(k / 8) * 0.9];
          const out_ = [last[0], last[1]]; for (let i = r.length - 4; i >= 2; i -= 2) out_.push(r[i], r[i + 1]); out_.push(spot[0], spot[1]);
          if (tin < wlk) { along(out_, smooth(tin / wlk)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = role === "pick" ? "push" : "walk"; }
          else if (tl < wlk) { const back = [spot[0], spot[1]]; for (let i = 2; i < r.length; i += 2) back.push(r[i], r[i + 1]); along(back, smooth(1 - tl / wlk)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = role === "pick" ? "push" : "walk"; }
          else { Q.x = spot[0]; Q.z = spot[1]; Q.yaw = PI; Q.mode = "idle"; } }
        else if (role === "pick") this.posePicker(X, ws, stn, Q);
        else if (role === "receive") this.poseReceiver(X, ws, stn, Q);
        else if (role === "stage") { const busy = ws.phase === 2, k = busy ? Math.sin(PI * ws.u) : 0;   // carry the parcel from the chute into the lane and back
          Q.x = stn[0] + 1.6 * k; Q.z = stn[1]; Q.mode = busy ? "walk" : "idle"; Q.yaw = busy ? (ws.u < 0.5 ? 0 : PI) : -0.5; Q.tote = busy && ws.u < 0.5; }
        else { Q.x = stn[0]; Q.z = stn[1]; const busy = ws.phase === 2; Q.mode = busy ? "work" : "idle"; Q.yaw = role === "pack" ? -PI / 2 + (busy ? 0 : 0.5) : (busy ? 0 : -0.5);
          if (role === "pack" && busy && Tk.outcome[ws.k] !== 1 && nb < this.benchBox.instanceMatrix.count) { const s = 0.25 + 0.75 * ws.u; put(this.benchBox, nb++, stn[0] + 0.05, 0.96 + 0.15 * s, L.benchZ - 0.12, 0, s, s, s); } }
        Q.y = bridgeY(Q.x, Q.z);
      }
      this.place(a, Q, dt, snap, lam, fast, ws.phase === 2);
    }
    this.benchBox.count = nb; this.benchBox.instanceMatrix.needsUpdate = true;
    for (const a of this.all) if (a.kind === "worker" && !a.used) { a.g.visible = false; a.cx = null; a.w = -1; }
    for (const a of this.forks) if (!a.used) { const h = forkHome(a.slot); Q.x = h[0]; Q.z = h[1]; Q.yaw = PI / 2; Q.y = 0; Q.lift = 0; Q.load = false; Q.mode = "idle"; a.w = -1; a.phase = 0; this.place(a, Q, dt, snap, lam, fast, false); }

    this.poseTrucks(X, st, t, dt, snap, S);
    this.poseItems(X, st, t);
    this.posePiles(X, st, t);
  }
  lastSpot(X, role, ws, stn) { const Tk = X.rp.tasks; if (ws.prev < 0) return stn;
    if (role === "pick") { const st = pickStops(X, Tk.entity[ws.prev]); return [CROSS, st[st.length - 1][2]]; } if (role === "receive") return this.dropOf(X, ws.prev); return stn; }
  /* one pick task = walk to each line's bin, reach (low / waist / high shelf), walk back to the induction belt and drop the tote.
     70% of the task time is walking, 24% reaching (split over the stops), 6% dropping the tote. */
  posePicker(X, ws, stn, Q) {
    const Tk = X.rp.tasks; let px = stn[0], pz = stn[1]; if (ws.prev >= 0) { px = CROSS; pz = pickStops(X, Tk.entity[ws.prev]).slice(-1)[0][2]; }
    if (ws.phase !== 2) { Q.x = px; Q.z = pz; Q.yaw = 0; Q.mode = "idle"; return; }
    const stops = pickStops(X, Tk.entity[ws.k]), u = ws.u, legs = [];
    let cx = px, cz = pz, caz = null;
    for (const [sx, sz, az] of stops) { legs.push(caz === az ? [cx, cz, sx, sz] : [cx, cz, CROSS, cz === pz && caz === null ? pz : caz, CROSS, az, sx, sz]); cx = sx; cz = sz; caz = az; }
    legs.push([cx, cz, CROSS, caz]);
    const len = legs.map(pl => { let d = 0; for (let i = 2; i < pl.length; i += 2) d += Math.hypot(pl[i] - pl[i - 2], pl[i + 1] - pl[i - 1]); return d; }), tot = len.reduce((a, b) => a + b, 0) || 1;
    const dwell = 0.24 / stops.length; let t0 = 0;
    for (let k = 0; k <= stops.length; k++) {
      const w = 0.70 * len[k] / tot;
      if (u < t0 + w) { along(legs[k], smooth((u - t0) / Math.max(1e-6, w))); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = "push"; Q.tote = k > 0; return; }
      t0 += w; if (k === stops.length) break;
      if (u < t0 + dwell) { const [sx, sz, , side, lv] = stops[k]; Q.x = sx; Q.z = sz; Q.yaw = -side * PI / 2; Q.mode = lv === 1 ? "bend" : "reach"; Q.tote = k > 0 || u > t0 + 0.6 * dwell; return; }
      t0 += dwell;
    }
    Q.x = CROSS; Q.z = caz; Q.yaw = 0; Q.mode = "work"; Q.tote = u < 0.97;
  }
  dropOf(X, k) { const Tk = X.rp.tasks, j = Tk.entity[k]; return Tk.outcome[k] === 3 ? [-46.4, 19.4] : [-42.5, bufferZ(j)]; }
  poseReceiver(X, ws, stn, Q) {
    const Tk = X.rp.tasks, p0 = ws.prev >= 0 ? this.dropOf(X, ws.prev) : stn;
    if (ws.phase !== 2) { Q.x = p0[0]; Q.z = p0[1]; Q.mode = "idle"; return; }
    const j = Tk.entity[ws.k], tr = X.truckById[X.rp.cartons.truck[j] + 1], d = tr ? tr.door % L.inDoors.length : 1;
    const ax = -50.4 - hash(j, 4) * 3.4, az = L.inDoors[d] + (hash(j, 5) - 0.5) * 3.2, b = this.dropOf(X, ws.k), u = ws.u;
    if (u < 0.38) { along([p0[0], p0[1], ax, az], smooth(u / 0.38)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = "walk"; }
    else if (u < 0.48) { Q.x = ax; Q.z = az; Q.yaw = PI; Q.mode = "bend"; Q.box = u > 0.44; }
    else if (u < 0.93) { along([ax, az, b[0], b[1]], smooth((u - 0.48) / 0.45)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.mode = "carry"; Q.box = true; }
    else { Q.x = b[0]; Q.z = b[1]; Q.yaw = 0; Q.mode = "bend"; Q.box = u < 0.96; }
  }
  slotOf(X, k) { const r = X.stowRank[k], f = FC.slots.fresh, o = FC.slots.old; return r >= 0 ? f[Math.floor(r / PER_PALLET) % f.length] : o[(hash(X.rp.tasks.entity[k], 6) * o.length) | 0]; }
  poseFork(X, ws, slot, Q) {
    const park = forkPark(slot), home = forkHome(slot); Q.mode = "seated";
    if (ws.phase === 1) { along([home[0], home[1], home[0], 22.6, -38.3, 22.6, park[0], park[1]], smooth(ws.u)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; return; }
    if (ws.phase === 4) { along([park[0], park[1], -38.3, 22.6, home[0], 22.6, home[0], home[1]], smooth(ws.u)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; return; }
    if (ws.phase !== 2) { Q.x = park[0]; Q.z = park[1]; Q.yaw = 0; return; }
    const j = X.rp.tasks.entity[ws.k], zb = bufferZ(j), sl = this.slotOf(X, ws.k), up = sl.z > sl.row, az = up ? sl.row + 3 : sl.row - 3, zin = sl.z + (up ? 1.66 : -1.66), face = up ? PI / 2 : -PI / 2, u = ws.u, top = sl.y + 0.3;
    if (u < 0.08) { along([park[0], park[1], -39.5, zb], smooth(u / 0.08)); Q.x = P.x; Q.z = P.z; Q.yaw = u > 0.05 ? PI : P.yaw; }
    else if (u < 0.14) { Q.x = -39.5; Q.z = zb; Q.yaw = PI; Q.lift = lerp(0.02, 0.28, smooth((u - 0.08) / 0.06)); Q.load = u > 0.1; }
    else if (u < 0.5) { along([-39.5, zb, -37.3, az, sl.x, az], smooth((u - 0.14) / 0.36)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; Q.lift = 0.28; Q.load = true; }
    else if (u < 0.57) { Q.x = sl.x; Q.z = az; Q.yaw = face; Q.lift = lerp(0.28, top, smooth((u - 0.5) / 0.07)); Q.load = true; }
    else if (u < 0.64) { Q.x = sl.x; Q.z = lerp(az, zin, smooth((u - 0.57) / 0.07)); Q.yaw = face; Q.lift = top; Q.load = true; }
    else if (u < 0.7) { Q.x = sl.x; Q.z = zin; Q.yaw = face; Q.lift = lerp(top, sl.y + 0.02, smooth((u - 0.64) / 0.06)); Q.load = u < 0.68; }
    else if (u < 0.76) { Q.x = sl.x; Q.z = lerp(zin, az, smooth((u - 0.7) / 0.06)); Q.yaw = face; Q.lift = lerp(sl.y, 0.1, smooth((u - 0.7) / 0.06)); }
    else { along([sl.x, az, -37.3, az, park[0], park[1]], smooth((u - 0.76) / 0.24)); Q.x = P.x; Q.z = P.z; Q.yaw = P.yaw; }
  }
  place(a, Q, dt, snap, lam, fast, busy) {
    const g = a.g; let moved = 0;
    if (snap || a.cx === null) { a.cx = Q.x; a.cz = Q.z; a.cyaw = Q.yaw; a.cy = Q.y; a.clift = Q.lift; }
    else { const k = 1 - Math.exp(-lam * dt), nx = a.cx + (Q.x - a.cx) * k, nz = a.cz + (Q.z - a.cz) * k; moved = Math.hypot(nx - a.cx, nz - a.cz); a.cx = nx; a.cz = nz;
      let dy = Q.yaw - a.cyaw; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); a.cyaw += dy * (1 - Math.exp(-Math.min(lam, 12) * dt)); a.cy = damp(a.cy, Q.y, 10, dt); a.clift = damp(a.clift, Q.lift, Math.max(6, lam), dt); }
    g.visible = true; g.position.set(a.cx, a.cy, a.cz); g.rotation.y = a.cyaw; a.speed = dt > 0 ? moved / dt : 0;
    if (a.kind === "forklift") { M.setLift(g, a.clift); const u = g.userData; u.load.visible = Q.load; u.driver.visible = a.used; u.beacon.visible = a.used && a.speed > 0.2 && (Math.floor(performance.now() / 320) % 2 === 0);
      M.pose(u.driver, "seated", dt, snap, this.clock); a.carrying = Q.load; return; }
    const u = g.userData; u.walk += moved; let mode = Q.mode;
    if (fast && !snap) mode = a.speed > 0.5 ? (a.cart ? "push" : "walk") : busy ? "work" : "idle";
    else if ((mode === "walk" || mode === "push" || mode === "carry") && !snap && a.speed < 0.02) u.walk += dt * 0.6;
    M.pose(g, mode, dt, snap, this.clock); a.mode = mode;
    if (a.cart) a.cart.userData.tote.visible = Q.tote; if (a.box) a.box.visible = Q.box;
  }

  poseTrucks(X, st, t, dt, snap, S) {
    for (const a of this.rigsIn) { a.g.visible = false; a.truck = null; }
    const dockedDoor = [0, 0, 0];
    for (const tr of X.inbound) {
      if (!(tr.ds === tr.ds) || t < Math.min(tr.arr - 2, tr.ds - MAN) || t >= tr.de + MAN) continue;
      const a = this.rigsIn[tr.rig]; if (!a) continue; const g = a.g, z = L.inDoors[tr.door % L.inDoors.length], waits = tr.ds - tr.arr > MAN + 0.5, uHold = clamp(0.3 - 0.09 * tr.hold, 0.04, 0.3);
      let open = 0, cargo = 48; a.truck = tr; g.visible = true;
      if (t < tr.ds - MAN) rigPose(-1, z, "arrive", uHold * ease(clamp((t - (tr.arr - 2)) / 2, 0, 1)), g);
      else if (t < tr.ds) { const u = lerp(waits ? uHold : 0, 1, ease(clamp((t - (tr.ds - MAN)) / MAN, 0, 1))); rigPose(-1, z, "arrive", u, g); open = clamp((u - 0.5) * 6, 0, 1); }
      else if (t < tr.de) { rigPose(-1, z, "docked", 1, g); open = 1; cargo = Math.round(48 * (1 - clamp((t - tr.ds) / Math.max(0.5, tr.de - tr.ds), 0, 1))); dockedDoor[tr.door % 3] = 1; }
      else { const u = (t - tr.de) / MAN; rigPose(-1, z, "leave", ease(u), g); open = clamp(1 - u * 5, 0, 1); cargo = 0; }
      M.setTruckDoors(g, open); g.userData.cargo.count = cargo;
    }
    const next = st.next, staged = st.q.staged, loadK = next ? clamp((t - (next.t - LOAD)) / LOAD, 0, 1) : 0; this.loadK = loadK;
    const outDocked = [];
    this.rigsOut.forEach((a, lane) => {
      const g = a.g, z = L.outDoors[lane]; let last = -Infinity, hasNext = false; for (const o of X.outbound) if (o.lane === lane) { if (o.t <= t) last = o.t; else { hasNext = true; break; } }
      let open = 1, cargo = 0, docked = true; g.visible = true;
      if (t < last + MAN) { const u = (t - last) / MAN; rigPose(1, z, "leave", ease(u), g); open = clamp(1 - u * 5, 0, 1); cargo = 48; docked = false; }
      else if (t < last + GAP) { g.visible = false; docked = false; }
      else if (t < last + GAP + MAN) { const u = ease((t - last - GAP) / MAN); rigPose(1, z, "arrive", u, g); open = clamp((u - 0.5) * 6, 0, 1); docked = false; }
      else { rigPose(1, z, "docked", 1, g); if (next && next.lane === lane) cargo = Math.round(48 * Math.min(1, staged * loadK / 1100)); }
      M.setTruckDoors(g, open); g.userData.cargo.count = cargo; outDocked.push(docked); a.hasNext = hasNext;
    });
    const sig = this.signals;
    this.doors.in.forEach((d, i) => { const tg = dockedDoor[i]; d.open = snap ? tg : damp(d.open, tg, 3, dt); d.mesh.position.y = 2.1 + d.open * 3.9; d.mesh.scale.y = 1 - d.open * 0.8; sig.setColorAt(i, COL.set(tg ? 0x35e06a : 0xff3b2f)); });
    this.doors.out.forEach((d, i) => { const tg = outDocked[i] ? 1 : 0; d.open = snap ? tg : damp(d.open, tg, 3, dt); d.mesh.position.y = 2.1 + d.open * 3.9; d.mesh.scale.y = 1 - d.open * 0.8; sig.setColorAt(3 + i, COL.set(tg ? 0x35e06a : 0xff3b2f)); });
    sig.instanceColor.needsUpdate = true;
  }

  /* totes and parcels on the conveyors: one per order, released when its pick / pack task really ended */
  poseItems(X, st, t) {
    const Tk = X.rp.tasks, O = X.rp.orders, S = L.sorter; let n = 0;
    const maxTote = (L.mainZ + 28 + 28) / RP.BELT, tm = this.totes;
    for (let i = RP.cnt(X.pickEnd, t - maxTote), e = RP.cnt(X.pickEnd, t); i < e && n < tm.instanceMatrix.count; i++) {
      const k = X.pickByEnd[i], o = Tk.entity[k], az = pickStops(X, o).slice(-1)[0][2], pk = X.packOf(o, Tk.attempt[k]), ps = pk >= 0 && X.tShift[pk] ? X.tShift[pk].slot : o;
      const d = (t - Tk.end[k]) * RP.BELT, l1 = L.mainZ - az, tot = l1 + benchX(ps) - L.indX; if (d > tot) continue;
      if (d < l1) put(tm, n, L.indX, 1.04, az + d); else put(tm, n, L.indX + d - l1, 1.04, L.mainZ, PI / 2);
      tm.setColorAt(n++, COL.set(pk >= 0 && Tk.outcome[pk] === 1 ? 0xd94a3b : 0x2a78d6));
    }
    tm.count = n; tm.instanceMatrix.needsUpdate = true; tm.instanceColor.needsUpdate = true; this.nTotes = n;
    const pm = this.parcels, maxP = 125 / RP.SORT; n = 0;
    for (let i = RP.cnt(X.packEnd, t - maxP), e = RP.cnt(X.packEnd, t); i < e && n < pm.instanceMatrix.count; i++) {
      const k = X.packByEnd[i], o = Tk.entity[k], bx = benchX(X.tShift[k] ? X.tShift[k].slot : o), lz = L.outDoors[X.laneOf(O.ship[o])];
      let d = (t - Tk.end[k]) * RP.SORT; const a = S.x0 - bx, b = L.takeZ - S.z0, c = S.x1 - S.x0, e2 = lz - S.z0, f = L.laneX0 + 0.6 - S.x1;
      if (d < a) put(pm, n++, bx + d, 1.03, L.takeZ);
      else if ((d -= a) < b) put(pm, n++, S.x0, 1.18, L.takeZ - d, PI / 2);
      else if ((d -= b) < c) put(pm, n++, S.x0 + d, 1.18, S.z0);
      else if ((d -= c) < e2) put(pm, n++, S.x1, 1.18, S.z0 + d, PI / 2);
      else if ((d -= e2) < f) put(pm, n++, S.x1 + d, 1.15 - 0.5 * d / f, lz);
    }
    pm.count = n; pm.instanceMatrix.needsUpdate = true; this.nParcels = n;
  }

  /* queues and stock: counts come straight from the log */
  posePiles(X, st, t) {
    const q = st.q;
    stack(this.backlog, q.pick / PER_TOTE, 7.9, 0.17, -29, 6, 18, 0.62, 0.36, 0.46);
    stack(this.packBuf, q.pack, 12.3, 1.06, 20.35, 30, 2, 0.62, 0.31, 0.46);
    stack(this.sortBuf, q.sort, 30.3, 0.16, 11.2, 3, 4, 0.46, 0.29, 0.38);
    stack(this.damaged, st.damaged, -47.6, 0.22, 18.4, 5, 4, 0.6, 0.44, 0.5);
    this.recv.forEach((m, d) => { let n = RP.cnt(X.dAvail[d] || [], t) - RP.cnt(X.dRecv[d] || [], t);
      for (const tr of st.docked) if (tr.door % 3 === d) n += tr.cartons * clamp((t - tr.ds) / Math.max(0.5, tr.de - tr.ds), 0, 1);
      stack(m, n, -58.7, 0.22, L.inDoors[d] - 1.65, 9, 7, 0.62, 0.44, 0.52); });
    const np = Math.min(20, Math.ceil(q.stow / PER_BUFFER)), key = q.stow;
    if (this.bufPal.userData.k !== key) { this.bufPal.userData.k = key;
      for (let i = 0; i < np; i++) { const f = clamp((q.stow - i * PER_BUFFER) / PER_BUFFER, 0.05, 1); put(this.bufPal, i, -41.2, 0.07, -26 + i * 1.35); put(this.bufLoad, i, -41.2, 0.14 + 0.5 * f, -26 + i * 1.35, 0, 1, f, 1); }
      this.bufPal.count = this.bufLoad.count = np; this.bufPal.instanceMatrix.needsUpdate = this.bufLoad.instanceMatrix.needsUpdate = true; }
    /* racks: 1 green pallet = 10 cartons stowed this week; the last pallet grows carton by carton */
    const fr = this.fresh, sl = FC.slots.fresh, want = Math.max(0, st.stowed) / PER_PALLET, shown = Math.min(sl.length, Math.ceil(want)), part = Math.round((want - Math.floor(want)) * PER_PALLET);
    if (shown !== fr.shown || part !== fr.part) {
      if (fr.last !== undefined && fr.last < sl.length) { const s = sl[fr.last]; put(fr.load, fr.last, s.x, s.y + 0.64, s.z); }
      if (shown > 0 && part > 0 && shown <= sl.length) { const s = sl[shown - 1], f = part / PER_PALLET; put(fr.load, shown - 1, s.x, s.y + 0.14 + 0.5 * f, s.z, 0, 1, f, 1); fr.last = shown - 1; }
      fr.pal.count = fr.load.count = shown; fr.load.instanceMatrix.needsUpdate = true; fr.shown = shown; fr.part = part; }
    /* staged parcels wait in roll cages in the lane of the next truck; they are loaded in the last 30 minutes */
    const left = q.staged * (1 - this.loadK), nc = Math.min(32, Math.ceil(left / CAGE)), lane = st.nextLane, ck = lane * 100000 + Math.round(left);
    if (this.cages.userData.k !== ck) { this.cages.userData.k = ck; const z0 = L.outDoors[lane];
      for (let i = 0; i < nc; i++) { const x = L.laneX0 + 0.9 + (i % 8) * 1.12, z = z0 - 1.8 + Math.floor(i / 8) * 1.2, f = clamp((left - i * CAGE) / CAGE, 0.04, 1);
        put(this.cages, i, x, 0, z, PI / 2); put(this.cageFill, i, x, 0.2 + 0.7 * f, z, PI / 2, 1, 1.4 * f, 1); }
      this.cages.count = this.cageFill.count = nc; this.cages.instanceMatrix.needsUpdate = this.cageFill.instanceMatrix.needsUpdate = true; }
  }
  pickables() { const o = []; for (const a of this.all) if (a.g.visible) o.push(a.g); return o; }
}
FC.Crew = Crew; FC.station = station;
})();
