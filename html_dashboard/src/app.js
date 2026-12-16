/* Smart FC 3D dashboard — runs (recorded baseline + what-if lab), timeline, UI panels, charts, notifications, command palette, 2D fallback. */
(function () {
"use strict";
const D = window.FC_DATA, FC = window.FCScene, RP = window.FCReplay;
const $ = id => document.getElementById(id);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fmt = n => Math.round(n).toLocaleString("en-US");
const pct = (v, d = 2) => (v * 100).toFixed(d) + "%";
const T0 = D.meta.t0, T1 = D.meta.t1, SPAN = T1 - T0, WEEKS = Math.round(SPAN / 10080) || 1;
const SINCE = (() => { const d = new Date(D.meta.measured_from + "T00:00:00"); return `since ${d.getDate()} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getMonth()]}`; })();
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ROLE = { receive: "Receive", stow: "Stow", pick: "Pick", pack: "Pack", sort: "Sort", stage: "Stage" }, ROLES = ["receive", "stow", "pick", "pack", "sort", "stage"];
const K = D.kpi, KS = K.kpi_summary[0], TG = D.targets;
const STATUS = { good: "#0ca30c", warning: "#fab219", serious: "#ec835a", critical: "#d03b3b" };
const ICON = { good: "✔", warning: "▲", serious: "◆", critical: "✖", info: "●" };
const WAVES = ["10:00", "14:00", "18:00", "21:30"];
/* one RAG rule for station utilisation everywhere (same thresholds as dashboard/data.py STATION_RAG):
   green < util_high (90%), amber 90-97%, red > 97% */
const statusCol = u => u > (TG.util_red || 0.97) ? STATUS.critical : u > TG.util_high ? STATUS.warning : STATUS.good;
const hhmm = t => { const m = ((Math.round(t) % 1440) + 1440) % 1440; return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); };
const hms = t => { const s = Math.floor((((t % 1440) + 1440) % 1440) * 60); return String(Math.floor(s / 3600)).padStart(2, "0") + ":" + String(Math.floor(s / 60) % 60).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); };
const isoDay = (iso, add) => new Date(new Date(iso + "T00:00:00").getTime() + add * 864e5);
function dateOf(t) { return new Date(primary().start.getTime() + t * 60000); }
function dayLabel(t) { const d = dateOf(t); return `${DAYS[d.getDay()]} ${String(d.getDate()).padStart(2, "0")} ${MON[d.getMonth()]}`; }

/* ------------------------------------------------------------------ runs: every number on screen comes from one of these */
function finishRun(r) {
  r.start = new Date(r.startIso + "T00:00:00"); const X = r.X, ev = [];
  for (const o of X.outbound) if (o.t > X.t0 && o.t <= X.t1) ev.push({ t: o.t, level: o.missed ? "critical" : "good", quiet: !o.missed,
    html: o.missed ? `<b>${hhmm(o.t)} carrier left</b> with ${fmt(o.pkgs)} parcels — <b>${fmt(o.missed)} of ${fmt(o.promised)} promised orders missed it</b>.` : `<b>${hhmm(o.t)} carrier left</b> with ${fmt(o.pkgs)} parcels — every promised order made it.` });
  for (const x of X.inbound) if (x.ds === x.ds && x.ds > X.t0 && x.ds <= X.t1) ev.push({ t: x.ds, level: "info", silent: true, html: `Supplier truck #${x.id} docked at IN ${x.door % 3 + 1} (${fmt(x.cartons)} cartons).` });
  const seen = new Map(); for (const l of X.wShifts) for (const s of l) { const k = s.shift + "|" + s.s; seen.set(k, (seen.get(k) || 0) + 1); }
  for (const [k, n] of seen) { const [name, s] = k.split("|"); if (+s > X.t0 && +s <= X.t1) ev.push({ t: +s, level: "info", quiet: true, html: `Shift ${name} starts (${hhmm(+s)}): ${n} people clock in.` }); }
  let prev = RP.cnt(X.q[0], X.t0) - RP.cnt(X.s[0], X.t0);
  for (let t = X.t0 + 5; t <= X.t1; t += 5) { const q = RP.cnt(X.q[0], t) - RP.cnt(X.s[0], t); for (const th of [600, 1000, 2000, 5000]) if (prev < th && q >= th) ev.push({ t, level: th >= 1000 ? "critical" : "warning", html: `Pick backlog passed <b>${fmt(th)}</b> orders.` }); prev = q; }
  r.events = ev.sort((a, b) => a.t - b.t); r.evT = Float64Array.from(r.events, e => e.t);
  r.peak = r.kpi.hourly.reduce((a, b) => b.open > a.open ? b : a, r.kpi.hourly[0]);
  return r;
}
function recordedRun() {
  const X = RP.index(RP.decode(D.replay, window.fflate.unzlibSync), D.meta.cutoffs), util = {};
  for (const r of K.labor_utilization) if (r.shift === "ALL") util[r.role] = r.utilization;
  const day = iso => Math.round((isoDay(iso, 0) - isoDay(D.meta.start_date, 0)) / 864e5);
  const pri = {}; for (const r of K.priority_service || []) pri[r.order_priority] = r;
  return finishRun({ id: "rec", kind: "recorded", label: `Recorded baseline (${WEEKS} weeks) · Python run, seed ${D.meta.seed}`, short: "Recorded baseline", startIso: D.meta.start_date, X,
    kpi: { summary: KS, util, hourly: D.hourly, cost: KS.labor_cost_aed, costPer: KS.labor_cost_per_order_aed, priority: pri, weeks: WEEKS,
      daily: K.daily_service.map(r => ({ t: day(r.order_date) * 1440 + 360, orders: r.orders, on_time_rate: r.on_time_rate, late_orders: r.late_orders })),
      waves: K.cutoff_performance.map(r => ({ wave: r.promised_wave, on_time_rate: r.on_time_rate, late_orders: r.late_orders })) } });
}
function labRun(id, label, world, cfg, msg) {
  const X = RP.index(msg.replay, cfg.cutoffs_min), k = msg.kpis, util = {}; for (const r in k.utilisation) util[r] = k.utilisation[r].utilization;
  return finishRun({ id, kind: "lab", label, short: label, startIso: world.start_date, X, cfg,
    kpi: { summary: k.summary, util, hourly: RP.hourly(X), cost: k.summary.labor_cost_with_premium_aed, costPer: k.summary.labor_cost_with_premium_aed / k.summary.orders,
      priority: k.priority || {}, weeks: Math.round((X.t1 - X.t0) / 10080) || 1,
      daily: k.daily.slice().sort((a, b) => a.day - b.day).map(d => ({ t: d.day * 1440 + 360, orders: d.orders, on_time_rate: d.on_time_rate, late_orders: d.late_orders })),
      waves: k.waves.slice().sort((a, b) => a.wave - b.wave).map(w => ({ wave: hhmm(w.wave), on_time_rate: w.on_time_rate, late_orders: w.late_orders })) } });
}

/* ------------------------------------------------------------------ app state */
const params = new URLSearchParams(location.search);
const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
const st = { t: T0 + 356, playing: !reduce && !params.has("paused"), speed: 1, motion: !reduce, quality: "high", snap: true,
  theme: (window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches) ? "light" : "dark", mode: "3d", fps: 0, selected: null, runs: [], pair: null, cmpView: null };
if (params.get("t")) st.t = T0 + clamp(+params.get("t"), 0, SPAN);
if (params.get("theme")) st.theme = params.get("theme");
if (params.get("speed")) st.speed = +params.get("speed");
if (params.has("lq")) st.quality = "low";
document.documentElement.dataset.theme = st.theme;
let REC = null; const primary = () => st.runs[0];
const lab = { world: null, sel: { A: null, B: null }, custom: {}, result: null, busy: false, worker: undefined, job: 0 };
window.__fc = { st, D, lab, RP };

/* ------------------------------------------------------------------ Streamlit bridge (two-way)
   When the page is served as a Streamlit component (declare_component adds ?streamlitUrl=...), it talks to the app:
   OUT: clicking a station / person / truck, pausing, or releasing the timeline sends {event, kind, id, t, state} to Python.
   IN : Python sends args.cmd = {nonce, t, view, overlay, speed, play, select} and args.height; a new nonce is applied once. */
const IN_ST = params.has("streamlitUrl") || params.has("st");
let stNonce = null, stOut = 0, stPending = null;
const stPost = msg => { try { window.parent.postMessage(Object.assign({ isStreamlitMessage: true }, msg), "*"); } catch (e) { /* not embedded */ } };
function stState() {
  const S = window.__fc.S; if (!S) return null; const a = S.a;
  const roles = ["receive", "stow", "pick", "pack", "sort", "stage"], q = {}, on = {}, busy = {}, rate = {};
  for (const r of roles) { q[r] = a.q[r] || 0; on[r] = a.on[r] || 0; busy[r] = a.busy[r] || 0; rate[r] = a.rate[r] || 0; }
  return { q, on, busy, rate, open: a.q.open, staged: a.q.staged, late_open: a.lateOpen, on_time_so_far: a.onTimeSoFar,
    next_truck: a.next ? { t: a.next.t, promised: a.next.promised, missed: a.next.missed } : null, run: primary() ? primary().short : "" };
}
function stEmit(event, p) {
  if (!IN_ST || !window.__fc.ready) return;
  const ref = p && p.ref, id = p ? (p.kind === "zone" ? p.id : p.kind === "worker" || p.kind === "forklift" ? (ref && ref.role) : p.kind === "outTruck" ? "ship" : p.kind === "inTruck" ? "receive" : p.id || p.kind) : null;
  stPost({ type: "streamlit:setComponentValue", dataType: "json",
    value: { event, n: ++stOut, kind: p ? p.kind : null, id, worker: ref && ref.w >= 0 && primary() ? primary().X.rp.workers[ref.w].id : null,
             t: st.t, t0: T0, state: stState() } });
}
function stApply(cmd) {
  if (!cmd || cmd.nonce === undefined || cmd.nonce === stNonce) return;
  if (!window.__fc.ready) { stPending = cmd; return; }
  stNonce = cmd.nonce;
  if (cmd.t !== undefined && cmd.t !== null) seek(+cmd.t, { pause: cmd.play === false });
  if (cmd.speed) setSpeed(cmd.speed);
  if (cmd.overlay) setOverlay(cmd.overlay);
  if (cmd.view) setView(cmd.view);
  if (cmd.play === true) setPlay(true); else if (cmd.play === false) setPlay(false);
  if (cmd.select) { const z = { kind: "zone", id: cmd.select }; st.selected = z; FC.highlight && FC.highlight(cmd.select);
    setTimeout(() => { renderInspector(z, window.__fc.S); stEmit("select", z); }, 350); }   // after a frame, so the state is at the new time
}
if (IN_ST) {
  window.addEventListener("message", e => {
    const d = e.data; if (!d || d.type !== "streamlit:render") return;
    const args = d.args || {}; if (args.height) stPost({ type: "streamlit:setFrameHeight", height: args.height });
    if (args.compact && !document.body.classList.contains("st-compact")) {   // Control Room: Streamlit shows the details, give the 3D the space
      document.body.classList.add("st-compact");
      const fold = () => { if (!window.__fc.ready) return setTimeout(fold, 300); collapsePanel("left", true); collapsePanel("right", true); FC.resize && FC.resize(); };
      fold(); }
    stApply(args.cmd);
  });
  stPost({ type: "streamlit:componentReady", apiVersion: 1 });
  document.body.classList.add("in-streamlit");
  setTimeout(() => { $("tlRange").addEventListener("change", () => stEmit("seek")); }, 0);
}
window.__fc.stEmit = stEmit; window.__fc.stApply = stApply;

/* ------------------------------------------------------------------ boot */
async function boot() {
  const bar = $("ldBar"), stepEl = $("ldStep");
  const progress = (p, txt) => { bar.style.width = p + "%"; stepEl.textContent = txt; };
  const tick = () => new Promise(r => requestAnimationFrame(r));
  progress(3, "Unpacking the task log…"); await tick();
  REC = recordedRun(); st.runs = [REC]; window.__fc.rec = REC;
  try { new Function($("simcoreSrc").textContent)(); } catch (e) { console.warn("simulation engine failed to load", e); }
  const webgl = (() => { try { const c = document.createElement("canvas"); return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl"))); } catch (e) { return false; } })();
  buildStaticUI();
  if (!webgl || params.has("2d") || !window.THREE) { st.mode = "2d"; progress(60, "WebGL not available — using the 2D floor plan"); start2D(); }
  else {
    try { await FC.init($("scene"), (p, txt) => progress(6 + p * 0.94, txt)); }
    catch (e) { console.error(e); st.mode = "2d"; start2D(); }
  }
  if (st.mode === "3d") { FC.resize(); syncInsets(); FC.view(params.get("view") || "overview", true); FC.setQuality(st.quality); wire3D(); if (params.get("cam")) FC.setCam(...params.get("cam").split(",").map(Number)); }
  applyRun(); buildLab();
  progress(100, "Ready");
  setTimeout(() => $("loader").classList.add("done"), 250);
  setPlay(st.playing); updateMotionUI(); $("selSpeed").value = String(st.speed);
  last = performance.now(); requestAnimationFrame(frame);
  window.__fc.ready = true;
  if (IN_ST) { if (stPending) { const c = stPending; stPending = null; stApply(c); } stEmit("ready"); }
  if (params.get("lab")) { $("labWorld").value = params.get("lab"); onWorld(); runLab().then(() => { if (params.get("watch") !== "0") watchLab(params.get("watch") || "split"); }); }
}

/* ------------------------------------------------------------------ main loop */
let last = 0, frames = 0, fpsT = 0, uiT = 0, prevT = st.t; const perf = { upd: [], ren: [], n: 0 };
function frame(now) {
  const rawDt = (now - last) / 1000, dt = Math.min(0.1, rawDt); last = now;
  if (document.hidden) { requestAnimationFrame(frame); return; }
  if (st.playing) { st.t += st.speed * dt; if (st.t >= T1 - 1) { st.t = T1 - 1; setPlay(false); toast("info", "End of the simulated week. Drag the timeline or press ⏮ to replay."); } }
  const S = stateAt(st.t);
  scanEvents(prevT, st.t); prevT = st.t;
  if (st.mode === "3d") { const a0 = performance.now(); FC.update(S, dt); FC.tickGlow(dt); const a1 = performance.now(); FC.render(); const a2 = performance.now(); placeLabels(S);
    perf.upd.push(a1 - a0); perf.ren.push(a2 - a1); if (perf.upd.length > 30) { perf.upd.shift(); perf.ren.shift(); } perf.n++;
    // rolling median of the last 30 frames, so one-off work (building a run's people the first time) does not hide the steady cost
    if (perf.n % 5 === 0) { const med = a => { const b = a.slice().sort((x, y) => x - y); return b[b.length >> 1]; };
      window.__fc.overlay = overlay; window.__fc.perf = { updateMs: med(perf.upd), renderMs: med(perf.ren), maxUpdateMs: Math.max(...perf.upd), frames: perf.n, calls: FC.R.info.render.calls, tris: FC.R.info.render.triangles }; } }
  else draw2D(S);
  uiT += dt; if (uiT > 0.08 || st.snap) { uiT = 0; updateUI(S); if (st.mode === "3d" && FC.setOverlay) FC.setOverlay(overlayColours(primary(), S.a, S.t)); }
  tweenCards(dt); st.snap = false;
  frames++; fpsT += rawDt; if (fpsT >= 1) { st.fps = frames / fpsT; frames = 0; fpsT = 0; window.__fc.fps = st.fps; $("fpsBox").textContent = `${st.fps.toFixed(0)} fps · ${st.mode.toUpperCase()} · ${st.quality === "high" ? "HQ" : "LQ"}`; }
  requestAnimationFrame(frame);
}
function stateAt(t) {
  const states = st.runs.map(r => RP.state(r.X, t)), a = states[0];
  const S = { t, playing: st.playing, speed: st.speed, motion: st.motion, snap: st.snap, runs: st.runs, states, a, clock: `${dayLabel(t)}  ${hhmm(t)}` };
  S.led = { clock: S.clock, open: a.q.open, pick: a.q.pick, staged: a.q.staged, late: a.lateOpen, dayFrac: ((t % 1440) + 1440) % 1440 / 1440,
    line: a.next ? `Next carrier ${hhmm(a.next.t)} · ${fmt(a.q.staged)} staged · ${a.busy.pick}/${a.on.pick} pickers busy` : "Week complete",
    key: `${a.q.open}|${a.q.pick}|${a.q.staged}|${a.lateOpen}|${hhmm(t)}|${a.busy.pick}|${primary().id}` };
  window.__fc.S = S;
  return S;
}

/* ------------------------------------------------------------------ heat-map overlays (5 modes, all from the run's task log)
   Thresholds are the same RAG rules used everywhere (dashboard/data.py STATION_RAG / QUEUE_RAG):
   utilisation green <= 90% < amber <= 97% < red · queue: minutes needed to clear it green < 30 <= amber < 120 <= red */
const OVL = {
  util: { name: "Worker utilisation", how: "people on a task ÷ people on shift, right now", leg: ["≤ 90% busy", "90–97%", "> 97%"] },
  capacity: { name: "Processing capacity", how: "work finished in the last hour ÷ what the people on shift could finish", leg: ["≤ 90% of capacity used", "90–97%", "> 97% (no headroom)"] },
  queue: { name: "Queue congestion", how: "minutes the people on shift need to clear the current queue", leg: ["< 30 min", "30–120 min", "≥ 120 min (or nobody on shift)"] },
  backlog: { name: "Backlog growth", how: "queue now vs one hour ago", leg: ["shrinking / flat", "growing", "growing > 50 / h"] },
  risk: { name: "Dispatch risk", how: "time to clear each outbound queue vs time left to the next truck; lanes: orders that will miss the next truck", leg: ["fine", "tight (> 70% of the time left)", "won't make it"] },
};
const ZONE_ROLE = { receive: "receive", stow: "stow", storage: "stow", pick: "pick", pack: "pack", sort: "sort", ship: "stage" };
const RAGC = [STATUS.good, STATUS.warning, STATUS.critical];
let overlay = "none";
function touchMin(role) { const r = (K.stage_times || []).find(x => x.stage === role); return r ? r.avg_touch_min : 1; }
function overlayColours(run, a, t) {
  if (overlay === "none") return null;
  const X = run.X, out = {}, prev = RP.state(X, Math.max(X.t0, t - 60)), nx = a.next, left = nx ? nx.t - t : Infinity;
  for (const [zone, r] of Object.entries(ZONE_ROLE)) {
    const on = a.on[r] || 0, busy = a.busy[r] || 0, q = a.q[r] || 0, cap = on * 60 / touchMin(r), clear = on ? q / (on / touchMin(r)) : (q ? Infinity : 0);
    let lvl = 0;
    if (overlay === "util") { const u = on ? busy / on : 0; lvl = u > (TG.util_red || 0.97) ? 2 : u > TG.util_high ? 1 : 0; if (!on) continue; }
    else if (overlay === "capacity") { const u = cap ? (a.rate[r] || 0) / cap : 0; if (!on) continue; lvl = u > (TG.util_red || 0.97) ? 2 : u > TG.util_high ? 1 : 0; }
    else if (overlay === "queue") lvl = clear >= 120 ? 2 : clear >= 30 ? 1 : 0;
    else if (overlay === "backlog") { const d = q - (prev.q[r] || 0); lvl = d > 50 ? 2 : d > 0 ? 1 : 0; }
    else if (overlay === "risk") { if (!["pick", "pack", "sort", "stage"].includes(r)) continue;
      if (zone === "ship") lvl = nx && nx.missed ? 2 : (left < 60 && (a.q.stage || 0) > 0) ? 1 : 0;
      else lvl = clear > left ? 2 : clear > 0.7 * left ? 1 : 0; }
    out[zone] = RAGC[lvl];
  }
  return out;
}
function setOverlay(v) {
  overlay = v; window.__fc.overlay = v; $("selOverlay").value = v; const box = $("ovLegend");
  if (v === "none") { box.hidden = true; FC.setOverlay && FC.setOverlay(null); return; }
  const o = OVL[v]; box.hidden = false;
  box.innerHTML = `<div style="width:100%"><b>Overlay: ${o.name}</b><div class="muted" style="font-size:11px">${o.how}</div>`
    + o.leg.map((l, i) => `<span style="display:inline-flex;align-items:center;gap:4px;margin-right:8px"><span class="sw" style="background:${RAGC[i]}"></span>${l}</span>`).join("") + `</div>`;
}

/* ------------------------------------------------------------------ static UI (cards, legend, cameras) */
const nowCards = [
  { id: "open", l: "Open orders", s: "placed, not yet sorted" }, { id: "pick", l: "Waiting to pick", s: "" },
  { id: "staged", l: "In truck lanes", s: "staged, waiting for its truck" }, { id: "next", l: "Next carrier", s: "" },
  { id: "crew", l: "On shift now", s: "" }, { id: "late", l: "Late right now", s: "missed their truck" },
  { id: "ontime", l: "On-time so far", s: "" }, { id: "dock", l: "Trucks unloading", s: "" },
];
const tw = {};   // smooth number tweening for live cards
function buildStaticUI() {
  $("nowCards").innerHTML = nowCards.map(c => `<div class="kc" id="nc-${c.id}"><div class="l">${c.l}</div><div class="v">–</div><div class="s">${c.s}</div></div>`).join("");
  const sw = (bg, txt) => `<div class="lg"><span class="sw" style="background:${bg}"></span>${txt}</div>`;
  $("legendBox").innerHTML = sw("#2a78d6", "Blue tote on the belt = 1 order just picked (red = wrong item, goes back)") + sw("#c9a878", "Parcel on the belt = 1 packed order")
    + sw("#d94a3b", "Red tote wall = orders waiting to be picked · 1 tote = 10 orders") + sw("#aab1ba", "Roll cage at the dock = up to 50 staged orders")
    + sw("#9ce0b4", `Green pallet = stowed ${SINCE} · 1 pallet = ${FC.PER_PALLET || 10} cartons`) + sw("#bdbdbd", "Other pallets = existing stock (illustrative)")
    + `<div class="lg" style="flex-wrap:wrap;gap:4px 10px"><span>Vests:</span><span style="color:#eb6834">● pick</span><span style="color:#1baf7a">● pack</span><span style="color:#9085e9">● sort</span><span style="color:#3987e5">● receive</span><span style="color:#e8c547">● stage</span><span style="color:#f2c200">● forklift</span></div>`
    + `<div id="ovLegend" class="lg" hidden></div>`
    + `<div class="lg muted" style="font-size:11px">Every person, forklift, tote and parcel follows the task log: who did which task, from when to when. Slow the playback down to watch single tasks.</div>`;
  $("tlRange").max = SPAN;
  const cams = $("camBtns");
  if (FC && FC.VIEWS) cams.innerHTML = Object.entries(FC.VIEWS).map(([k, v], i) => `<button class="ic" data-view="${k}">${i + 1} · ${v.label}</button>`).join("") + `<button class="ic" data-view="tour">▶ Guided tour</button>`;
  cams.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; setView(b.dataset.view); });
  wireControls();
}
/* everything that depends on which run is shown */
function applyRun() {
  const r = primary(), s = r.kpi.summary, rec = r.kind === "recorded";
  const weekCards = [
    { l: "On-time dispatch", v: pct(s.on_time_rate), s: `target ≥ ${pct(TG.on_time_rate, 0)}`, st: s.on_time_rate >= TG.on_time_rate ? "good" : "critical" },
    { l: "Late orders", v: fmt(s.late_orders), s: `of ${fmt(s.orders)} orders`, st: s.late_orders > 0 ? "critical" : "good" },
    { l: "Pick utilisation", v: pct(r.kpi.util.pick, 1), s: "busy share of shift", st: r.kpi.util.pick > 0.97 ? "critical" : r.kpi.util.pick > TG.util_high ? "warning" : "good", over: true },
    { l: "Express on time", v: r.kpi.priority.express ? pct(r.kpi.priority.express.on_time_rate) : "—",
      s: r.kpi.priority.standard ? `standard ${pct(r.kpi.priority.standard.on_time_rate)}` : "", st: r.kpi.priority.express ? (r.kpi.priority.express.on_time_rate >= TG.on_time_rate ? "good" : "critical") : null },
    { l: "Click-to-ship", v: s.avg_click_to_ship_h.toFixed(2) + " h", s: `P90 ${s.p90_click_to_ship_h.toFixed(1)} h` },
    rec ? { l: "Pick accuracy", v: pct(s.pick_accuracy), s: `target ≥ ${pct(TG.pick_accuracy, 1)}`, st: s.pick_accuracy >= TG.pick_accuracy ? "good" : "warning" }
        : { l: "Labour cost", v: "AED " + fmt(r.kpi.cost / r.kpi.weeks), s: "per week, incl. night premium" },
    { l: "Labour / order", v: "AED " + r.kpi.costPer.toFixed(2), s: `AED ${fmt(r.kpi.cost / r.kpi.weeks)} / week*` },
  ];
  $("weekCards").innerHTML = weekCards.map(c => `<div class="kc" style="--edge:${c.st ? STATUS[c.st] : "transparent"}"><div class="l">${c.l}</div><div class="v">${c.v}</div>
    <div class="s">${c.st ? `<span class="st" style="color:${STATUS[c.st]}">${ICON[c.st]} ${c.st === "good" ? "On target" : c.st === "warning" ? "Watch" : c.over ? "Over limit" : "Below target"}</span> · ` : ""}${c.s}</div></div>`).join("")
    + `<div class="s muted" style="grid-column:span 2;font-size:10.5px">${dayLabel(T0)} → ${dayLabel(T1 - 1)}. *AED ${D.meta.rate_aed}/paid hour, illustrative.</div>`;
  $("weekTag").textContent = rec ? "calculated · SQL" : "simulated · browser"; $("weekTag").className = "tag " + (rec ? "calc" : "sim");
  $("runChip").innerHTML = st.pair ? `<span class="dot lab"></span><span class="rc-t">Lab: ${st.runs.length === 2 ? "A vs B" : r.short}</span>` : `<span class="dot"></span><span class="rc-t">Recorded baseline</span>`;
  $("weekHead").textContent = r.kpi.weeks > 1 ? `Whole run · ${r.kpi.weeks} weeks` : "Whole week";
  $("runChip").title = st.pair ? "Showing a what-if run simulated in your browser. Click to open the lab." : "Showing the recorded Python run (exact task log). Click to open the what-if lab.";
  const days = $("tlDays"); days.innerHTML = "";
  for (let d = 0; d < SPAN / 1440; d++) { const el = document.createElement("span"); el.style.left = (d * 1440 / SPAN * 100) + "%"; el.textContent = innerWidth < 760 ? dayLabel(T0 + d * 1440).slice(0, 3) : dayLabel(T0 + d * 1440); days.appendChild(el); }
  $("tlMarks").innerHTML = r.X.outbound.filter(o => o.t > T0 && o.t <= T1).map(o => `<i class="${o.missed ? "bad" : ""}" style="left:${(o.t - T0) / SPAN * 100}%" title="${dayLabel(o.t)} ${hhmm(o.t)} carrier · ${fmt(o.pkgs)} pkgs${o.missed ? ` · ${fmt(o.missed)} missed it` : ""}"></i>`).join("");
  drawSpark(); renderCmp(); st.snap = true; prevT = st.t; lastStoryKey = "";
  st.selected = null; if (st.mode === "3d") { FC.highlight(null); FC.CAM.follow = null; } renderInspector(null);
  if (chart && !$("charts").hidden) renderChart();
}
function drawSpark() {
  const c = $("tlSpark"), r = c.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
  c.width = Math.max(10, r.width * dpr); c.height = Math.max(10, r.height * dpr); const g = c.getContext("2d"); g.scale(dpr, dpr);
  const w = r.width, h = r.height, list = st.pair && st.runs.length === 2 ? st.pair : [primary()], mx = Math.max(1, ...list.map(x => x.peak.open));
  const css = getComputedStyle(document.documentElement), cols = [css.getPropertyValue("--accent").trim(), css.getPropertyValue("--s2").trim()];
  list.forEach((run, j) => { const H = run.kpi.hourly;
    if (!j) { g.beginPath(); g.moveTo(0, h); H.forEach((x, i) => g.lineTo(i / (H.length - 1) * w, h - x.open / mx * (h - 4))); g.lineTo(w, h); g.closePath(); g.fillStyle = cols[0] + "33"; g.fill(); }
    g.beginPath(); H.forEach((x, i) => { const X = i / (H.length - 1) * w, Y = h - x.open / mx * (h - 4); i ? g.lineTo(X, Y) : g.moveTo(X, Y); }); g.strokeStyle = cols[j]; g.lineWidth = 1.5; g.stroke(); });
}

/* ------------------------------------------------------------------ controls */
function syncInsets() {
  if (st.mode !== "3d") return;
  const w = innerWidth; if (w <= 760) { FC.setInsets(0, 0); return; }
  const l = $("left").classList.contains("collapsed") ? 30 : $("left").getBoundingClientRect().right;
  const r = $("right").classList.contains("collapsed") ? 30 : w - $("right").getBoundingClientRect().left;
  FC.setInsets(l, r);
}
function setPlay(p) { if (st.playing && !p) stEmit("pause"); st.playing = p; const b = $("btnPlay"); b.textContent = p ? "❚❚" : "▶"; b.setAttribute("aria-label", p ? "Pause" : "Play"); }
function seek(t, opts = {}) { st.t = clamp(t, T0, T1 - 1); prevT = st.t; st.snap = true; if (opts.pause) setPlay(false); }
function setSpeed(v) { st.speed = +v; $("selSpeed").value = String(v); }
function setView(v) {
  if (st.mode !== "3d") return;
  document.querySelectorAll("#camBtns button").forEach(b => b.classList.toggle("on", b.dataset.view === v));
  if (v === "tour") { if (!st.motion) { toast("info", "Turn motion on to use the guided tour."); return; } FC.startTour(); } else FC.view(v);
}
function collapsePanel(id, on) { const p = $(id), b = p.querySelector(".collapse"); if (p.classList.contains("collapsed") !== on) b.click(); }
function updateMotionUI() { $("btnMotion").classList.toggle("on", st.motion); $("btnMotion").setAttribute("aria-pressed", st.motion); document.body.classList.toggle("nomotion", !st.motion); }
function closeDrawers(except) { for (const id of ["charts", "lab"]) if (id !== except) { $(id).hidden = true; } $("btnCharts").classList.toggle("on", !$("charts").hidden); $("btnLab").classList.toggle("on", !$("lab").hidden); }
function toggleLab(force) { const el = $("lab"), show = force === undefined ? el.hidden : force; closeDrawers("lab"); el.hidden = !show; $("btnLab").classList.toggle("on", show); }
function wireControls() {
  $("btnPlay").onclick = () => setPlay(!st.playing);
  $("btnBack").onclick = () => seek(Math.floor((st.t - T0) / 60 - 1e-6) * 60 + T0);
  $("btnFwd").onclick = () => seek(Math.floor((st.t - T0) / 60 + 1) * 60 + T0);
  $("selSpeed").onchange = e => { st.speed = +e.target.value; };
  $("selOverlay").onchange = e => setOverlay(e.target.value);
  $("tlRange").addEventListener("input", e => { seek(T0 + +e.target.value); });
  $("btnTheme").onclick = () => { st.theme = st.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = st.theme; drawSpark(); renderChart(); };
  $("btnMotion").onclick = () => { st.motion = !st.motion; updateMotionUI(); if (!st.motion && st.mode === "3d") FC.stopAuto(); };
  $("btnQuality").onclick = () => { st.quality = st.quality === "high" ? "low" : "high"; $("btnQuality").textContent = st.quality === "high" ? "HQ" : "LQ"; if (st.mode === "3d") FC.setQuality(st.quality); $("fpsBox").hidden = false; };
  $("btnFull").onclick = () => { if (!document.fullscreenElement) document.documentElement.requestFullscreen && document.documentElement.requestFullscreen().catch(() => {}); else document.exitFullscreen(); };
  $("btnCharts").onclick = () => toggleCharts();
  $("btnLab").onclick = () => toggleLab(); $("runChip").onclick = () => toggleLab(true); $("labClose").onclick = () => toggleLab(false);
  $("chClose").onclick = () => toggleCharts(false);
  $("chFull").onclick = () => { $("charts").classList.toggle("full"); setTimeout(() => chart && chart.resize(), 50); };
  $("chTabs").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; chartTab = b.dataset.tab; document.querySelectorAll("#chTabs button").forEach(x => x.classList.toggle("on", x === b)); renderChart(); });
  $("btnBell").onclick = () => { const n = $("notif"); n.hidden = !n.hidden; if (!n.hidden) { unread = 0; $("bellCount").hidden = true; renderNotifs(); } };
  $("nfClose").onclick = () => { $("notif").hidden = true; };
  $("nfClear").onclick = () => { notes.length = 0; renderNotifs(); };
  $("btnCmd").onclick = () => openCmd();
  document.querySelectorAll(".collapse").forEach(b => b.onclick = () => { const p = $(b.dataset.target); p.classList.toggle("collapsed"); b.textContent = p.classList.contains("collapsed") ? (b.dataset.target === "left" ? "›" : "‹") : (b.dataset.target === "left" ? "‹" : "›"); setTimeout(syncInsets, 480); });
  $("mobileTabs").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; const k = b.dataset.sheet; const on = !b.classList.contains("on");
    document.querySelectorAll("#mobileTabs button").forEach(x => x.classList.remove("on")); ["left", "right"].forEach(id => $(id).classList.remove("sheet")); toggleCharts(false); toggleLab(false);
    if (on) { b.classList.add("on"); if (k === "charts") toggleCharts(true); else if (k === "lab") toggleLab(true); else $(k).classList.add("sheet"); } });
  window.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openCmd(); return; }
    if (!$("cmd").hidden) return;
    if ($("game") && !$("game").hidden) return;          // the game panel has its own keys (Esc closes it)
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    const k = e.key.toLowerCase();
    if (e.key === " ") { e.preventDefault(); setPlay(!st.playing); }
    else if (e.key === "ArrowRight") $("btnFwd").click(); else if (e.key === "ArrowLeft") $("btnBack").click();
    else if (/^[1-6]$/.test(e.key)) setView(Object.keys(FC.VIEWS || {})[+e.key - 1]);
    else if (k === "t") setView("tour"); else if (k === "a") toggleCharts(); else if (k === "l") toggleLab();
    else if (k === "f") $("fpsBox").hidden = !$("fpsBox").hidden;
    else if (k === "o") { const o = $("selOverlay"); o.selectedIndex = (o.selectedIndex + 1) % o.options.length; setOverlay(o.value); }
    else if (e.key === "Escape") { $("charts").hidden = true; $("notif").hidden = true; $("lab").hidden = true; closeDrawers(); }
  });
  let rz; window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { if (st.pair && st.cmpView === "split" && innerWidth < 760) setCmpView("B"); if (st.mode === "3d") { FC.resize(); syncInsets(); } applyRunLight(); chart && chart.resize(); if (st.mode === "2d") size2D(); }, 120); });
  window.addEventListener("pagehide", () => { if (st.mode === "3d") FC.dispose(); chart && chart.dispose(); if (lab.worker) lab.worker.terminate(); });
}
function applyRunLight() { drawSpark(); renderCmp(); }
function wire3D() {
  FC.onHover = e => {
    const tip = $("tip"), keep = st.selected && st.selected.kind === "zone" ? st.selected.id : null;
    if (!e) { tip.style.display = "none"; FC.highlight(keep); return; }
    const p = FC.pick(e.clientX, e.clientY);
    if (!p) { tip.style.display = "none"; $("scene").style.cursor = "grab"; FC.highlight(keep); return; }
    $("scene").style.cursor = "pointer"; tip.innerHTML = tipText(p); tip.style.display = "block";
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = (e.clientY + 14) + "px";
    if (p.kind === "zone") FC.highlight(p.id);
  };
  FC.onClick = e => { const p = FC.pick(e.clientX, e.clientY); select(p); };
  FC.onTourEnd = () => document.querySelectorAll("#camBtns button").forEach(b => b.classList.remove("on"));
}

/* ------------------------------------------------------------------ live UI updates */
function setCard(id, val, sub, edge) {
  const el = $("nc-" + id); if (!el) return;
  if (typeof val === "number") { tw[id] = tw[id] || { cur: val, tgt: val, el: el.querySelector(".v") }; tw[id].tgt = val; }
  else el.querySelector(".v").textContent = val;
  if (sub !== undefined) el.querySelector(".s").textContent = sub;
  el.style.setProperty("--edge", edge || "transparent");
}
function tweenCards(dt) {
  for (const id in tw) { const o = tw[id]; o.cur = st.motion && !st.snap ? o.cur + (o.tgt - o.cur) * (1 - Math.exp(-8 * dt)) : o.tgt; if (Math.abs(o.tgt - o.cur) < 0.5) o.cur = o.tgt; o.el.textContent = fmt(o.cur); }
}
let lastStoryKey = "";
const shiftsOn = (X, t) => { const s = new Set(); for (const l of X.wShifts) for (const x of l) if (x.s <= t && t < x.e) s.add(x.shift); return [...s].sort(); };
function updateUI(S) {
  const t = S.t, a = S.a, q = a.q, X = primary().X;
  $("clkDay").textContent = dayLabel(t); $("clkTime").textContent = st.speed < 0.4 ? hms(t) : hhmm(t);
  const on = shiftsOn(X, t);
  $("clkShift").textContent = on.length ? `Shift ${on.join("+")}` : "No shift (night)";
  $("tlRange").value = t - T0; $("tlHead").style.left = ((t - T0) / SPAN * 100) + "%";
  setCard("open", q.open, undefined, q.open > 1000 ? STATUS.critical : q.open > 600 ? STATUS.warning : "transparent");
  setCard("pick", q.pick, `${a.busy.pick} of ${a.on.pick} pickers busy`, q.pick > 1000 ? STATUS.critical : q.pick > 600 ? STATUS.warning : "transparent");
  setCard("staged", q.staged);
  if (a.next) { const mins = a.next.t - t; setCard("next", hhmm(a.next.t), `in ${Math.floor(mins / 60)}h ${String(Math.floor(mins % 60)).padStart(2, "0")}m · ${fmt(a.next.promised)} promised`, a.next.missed ? STATUS.critical : STATUS.good); }
  else setCard("next", "—", "week complete");
  const crew = ROLES.reduce((s, r) => s + a.on[r], 0);
  setCard("crew", crew, crew ? `pick ${a.on.pick} · pack ${a.on.pack} · stow ${a.on.stow}` : "night: nobody working", crew ? "transparent" : STATUS.warning);
  setCard("late", a.lateOpen, a.lateOpen ? "missed their truck, still here" : "nothing late in the building", a.lateOpen ? STATUS.critical : STATUS.good);
  setCard("ontime", a.onTimeSoFar === null ? "—" : pct(a.onTimeSoFar, 1), a.due ? `${fmt(a.lateDue)} late of ${fmt(a.due)} due so far` : "no truck due yet", a.onTimeSoFar === null ? "transparent" : a.onTimeSoFar >= TG.on_time_rate ? STATUS.good : STATUS.critical);
  setCard("dock", a.docked.length, `${a.waiting.length} waiting in yard · ${fmt(q.receive)} cartons to receive`);
  const sk = `${Math.round(q.open / 10)}|${hhmm(t).slice(0, 4)}|${on.join()}|${primary().id}|${a.jam ? 1 : 0}|${ROLES.reduce((s, r) => s + (a.brk[r] || 0), 0)}`;
  if (sk !== lastStoryKey) { lastStoryKey = sk; $("storyBox").innerHTML = story(S); }
  if (st.selected) renderInspector(st.selected, S);
  if (st.pair) updateCmp(S);
  if (chart && (chartTab === "backlog" || chartTab === "lab") && !$("charts").hidden) updateCursor();
}
function story(S) {
  const a = S.a, q = a.q, lines = [];
  lines.push(`<b>${dayLabel(S.t)}, ${hhmm(S.t)}.</b> ${fmt(q.open)} orders are open and <b>${fmt(q.pick)}</b> of them are waiting at picking (${q.open ? Math.round(q.pick / q.open * 100) : 0}%).`);
  const crew = ROLES.reduce((s, r) => s + a.on[r], 0);
  if (!crew) lines.push("Nobody is on shift now, so new orders pile up until the next shift starts.");
  else lines.push(`${a.busy.pick} of ${a.on.pick} pickers are on a task; ${fmt(a.rate.pick)} picks finished in the last hour.`);
  if (a.next) lines.push(`Next carrier truck: <b>${hhmm(a.next.t)}</b>${a.next.missed ? ` — <span style="color:${STATUS.critical}">${ICON.critical} ${fmt(a.next.missed)} of its ${fmt(a.next.promised)} promised orders will miss it</span>` : " — all its promised orders make it"}.`);
  if (a.lateOpen) lines.push(`${fmt(a.lateOpen)} orders already missed their truck and are still in the building.`);
  if (a.docked.length) lines.push(`${a.docked.length} supplier truck${a.docked.length > 1 ? "s are" : " is"} unloading${a.waiting.length ? `, ${a.waiting.length} waiting for a door` : ""}.`);
  if (a.jam) lines.push(`<span style="color:${STATUS.critical}">${ICON.critical} The sorter is jammed</span> — no package can be sorted until it is cleared (${Math.max(1, Math.ceil(a.jam.e - a.t))} min).`);
  const onBreak = ROLES.reduce((s, r) => s + (a.brk[r] || 0), 0); if (onBreak) lines.push(`${onBreak} people are on a break${a.brk.pick ? `, ${a.brk.pick} of them pickers` : ""}.`);
  return lines.join(" ");
}

/* ------------------------------------------------------------------ labels over the 3D view */
const LABELS = [
  { id: "receive", n: "Receive", p: [-51, 10.6, 0], f: a => `${fmt(a.q.receive)} cartons waiting` },
  { id: "storage", n: "Storage", p: [-16, 10.6, 19], f: a => `${fmt(a.stowed)} stowed ${SINCE}` },
  { id: "pick", n: "Pick", p: [6, 10.6, -4], f: a => `${fmt(a.q.pick)} waiting · ${a.busy.pick}/${a.on.pick} busy` },
  { id: "pack", n: "Pack", p: [21, 10.6, 15], f: a => `${fmt(a.q.pack)} waiting · ${a.busy.pack}/${a.on.pack} busy` },
  { id: "sort", n: "Sort", p: [40, 10.6, -3], f: a => a.jam ? `<span style="color:${STATUS.critical}">${ICON.critical} JAMMED · back in ${Math.max(1, Math.ceil(a.jam.e - a.t))} min</span> · ${fmt(a.q.sort)} waiting` : `${fmt(a.q.sort)} waiting` },
  { id: "breakroom", n: "Break area", p: [-31.6, 6.2, 29.2], f: a => { const n = ROLES.reduce((s, r) => s + (a.brk[r] || 0), 0), ab = ROLES.reduce((s, r) => s + (a.absent[r] || 0), 0);
    return `${n ? `${n} on a break` : "nobody on a break"}${ab ? ` · ${ab} absent today` : ""}`; } },
  { id: "ship", n: "Stage & dispatch", p: [54, 10.6, 0], f: a => `${fmt(a.q.stage || 0)} to stage · ${fmt(a.q.staged)} in lanes${a.next ? " · next " + hhmm(a.next.t) : ""}` },
];
const labelEls = {};
let panelRects = [], prT = 0;
function placeLabels(S) {
  const box = $("labels"), two = st.runs.length === 2;
  if (performance.now() - prT > 300) { prT = performance.now();
    panelRects = ["left", "right", "charts", "notif", "lab", "cmpBar"].map(id => $(id)).filter(e => e && !e.hidden && !e.classList.contains("collapsed"))
      .map(e => e.getBoundingClientRect()).filter(r => r.width > 40 && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight); }
  for (let h = 0; h < 2; h++) for (const L of LABELS) {
    const key = L.id + h; let el = labelEls[key]; if (!el) { el = document.createElement("div"); el.className = "lb3"; box.appendChild(el); labelEls[key] = el; }
    if (h >= st.runs.length) { el.style.opacity = 0; continue; }
    const p = FC.project(L.p[0], L.p[1], L.p[2], h), txt = `${L.n}<small>${L.f(S.states[h])}</small>`;
    if (el._t !== txt) { el.innerHTML = txt; el._t = txt; }
    const x0 = two ? h * innerWidth / 2 : 0, x1 = two ? x0 + innerWidth / 2 : innerWidth;
    let off = p.behind || p.x < x0 + 40 || p.y < 60 || p.x > x1 - 40 || p.y > innerHeight - 70;
    for (const r of panelRects) if (p.x > r.left - 60 && p.x < r.right + 60 && p.y > r.top && p.y < r.bottom + 20) off = true;
    el.style.opacity = off ? 0 : 1; el.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -100%)`; el.style.left = "0"; el.style.top = "0";
  }
}

/* ------------------------------------------------------------------ inspector */
const stationOf = { receive: "receive", stow: "stow", storage: "stow", pick: "pick", pack: "pack", sort: "sort", ship: "stage" };
const runOf = p => st.runs[p && p.half ? p.half : 0] || primary();
function doing(run, a, t) {
  const X = run.X, Tk = X.rp.tasks; if (!a || a.w < 0 || !a.phase) return "Off shift";
  if (a.phase === 1) return "Walking in for the shift"; if (a.phase === 4) return "Shift over — walking out"; if (a.phase === 3) return a.sh && a.sh.role === "sort" && window.__fc.S.a.jam ? "Waiting — the sorter is jammed" : "Waiting for work";
  if (a.phase === 5) { const sh = a.sh, b = sh && sh.brk.find(x => t >= x[0] && t < x[1]); return `On a break${b ? ` until ${hhmm(b[1])}` : ""} (the law allows at most 5 hours without one)`; }
  const k = a.k, e = Tk.entity[k] + 1, done = Math.round(clamp((t - Tk.start[k]) / Math.max(1e-6, Tk.end[k] - Tk.start[k]), 0, 1) * 100), u = X.rp.orders.units[e - 1];
  const what = [`Picking order #${fmt(e)} (${u} unit${u > 1 ? "s" : ""})${Tk.attempt[k] > 1 ? " — re-pick" : ""}`, Tk.outcome[k] === 1 ? `Checking order #${fmt(e)}: wrong item found` : `Packing order #${fmt(e)}${Tk.outcome[k] === 2 ? " (repack needed)" : ""}`,
    `Sorting order #${fmt(e)} to its lane`, `Receiving carton #${fmt(e)}${Tk.outcome[k] === 3 ? " (damaged, set aside)" : ""}`, `Putting away carton #${fmt(e)}`, `Staging order #${fmt(e)} into its truck lane`][Tk.stage[k]];
  return `${what} · ${done}%`;
}
function tipText(p) {
  const S = window.__fc.S, run = runOf(p), a = S.states[p.half || 0] || S.a;
  if (p.kind === "zone") { const r = stationOf[p.id]; if (p.id === "ship") return `<b>Staging & dispatch</b> · ${fmt(a.q.stage || 0)} waiting to stage · ${fmt(a.q.staged)} in lanes · click for details`;
    if (p.id === "storage") return `<b>Storage racks</b> · ${fmt(a.stowed)} cartons stowed ${SINCE}`;
    return `<b>${ROLE[r]}</b> · ${fmt(a.q[r] || 0)} waiting · click for details`; }
  if (p.kind === "inTruck") return p.ref.truck ? `<b>Supplier truck #${p.ref.truck.id}</b> · ${fmt(p.ref.truck.cartons)} cartons · door IN ${p.ref.truck.door % 3 + 1}` : "<b>Supplier truck</b>";
  if (p.kind === "outTruck") return `<b>Carrier ${WAVES[p.ref.lane]}</b> · click for details`;
  if (p.kind === "forklift") return `<b>Forklift ${p.ref.slot + 1}</b>${p.ref.w >= 0 ? " · " + run.X.rp.workers[p.ref.w].id : ""} · ${p.ref.w >= 0 ? doing(run, p.ref, S.t) : "Parked at the charger"}`;
  if (p.kind === "worker") return `<b>${ROLE[p.ref.role]} associate ${p.ref.w >= 0 ? run.X.rp.workers[p.ref.w].id : ""}</b> · ${doing(run, p.ref, S.t)}`;
  if (p.kind === "led") return "<b>Control tower screen</b> · live numbers";
  return "";
}
function select(p) {
  st.selected = p; FC.highlight && FC.highlight(p && p.kind === "zone" ? p.id : null);
  if (window.innerWidth <= 760 && p) { ["left"].forEach(id => $(id).classList.remove("sheet")); $("right").classList.add("sheet");
    document.querySelectorAll("#mobileTabs button").forEach(b => b.classList.toggle("on", b.dataset.sheet === "right")); }
  if ($("right").classList.contains("collapsed") && p) $("right").querySelector(".collapse").click();
  renderInspector(p, window.__fc.S);
  stEmit("select", p);
}
function row(a, b) { return `<tr><td>${a}</td><td>${b}</td></tr>`; }
function renderInspector(p, S) {
  const box = $("inspBody");
  if (!p || !S) { box.className = "muted"; box._h = ""; box.innerHTML = "Click a station, truck, forklift, person or the control-tower screen in the 3D view."; return; }
  box.className = "";
  const run = runOf(p), a = S.states[p.half || 0] || S.a, X = run.X, rec = run.kind === "recorded", t = S.t;
  const lab2 = id => K.labor_utilization.find(r => r.role === id && r.shift === "ALL"), stt = id => K.stage_times.find(r => r.stage === id), bn = id => K.bottleneck.find(r => r.stage === id);
  const who = st.runs.length === 2 ? `<span class="tag ${p.half ? "b" : "a"}">${p.half ? "B" : "A"}</span>` : "";
  let html = "";
  if (p.kind === "zone") {
    const id = stationOf[p.id];
    if (p.id === "ship") {
      const nx = a.next, lo = a.lastOut;
      const us = run.kpi.util.stage, sts = rec ? stt("stage") : null;
      html = `<div class="ttl">Staging & dispatch ${who}</div><div class="sub">Dispatch associates move sorted parcels into the lane of their truck · 4 carrier trucks a day: 10:00, 14:00, 18:00, 21:30</div><table>
        ${row("Waiting to be staged", fmt(a.q.stage || 0) + " parcels")}${row("Stagers on shift / on a task", `${a.on.stage || 0} / ${a.busy.stage || 0}`)}
        ${us !== undefined ? row("Staging utilisation (week)", `<span style="color:${statusCol(us)}">${pct(us, 1)}</span>`) : ""}${sts ? row("Avg wait to be staged", sts.avg_wait_min.toFixed(1) + " min") : ""}
        ${row("In lanes now (staged)", fmt(a.q.staged) + " orders")}${row("Next truck", nx ? `${dayLabel(nx.t)} ${hhmm(nx.t)}` : "—")}
        ${row("Promised to next truck", nx ? fmt(nx.promised) : "—")}${row("Will miss it", nx ? `<span style="color:${nx.missed ? STATUS.critical : STATUS.good}">${nx.missed ? ICON.critical : ICON.good} ${fmt(nx.missed)}</span>` : "—")}
        ${row("Last truck", lo ? `${hhmm(lo.t)} · ${fmt(lo.pkgs)} pkgs` : "—")}${row("Late right now", fmt(a.lateOpen))}${row("Week on-time", pct(run.kpi.summary.on_time_rate))}</table>`;
    } else {
      const u = run.kpi.util[id];
      html = `<div class="ttl">${p.id === "storage" ? "Storage racks" : ROLE[id] + " station"} ${who}</div>
        <div class="sub">${p.id === "storage" ? "Pallets are put away by forklifts (stow)." : "Live values at " + hhmm(t) + " come straight from the task log."}</div><table>
        ${p.id === "storage" ? row(`Stowed ${SINCE} (to now)`, fmt(a.stowed) + " cartons") + row("Rack slots (new / existing)", `${FC.capacity ? fmt(FC.capacity.fresh) + " / " + fmt(FC.capacity.old) : "—"}`) : ""}
        ${row("Waiting now", fmt(a.q[id] || 0) + " tasks")}${row("On shift / on a task", `${a.on[id]} / ${a.busy[id]}`)}${row("Finished in the last hour", fmt(a.rate[id]))}
        ${row("Utilisation (week)", `<span style="color:${statusCol(u)}">${pct(u, 1)}</span>`)}
        ${rec ? row("Avg wait (week)", stt(id).avg_wait_min.toFixed(1) + " min") + row("P90 wait", stt(id).p90_wait_min.toFixed(1) + " min") + row("Avg touch time", stt(id).avg_touch_min.toFixed(2) + " min")
          + row("Peak hourly queue", fmt(bn(id).peak_hourly_queue)) + row("Productivity", lab2(id).items_per_paid_hour.toFixed(1) + " " + lab2(id).item_type + "/h") + row("Bottleneck rank", "#" + bn(id).utilization_rank + " of " + K.bottleneck.length) : ""}</table>
        <div class="acts"><button class="ic" data-fly="${p.id}">Fly here</button></div>`;
    }
  } else if (p.kind === "inTruck") {
    const c = p.ref.truck;
    html = c ? `<div class="ttl">Supplier truck #${c.id} ${who}</div><div class="sub">Door IN ${c.door % 3 + 1}</div><table>${row("Arrived at the gate", `${dayLabel(c.arr)} ${hhmm(c.arr)}`)}
      ${row("Waited for a door", (c.ds - c.arr).toFixed(1) + " min")}${row("Cartons", fmt(c.cartons))}${row("Unloading", `${hhmm(c.ds)} → ${hhmm(c.de)}`)}${row("Unloaded so far", pct(clamp((t - c.ds) / (c.de - c.ds), 0, 1), 0))}</table>
      <div class="acts"><button class="ic" data-follow="1">Follow</button></div>` : `<div class="ttl">Supplier truck</div><div class="sub">Gone.</div>`;
  } else if (p.kind === "outTruck") {
    const lane = p.ref.lane, nx = X.outbound.find(o => o.lane === lane && o.t > t), lo = [...X.outbound].reverse().find(o => o.lane === lane && o.t <= t);
    html = `<div class="ttl">Carrier truck · ${WAVES[lane]} ${who}</div><div class="sub">Lane ${lane + 1}, leaves every day at this time</div><table>
      ${row("Next departure", nx ? `${dayLabel(nx.t)} ${hhmm(nx.t)}` : "—")}${row("Promised to it", nx ? fmt(nx.promised) : "—")}${row("Will miss it", nx ? fmt(nx.missed) : "—")}
      ${row("Last departure", lo ? `${dayLabel(lo.t)} ${hhmm(lo.t)}` : "—")}${row("Last load", lo ? fmt(lo.pkgs) + " pkgs" : "—")}${row("Missed last time", lo ? fmt(lo.missed) : "—")}</table>
      <div class="acts"><button class="ic" data-follow="1">Follow</button>${nx ? `<button class="ic" data-seek="${nx.t - 30}">Jump to 30 min before</button>` : ""}</div>`;
  } else if (p.kind === "forklift" || p.kind === "worker") {
    const ac = p.ref, role = ac.role, w = ac.w, sh = w >= 0 ? ac.sh : null, pr = sh ? RP.shiftProgress(X, sh, t) : null, name = p.kind === "forklift" ? `Forklift ${ac.slot + 1}` : `${ROLE[role]} associate`;
    html = `<div class="ttl">${name} ${w >= 0 ? X.rp.workers[w].id : ""} ${who}</div><div class="sub">${sh ? `Shift ${sh.shift} · ${hhmm(sh.s)}–${hhmm(sh.e)} · one of ${a.on[role]} on shift` : "Nobody assigned right now"}</div><table>
      ${row("Doing now", doing(run, ac, t))}${p.kind === "forklift" ? row("Carrying", ac.carrying ? "1 carton on a pallet" : "—") : ""}
      ${pr ? row("Tasks done this shift", fmt(pr.done)) + row("Busy so far this shift", pct(clamp(pr.util, 0, 1), 0)) : ""}
      ${row("Station queue now", fmt(a.q[role] || 0))}${row("Station utilisation (week)", pct(run.kpi.util[role], 1))}</table><div class="acts"><button class="ic" data-follow="1">Follow</button></div>`;
  } else if (p.kind === "led") {
    html = `<div class="ttl">Control tower screen</div><div class="sub">Live numbers for ${dayLabel(t)} ${hhmm(t)}</div><table>${row("Open orders", fmt(a.q.open))}${row("Waiting to pick", fmt(a.q.pick))}
      ${row("Staged", fmt(a.q.staged))}${row("Late right now", fmt(a.lateOpen))}${row("Week on-time", pct(run.kpi.summary.on_time_rate))}${row("Late orders (week)", fmt(run.kpi.summary.late_orders))}</table>`;
  }
  if (box._h !== html) { box.innerHTML = html; box._h = html;
    box.querySelectorAll("[data-fly]").forEach(b => b.onclick = () => { const id = b.dataset.fly; const v = { receive: "inbound", stow: "inbound", storage: "storage", pick: "pick", pack: "pick", sort: "outbound", ship: "outbound" }[id]; setView(v); });
    box.querySelectorAll("[data-follow]").forEach(b => b.onclick = () => { FC.followObj(p.ref); b.classList.add("on"); });
    box.querySelectorAll("[data-seek]").forEach(b => b.onclick = () => { seek(+b.dataset.seek); setView("outbound"); }); }
}

/* ------------------------------------------------------------------ notifications (events crossed during playback) */
const notes = []; let unread = 0;
function toast(level, html, opts = {}) {
  if (opts.log !== false) { notes.unshift({ level, html, t: st.t }); if (notes.length > 150) notes.pop(); unread++; $("bellCount").textContent = unread > 99 ? "99+" : unread; $("bellCount").hidden = false; if (!$("notif").hidden) renderNotifs(); }
  if (opts.toast === false) return;
  const el = document.createElement("div"); el.className = "toast"; el.style.setProperty("--edge", STATUS[level] || "var(--accent)");
  el.innerHTML = `<b style="color:${STATUS[level] || "inherit"}">${ICON[level] || "●"}</b> ${html}`; $("toasts").appendChild(el);
  while ($("toasts").children.length > 3) $("toasts").firstChild.remove();
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 450); }, 4200);
}
function renderNotifs() {
  $("nfList").innerHTML = notes.length ? notes.map((n, i) => `<div class="nf" data-i="${i}"><span class="ico" style="color:${STATUS[n.level] || "var(--accent)"}">${ICON[n.level] || "●"}</span><div>${n.html}<div class="tm">${dayLabel(n.t)} ${hhmm(n.t)} · click to jump</div></div></div>`).join("")
    : `<div class="muted" style="padding:8px">Events appear here as the week plays: carrier departures, missed trucks, backlog alerts and shift changes.</div>`;
  $("nfList").querySelectorAll(".nf").forEach(el => el.onclick = () => seek(notes[+el.dataset.i].t, { pause: true }));
}
function scanEvents(a, b) {
  if (b <= a || b - a > 240) return;    // ignore scrubs
  const r = primary(), fast = st.speed >= 180;
  for (let i = RP.cnt(r.evT, a), e = RP.cnt(r.evT, b); i < e; i++) { const ev = r.events[i]; toast(ev.level, ev.html, { toast: !(ev.silent || (ev.quiet && fast)) }); }
}

/* ------------------------------------------------------------------ command palette */
let cmdSel = 0, cmdItems = [];
function commands() {
  const c = [], r = primary();
  for (const [k, v] of Object.entries((FC && FC.VIEWS) || {})) c.push({ t: `View: ${v.label}`, k: "camera", run: () => setView(k) });
  c.push({ t: "Guided tour", k: "camera", run: () => setView("tour") });
  for (let d = 0; d < 7; d++) { const t = T0 + d * 1440 + 356; c.push({ t: `Jump to ${dayLabel(t)} 05:56 (shift walks in)`, k: "time", run: () => seek(t) }); }
  c.push({ t: `Jump to peak backlog (${dayLabel(r.peak.t)} ${hhmm(r.peak.t)}, ${fmt(r.peak.open)} open)`, k: "time", run: () => { seek(r.peak.t); setView("pick"); } });
  const ob = r.X.outbound.filter(o => o.t > T0 && o.t <= T1), worst = ob.reduce((a, b) => b.missed > a.missed ? b : a, ob[0]);
  if (worst) c.push({ t: `Jump to worst truck (${dayLabel(worst.t)} ${hhmm(worst.t)}, ${fmt(worst.missed)} missed)`, k: "time", run: () => { seek(worst.t - 40); setView("outbound"); } });
  c.push({ t: st.playing ? "Pause" : "Play", k: "playback", run: () => setPlay(!st.playing) });
  for (const o of $("selSpeed").options) c.push({ t: `Speed: ${o.text}`, k: "playback", run: () => setSpeed(o.value) });
  for (const o of $("selOverlay").options) c.push({ t: o.text, k: "overlay", run: () => setOverlay(o.value) });
  c.push({ t: "Toggle light / dark theme", k: "display", run: () => $("btnTheme").click() }, { t: "Toggle motion", k: "display", run: () => $("btnMotion").click() },
    { t: "Toggle graphics quality", k: "display", run: () => $("btnQuality").click() }, { t: "Show / hide FPS", k: "display", run: () => { $("fpsBox").hidden = !$("fpsBox").hidden; } });
  for (const b of document.querySelectorAll("#chTabs button")) c.push({ t: `Open chart: ${b.textContent}`, k: "analytics", run: () => { toggleCharts(true); b.click(); } });
  c.push({ t: "Open the what-if lab", k: "lab", run: () => toggleLab(true) });
  if (D.lab) for (const w of D.lab.worlds) c.push({ t: `Lab: compare plans for ${w.name}`, k: "lab", run: () => { toggleLab(true); $("labWorld").value = w.id; onWorld(); } });
  if (lab.result) { c.push({ t: "Lab: watch A and B side by side", k: "lab", run: () => watchLab("split") }, { t: "Lab: watch plan A", k: "lab", run: () => watchLab("A") }, { t: "Lab: watch plan B", k: "lab", run: () => watchLab("B") }); }
  if (st.pair) c.push({ t: "Back to the recorded baseline", k: "lab", run: () => exitLab() });
  return c;
}
function openCmd() { $("cmd").hidden = false; $("cmdInput").value = ""; cmdSel = 0; renderCmd(); setTimeout(() => $("cmdInput").focus(), 10); }
function closeCmd() { $("cmd").hidden = true; }
function renderCmd() {
  const q = $("cmdInput").value.toLowerCase().trim();
  cmdItems = commands().filter(c => !q || q.split(/\s+/).every(w => (c.t + " " + c.k).toLowerCase().includes(w))).slice(0, 40);
  cmdSel = clamp(cmdSel, 0, Math.max(0, cmdItems.length - 1));
  $("cmdList").innerHTML = cmdItems.map((c, i) => `<div class="ci ${i === cmdSel ? "sel" : ""}" role="option" data-i="${i}"><span>${c.t}</span><small>${c.k}</small></div>`).join("") || `<div class="ci muted">No match</div>`;
  $("cmdList").querySelectorAll(".ci[data-i]").forEach(el => el.onclick = () => { const c = cmdItems[+el.dataset.i]; closeCmd(); c.run(); });
}
$("cmdInput").addEventListener("input", () => { cmdSel = 0; renderCmd(); });
$("cmdInput").addEventListener("keydown", e => {
  if (e.key === "ArrowDown") { cmdSel++; renderCmd(); e.preventDefault(); } else if (e.key === "ArrowUp") { cmdSel--; renderCmd(); e.preventDefault(); }
  else if (e.key === "Enter") { const c = cmdItems[cmdSel]; closeCmd(); c && c.run(); } else if (e.key === "Escape") closeCmd(); });
$("cmd").addEventListener("click", e => { if (e.target.id === "cmd") closeCmd(); });

/* ------------------------------------------------------------------ analytics (ECharts) */
let chart = null, chartTab = "backlog";
function toggleCharts(force) {
  const el = $("charts"), show = force === undefined ? el.hidden : force; closeDrawers("charts"); el.hidden = !show; $("btnCharts").classList.toggle("on", show);
  if (show) { if (!chart && window.echarts) { chart = echarts.init($("chart"), null, { renderer: "canvas" }); chart.on("click", onChartClick); } setTimeout(() => { renderChart(); chart && chart.resize(); }, 30); }
}
function cssv(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
function baseOpt() {
  const ink = cssv("--ink"), ink2 = cssv("--ink2"), muted = cssv("--muted"), line = st.theme === "dark" ? "#2c2c2a" : "#e1e0d9";
  return { animationDuration: st.motion ? 600 : 0, backgroundColor: "transparent", textStyle: { color: ink2, fontFamily: "system-ui, sans-serif" },
    grid: { left: 52, right: 18, top: 36, bottom: 34, containLabel: false },
    tooltip: { trigger: "axis", backgroundColor: cssv("--glass2"), borderColor: line, textStyle: { color: ink } },
    legend: { top: 0, right: 0, textStyle: { color: ink2 }, icon: "roundRect", itemWidth: 12, itemHeight: 8 },
    xAxis: { axisLine: { lineStyle: { color: line } }, axisLabel: { color: muted }, splitLine: { show: false } },
    yAxis: { axisLine: { lineStyle: { color: line } }, axisLabel: { color: muted }, splitLine: { lineStyle: { color: line } }, nameTextStyle: { color: muted } } };
}
const series = () => [cssv("--s1"), cssv("--s2"), cssv("--s3"), cssv("--s4")];
const srcTag = r => r.kind === "recorded" ? "" : ` <span class="tag sim">browser run</span>`;
function renderChart() {
  if (!chart || $("charts").hidden) return;
  const o = baseOpt(), c = series(), r = primary(), H = r.kpi.hourly; let note = "", table = "";
  chart.clear();
  const timeAxis = { ...o.xAxis, type: "value", min: T0, max: T1, interval: 1440, axisLabel: { color: cssv("--muted"), formatter: v => dayLabel(v).slice(0, 6) } };
  const cursor = { symbol: "none", silent: true, label: { show: false }, lineStyle: { color: cssv("--accent"), width: 2, type: "solid" }, data: [{ xAxis: st.t }] };
  if (chartTab === "backlog") {
    Object.assign(o, { tooltip: { ...o.tooltip, valueFormatter: v => fmt(v) }, xAxis: timeAxis, yAxis: { ...o.yAxis, type: "value", name: "orders" },
      series: [["Open orders", "open"], ["Waiting to pick", "pick"], ["Staged for truck", "staged"]].map(([n, k], i) => ({ name: n, type: "line", showSymbol: false, smooth: 0.2, lineStyle: { width: 2 }, color: c[i], data: H.map(h => [h.t, h[k]]), markLine: i === 0 ? cursor : undefined })) });
    const share = H.reduce((a, h) => a + h.pick, 0) / Math.max(1, H.reduce((a, h) => a + h.open, 0));
    note = `<b>What this tells you:</b>${srcTag(r)} the backlog is highest on <b>${dayLabel(r.peak.t)} ${hhmm(r.peak.t)}</b> with ${fmt(r.peak.open)} open orders. ${Math.round(share * 100)}% of open orders sit at picking. <b>Click the chart to jump the 3D view to that time.</b>`;
  } else if (chartTab === "daily") {
    const d = r.kpi.daily;
    Object.assign(o, { tooltip: { ...o.tooltip, trigger: "item", formatter: p => `${p.name}<br>On-time ${p.value.toFixed(2)}%<br>${fmt(d[p.dataIndex].late_orders)} late of ${fmt(d[p.dataIndex].orders)}` },
      xAxis: { ...o.xAxis, type: "category", data: d.map(x => dayLabel(x.t).slice(0, 6)) },
      yAxis: { ...o.yAxis, type: "value", min: Math.max(0, Math.floor(Math.min(...d.map(x => x.on_time_rate)) * 100 - 3)), max: 100, name: "on-time %" },
      series: [{ type: "bar", barWidth: "55%", data: d.map(x => ({ value: x.on_time_rate * 100, itemStyle: { color: x.on_time_rate >= TG.on_time_rate ? STATUS.good : STATUS.critical, borderRadius: [4, 4, 0, 0] } })),
        label: { show: true, position: "top", color: cssv("--ink2"), formatter: p => p.value < TG.on_time_rate * 100 ? p.value.toFixed(1) + "%" : "" },
        markLine: { symbol: "none", label: { formatter: "target 98%", color: cssv("--ink2") }, lineStyle: { type: "dashed", color: cssv("--ink2") }, data: [{ yAxis: TG.on_time_rate * 100 }] } }] });
    const worst = d.reduce((a, b) => b.on_time_rate < a.on_time_rate ? b : a), nBad = d.filter(x => x.on_time_rate < TG.on_time_rate).length;
    note = `<b>What this tells you:</b>${srcTag(r)} ${d.length - nBad} of ${d.length} days meet the 98% target (green ✔). The worst is <b>${dayLabel(worst.t)}</b> at ${pct(worst.on_time_rate, 1)} (${fmt(worst.late_orders)} late). <b>Click a bar to jump to that morning.</b>`;
    table = tbl(["Day", "Orders", "On-time", "Late"], d.map(x => [dayLabel(x.t).slice(0, 6), fmt(x.orders), pct(x.on_time_rate), fmt(x.late_orders)]), d.map(x => x.t));
  } else if (chartTab === "stations") {
    const b = ["stage", "sort", "stow", "receive", "pack", "pick"].map(s => ({ stage: s, utilization: r.kpi.util[s] || 0 })).sort((x, y) => x.utilization - y.utilization), rec = r.kind === "recorded";
    const bn = s => K.bottleneck.find(x => x.stage === s);
    Object.assign(o, { grid: { ...o.grid, left: 72 }, tooltip: { ...o.tooltip, trigger: "item", formatter: p => { const x = b[p.dataIndex]; return `${ROLE[x.stage]}: ${p.value.toFixed(1)}% busy` + (rec ? `<br>avg wait ${bn(x.stage).avg_wait_min.toFixed(1)} min · peak queue ${fmt(bn(x.stage).peak_hourly_queue)}` : ""); } },
      xAxis: { ...o.xAxis, type: "value", max: 100, name: "utilisation %" }, yAxis: { ...o.yAxis, type: "category", data: b.map(x => ROLE[x.stage]) },
      series: [{ type: "bar", barWidth: "55%", data: b.map(x => ({ value: x.utilization * 100, itemStyle: { borderRadius: [0, 4, 4, 0], color: x.utilization > 0.97 ? STATUS.critical : x.utilization > TG.util_high ? STATUS.warning : x.utilization >= TG.util_low ? STATUS.good : c[0] } })),
        markArea: { silent: true, itemStyle: { color: "rgba(12,163,12,0.10)" }, data: [[{ xAxis: TG.util_low * 100 }, { xAxis: TG.util_high * 100 }]] } }] });
    const top = b[b.length - 1];
    note = `<b>What this tells you:</b>${srcTag(r)} <b>${ROLE[top.stage]}</b> is busy ${pct(top.utilization, 1)} of the shift — the bottleneck. Shaded band = healthy 75–90%. Stations below it have spare people. <b>Click a bar to fly the camera there.</b>`;
    table = tbl(["Station", "Util."].concat(rec ? ["Avg wait", "Peak queue"] : []), [...b].reverse().map(x => [ROLE[x.stage], pct(x.utilization, 1)].concat(rec ? [bn(x.stage).avg_wait_min.toFixed(1) + " min", fmt(bn(x.stage).peak_hourly_queue)] : [])));
    renderChart.stations = b;
  } else if (chartTab === "trucks") {
    const ob = r.X.outbound.filter(x => x.t > T0 && x.t <= T1), cw = r.kpi.waves; renderChart.trucks = ob;
    Object.assign(o, { tooltip: { ...o.tooltip, trigger: "item", formatter: p => { const x = ob[p.dataIndex]; return `${dayLabel(x.t)} ${hhmm(x.t)}<br>${fmt(x.pkgs)} parcels loaded<br>${fmt(x.missed)} of ${fmt(x.promised)} promised orders missed it`; } },
      xAxis: { ...o.xAxis, type: "category", data: ob.map(x => `${dayLabel(x.t).slice(0, 3)} ${hhmm(x.t)}`), axisLabel: { color: cssv("--muted"), interval: 3, rotate: 0 } },
      yAxis: { ...o.yAxis, type: "value", name: "missed orders" },
      series: [{ type: "bar", barWidth: "60%", data: ob.map(x => ({ value: x.missed, itemStyle: { borderRadius: [4, 4, 0, 0], color: x.missed ? STATUS.critical : STATUS.good } })) }] });
    const tot = cw.reduce((a, x) => a + x.late_orders, 0), top = cw.reduce((a, x) => x.late_orders > a.late_orders ? x : a, cw[0]);
    note = tot ? `<b>What this tells you:</b>${srcTag(r)} the <b>${top.wave} truck</b> holds ${fmt(top.late_orders)} of ${fmt(tot)} late orders (${Math.round(top.late_orders / tot * 100)}%). <b>Click a bar to watch that departure.</b>` : `<b>What this tells you:</b>${srcTag(r)} no order missed its truck this week.`;
    table = tbl(["Truck", "On-time", "Late"], cw.map(x => [x.wave, pct(x.on_time_rate), fmt(x.late_orders)]));
  } else if (chartTab === "scen") {
    const sc = [...D.scenarios].filter(s => s.question !== "Q5").sort((a, b) => a.on_time_rate - b.on_time_rate);
    Object.assign(o, { grid: { ...o.grid, left: 190 }, tooltip: { ...o.tooltip, trigger: "item", formatter: p => { const s = sc[p.dataIndex]; if (!s) return ""; return `<b>${s.name}</b><br>${s.change}<br>On-time ${pct(s.on_time_rate)} ± ${(s.on_time_ci95 * 100).toFixed(2)} pts<br>Weeks ≥ 98%: ${Math.round(s.share_runs_meeting_target * 10)}/10<br>Extra cost AED ${fmt(s.delta_cost_aed)}/week`; } },
      xAxis: { ...o.xAxis, type: "value", min: Math.floor(Math.min(...sc.map(s => (s.on_time_rate - s.on_time_ci95) * 100)) - 0.5), max: 100.3, name: "on-time % (10 simulated weeks, bar = 95% CI)", nameLocation: "middle", nameGap: 24 },
      yAxis: { ...o.yAxis, type: "category", data: sc.map(s => s.name), axisLabel: { color: cssv("--ink2"), fontSize: 11 } },
      series: [{ type: "custom", renderItem: (params2, api) => { const y = api.coord([0, api.value(0)])[1], lo = api.coord([api.value(1), 0])[0], hi = api.coord([api.value(2), 0])[0];
          return { type: "line", shape: { x1: lo, y1: y, x2: hi, y2: y }, style: { stroke: cssv("--ink2"), lineWidth: 1.5 } }; },
          data: sc.map((s, i) => [i, (s.on_time_rate - s.on_time_ci95) * 100, (s.on_time_rate + s.on_time_ci95) * 100]), encode: { y: 0, x: [1, 2] }, z: 1 },
        { type: "scatter", symbolSize: 11, z: 2, data: sc.map(s => ({ value: [s.on_time_rate * 100, s.name], itemStyle: { color: s.on_time_rate >= TG.on_time_rate ? STATUS.good : STATUS.critical, borderColor: cssv("--glass2"), borderWidth: 2 } })),
          markLine: { symbol: "none", label: { formatter: "98%", color: cssv("--ink2") }, lineStyle: { type: "dashed", color: cssv("--ink2") }, data: [{ xAxis: TG.on_time_rate * 100 }] } }] });
    const b = D.scenarios.find(s => s.scenario === "S00"), s9 = D.scenarios.find(s => s.scenario === "S09"), s1 = D.scenarios.find(s => s.scenario === "S01");
    note = `<b>What this tells you:</b> today's staffing averages ${pct(b.on_time_rate)} and meets 98% in only ${Math.round(b.share_runs_meeting_target * 10)} of 10 simulated weeks. Moving 1 receiver to picking (${pct(s9.on_time_rate)}, AED ${fmt(s9.delta_cost_aed)}) or adding 1 picker (${pct(s1.on_time_rate)}, +AED ${fmt(s1.delta_cost_aed)}/week) fixes it. Python engine, 10 runs each.`;
    table = tbl(["Scenario", "On-time", "Δ cost"], D.scenarios.map(s => [s.scenario + " " + s.name, pct(s.on_time_rate), (s.delta_cost_aed >= 0 ? "+" : "") + fmt(s.delta_cost_aed)]));
  } else if (chartTab === "forecast") {
    const F = D.forecast; if (!F) { note = "Run <code>python run_forecast_optimise.py</code> and rebuild to see the forecast."; }
    else { const hist = F.history.slice(-35), x = hist.map(h => h.date.slice(5)).concat(F.daily.map(d => d.date.slice(5))), pad = hist.map(() => null), lastH = hist[hist.length - 1].orders;
      const join = arr => pad.slice(0, -1).concat([lastH], arr);
      Object.assign(o, { tooltip: { ...o.tooltip, valueFormatter: v => v == null ? "—" : fmt(v) }, xAxis: { ...o.xAxis, type: "category", data: x, axisLabel: { color: cssv("--muted"), interval: 6 } },
        yAxis: { ...o.yAxis, type: "value", name: "orders / day", scale: true },
        series: [{ name: "History (simulated)", type: "line", showSymbol: false, color: cssv("--muted"), lineStyle: { width: 2 }, data: hist.map(h => h.orders) },
          { name: "Forecast", type: "line", color: c[0], lineStyle: { width: 2 }, symbolSize: 6, data: join(F.daily.map(d => Math.round(d.forecast))) },
          { name: "P90 upper band", type: "line", color: c[0], lineStyle: { width: 1.5, type: "dashed" }, showSymbol: false, data: join(F.daily.map(d => Math.round(d.upper))) },
          { name: "What really arrived", type: "line", color: c[1], lineStyle: { width: 2 }, symbol: "circle", symbolSize: 8, data: join(F.daily.map(d => d.actual)) }] });
      const pk = F.daily.reduce((a, b) => b.forecast > a.forecast ? b : a), acc = F.accuracy[F.best_model], miss = pk.actual / pk.forecast - 1;
      note = `<b>What this tells you:</b> <span class="tag sim">predicted</span> the best model (<b>${F.best_model}</b>, chosen by lowest backtest error) puts the peak on <b>${pk.date.slice(5)}</b> — the 11.11 sale. Hourly error on the week that really arrived: ${pct(acc.wape, 1)} WAPE, bias ${(acc.bias * 100).toFixed(1)}%. The sale day came in ${(miss * 100).toFixed(0)}% ${miss > 0 ? "above" : "below"} the forecast, and only ${Math.round(F.days_inside * 7)} of 7 days stayed under the P90 band — plan sale days with extra margin.`;
      table = tbl(["Model (4-week backtest)", "WAPE", "Bias"], F.backtest.map(b => [(b.model === F.best_model ? "✔ " : "") + b.model, pct(b.wape, 1), (b.bias * 100).toFixed(1) + "%"]))
        + tbl(["Day", "Forecast", "P90", "Actual"], F.daily.map(d => [d.date.slice(5), fmt(d.forecast), fmt(d.upper), fmt(d.actual)])); }
  } else if (chartTab === "plan") {
    const P = D.plan; if (!P) { note = "Run <code>python run_forecast_optimise.py</code> and rebuild to see the staffing plan."; }
    else { const names = Object.keys(P.templates), dn = [1, 2, 3, 4, 5, 6, 7], lab = dn.map(d => { const x = isoDay(P.start_date, d); return `${DAYS[x.getDay()]} ${x.getDate()}`; }), cols = [c[0], c[1], c[2], c[3], cssv("--muted")];
      const order = ["E", "A", "M", "B", "N"].filter(n => names.includes(n)), today = dn.map(d => order.reduce((s, n) => s + ((P.today.pick[n] || [])[d] || 0), 0));
      Object.assign(o, { tooltip: { ...o.tooltip, valueFormatter: v => fmt(v) + " pickers" }, xAxis: { ...o.xAxis, type: "category", data: lab }, yAxis: { ...o.yAxis, type: "value", name: "picker shifts" },
        series: order.map((n, i) => ({ name: `${n} ${hhmm(P.templates[n][0])}–${hhmm(P.templates[n][1])}`, type: "bar", stack: "p", barWidth: "52%", color: cols[i], itemStyle: { borderColor: cssv("--glass2"), borderWidth: 1 }, data: dn.map(d => P.counts.pick[n][d]) }))
          .concat([{ name: "Today's roster", type: "line", color: cssv("--ink"), lineStyle: { type: "dashed", width: 2 }, symbol: "none", data: today }]) });
      const rec = P.comparison.find(x => /recommended/.test(x.plan)), td = P.comparison.find(x => /^Today/.test(x.plan)), tot = dn.reduce((s, d) => s + order.reduce((q, n) => q + P.counts.pick[n][d], 0), 0), tot0 = today.reduce((a, b) => a + b, 0);
      note = `<b>What this tells you:</b> <span class="tag calc">optimised</span> the cheapest roster that keeps every truck deadline uses <b>${tot} picker shifts</b> next week (today: ${tot0}) and starts people at 04:00 on ${dn.filter(d => (P.counts.pick.E || [])[d] >= 5).map(d => lab[d - 1]).join(', ') || 'no day'}. Tested in ${P.seeds.length} simulated weeks: <b>${pct(rec.on_time)} on time</b> (worst week ${pct(rec.on_time_min)}) for AED ${fmt(rec.cost)}, against ${pct(td.on_time, 1)} for AED ${fmt(td.cost)} with today's roster. Open the 🧪 lab to watch both in 3D.`;
      table = tbl(["Plan (10 weeks, Python)", "On-time", "Worst", "AED/wk"], P.comparison.map(x => [x.plan.replace(" — recommended", " ✔").replace("Optimised plan", "Optimised"), pct(x.on_time, 1), pct(x.on_time_min, 1), fmt(x.cost)])); }
  } else if (chartTab === "lab") {
    const R = lab.result; if (!R) note = "Open the 🧪 lab, pick two plans and press <b>Run both weeks</b>. The comparison appears here.";
    else { Object.assign(o, { tooltip: { ...o.tooltip, valueFormatter: v => fmt(v) }, xAxis: { ...timeAxis, axisLabel: { color: cssv("--muted"), formatter: v => { const d = new Date(R.A.start.getTime() + v * 60000); return `${DAYS[d.getDay()]} ${d.getDate()}`; } } }, yAxis: { ...o.yAxis, type: "value", name: "open orders" },
        series: [R.A, R.B].map((x, i) => ({ name: `${"AB"[i]} · ${x.short}`, type: "line", showSymbol: false, lineStyle: { width: 2 }, color: c[i], data: x.kpi.hourly.map(h => [h.t, h.open]), markLine: i === 0 && st.pair ? cursor : undefined })) });
      note = labVerdict(R); table = labTable(R); }
  }
  chart.setOption(o, true); $("chNote").innerHTML = note; $("chTable").innerHTML = table;
  $("chTable").querySelectorAll("tr[data-seek]").forEach(x => x.onclick = () => seek(+x.dataset.seek));
}
function tbl(head, rows, seeks) { return `<table><thead><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r, i) => `<tr ${seeks ? `data-seek="${seeks[i]}"` : ""}>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`; }
let curT = 0;
function updateCursor() { const now = performance.now(); if (now - curT < 200) return; curT = now; if (chartTab === "lab" && !(lab.result && st.pair)) return; chart.setOption({ series: [{ markLine: { data: [{ xAxis: st.t }] } }] }); }
function onChartClick(p) {
  if (chartTab === "daily") seek(primary().kpi.daily[p.dataIndex].t);
  else if (chartTab === "stations") { const s2 = renderChart.stations[p.dataIndex].stage; setView({ receive: "inbound", stow: "storage", pick: "pick", pack: "pick", sort: "outbound", stage: "outbound" }[s2]); select({ kind: "zone", id: s2 === "stow" ? "storage" : s2 === "stage" ? "ship" : s2 }); }
  else if (chartTab === "trucks") { const x = renderChart.trucks[p.dataIndex]; seek(x.t - 30); setView("outbound"); }
}
$("chart").addEventListener("click", e => { if ((chartTab !== "backlog" && !(chartTab === "lab" && st.pair)) || !chart) return; const pt = chart.convertFromPixel({ gridIndex: 0 }, [e.offsetX, e.offsetY]); if (pt && isFinite(pt[0])) seek(clamp(pt[0], T0, T1 - 1)); });

/* ------------------------------------------------------------------ what-if lab: run two plans in the browser, compare, watch side by side */
const WORKER_TAIL = `
self.onmessage = function (e) { var m = e.data;
  try { for (var i = 0; i < m.jobs.length; i++) { var j = m.jobs[i];
      var R = FCSim.simulate(j.cfg, m.mode === "full" ? function (p) { self.postMessage({ job: m.job, key: j.key, progress: p }); } : null), K = FCSim.kpis(R);
      if (m.mode !== "full") { self.postMessage({ job: m.job, key: j.key, kpis: { summary: K.summary, utilisation: K.utilisation } }); continue; }
      var rp = FCSim.toReplay(R), tr = []; ["tasks", "orders", "cartons"].forEach(function (g) { for (var n in rp[g]) tr.push(rp[g][n].buffer); });
      self.postMessage({ job: m.job, key: j.key, kpis: K, replay: rp }, tr); }
    self.postMessage({ job: m.job, done: true });
  } catch (err) { self.postMessage({ job: m.job, error: String(err && err.stack || err) }); } };`;
function simulateJobs(jobs, mode, onProgress) {
  return new Promise((resolve, reject) => {
    const out = {}, job = ++lab.job; let n = 0;
    const got = m => { if (m.job !== job) return; if (m.error) { reject(new Error(m.error)); return; } if (m.done) { resolve(out); return; }
      if (m.progress !== undefined) { onProgress && onProgress((n + m.progress) / jobs.length); return; } out[m.key] = m; n++; onProgress && onProgress(n / jobs.length); };
    const local = () => { let i = 0; const step = () => { try { if (i >= jobs.length) { resolve(out); return; } const j = jobs[i++], R = window.FCSim.simulate(j.cfg), Kp = window.FCSim.kpis(R);
      out[j.key] = mode === "full" ? { kpis: Kp, replay: window.FCSim.toReplay(R) } : { kpis: { summary: Kp.summary, utilisation: Kp.utilisation } }; onProgress && onProgress(i / jobs.length); setTimeout(step, 0); } catch (e) { reject(e); } }; setTimeout(step, 30); };
    if (lab.worker === undefined) { try { lab.worker = new Worker(URL.createObjectURL(new Blob([$("simcoreSrc").textContent + WORKER_TAIL], { type: "text/javascript" }))); } catch (e) { lab.worker = null; } }
    if (!lab.worker || params.has("noworker")) { lab.engine = "main thread"; local(); return; }
    lab.engine = "web worker"; lab.worker.onmessage = e => got(e.data); lab.worker.onerror = () => { lab.worker = null; lab.engine = "main thread"; local(); };
    lab.worker.postMessage({ job, jobs, mode });
  });
}
const CUSTOM = [["pickA", "Pickers · shift A 06–14", 0, 24, 1], ["pickB", "Pickers · shift B 14–22", 0, 24, 1], ["packA", "Packers · shift A", 1, 10, 1], ["packB", "Packers · shift B", 1, 10, 1],
  ["early", "Extra pickers · early 04–12", 0, 12, 1], ["night", "Extra pickers · night 22–06 (+25% pay)", 0, 12, 1], ["demand", "Demand change %", -30, 60, 5], ["pickTime", "Pick time change % (slower +, faster −)", -30, 30, 5]];
function buildLab() {
  if (!D.lab || !window.FCSim) { $("btnLab").hidden = true; $("runChip").disabled = true; return; }
  $("labWorld").innerHTML = D.lab.worlds.map(w => `<option value="${w.id}">${w.name}</option>`).join("");
  $("labWorld").onchange = onWorld; $("labRun").onclick = () => runLab(); $("labStress").onclick = () => stressLab();
  for (const s of ["A", "B"]) $("labPre" + s).onchange = () => { lab.sel[s] = $("labPre" + s).value; labSide(s); };
  onWorld();
}
function onWorld() {
  const w = lab.world = D.lab.worlds.find(x => x.id === $("labWorld").value) || D.lab.worlds[0], hc = w.base.headcount;
  for (const [i, s] of ["A", "B"].entries()) {
    $("labPre" + s).innerHTML = w.presets.map(p => `<option value="${p.id}">${p.name}</option>`).join("") + `<option value="custom">Custom what-if…</option>`;
    lab.sel[s] = w.defaults[i]; $("labPre" + s).value = lab.sel[s];
    lab.custom[s] = { pickA: hc.pick.A + (i ? 1 : 0), pickB: hc.pick.B + (i ? 1 : 0), packA: hc.pack.A, packB: hc.pack.B, early: 0, night: 0, demand: 0, pickTime: 0, prio: "cutoff" }; labSide(s); }
  lab.result = null; $("labStress").disabled = true; $("labRes").innerHTML = `<div class="muted">Pick a plan for A and for B, then press <b>Run both weeks</b>. Each week is simulated order by order in your browser (about a second), then you can watch both in 3D side by side.</div>`;
}
function labSide(s) {
  const w = lab.world, id = lab.sel[s], box = $("labCus" + s), p = w.presets.find(x => x.id === id);
  $("labDesc" + s).textContent = p ? p.change : "Set your own staffing, demand and process speed.";
  box.hidden = id !== "custom"; if (id !== "custom") return;
  const c = lab.custom[s];
  box.innerHTML = CUSTOM.map(([k, l, a, b, stp]) => `<label class="sl"><span>${l}</span><input type="range" min="${a}" max="${b}" step="${stp}" value="${c[k]}" data-k="${k}" aria-label="${l}"><output>${c[k]}</output></label>`).join("")
    + `<label class="sl"><span>Work order rule</span><select data-k="prio" aria-label="Work order rule"><option value="cutoff">Earliest truck first</option><option value="fifo">Oldest order first</option></select></label>`;
  box.querySelector("select").value = c.prio;
  box.querySelectorAll("input,select").forEach(el => el.oninput = () => { const k = el.dataset.k; c[k] = k === "prio" ? el.value : +el.value; if (el.nextElementSibling) el.nextElementSibling.textContent = el.value; });
}
function labCfg(s, seed) {
  const w = lab.world, id = lab.sel[s], cfg = JSON.parse(JSON.stringify(w.base));
  if (id === "custom") { const c = lab.custom[s]; cfg.headcount_by_day = null; cfg.headcount.pick = { A: c.pickA, B: c.pickB }; cfg.headcount.pack = { A: c.packA, B: c.packB };
    const add = (n, a, b, v) => { if (v > 0) { if (!cfg.shifts.some(x => x.name === n)) cfg.shifts.push({ name: n, start: a, end: b }); cfg.headcount.pick[n] = v; } };
    add("E", 240, 720, c.early); add("N", 1320, 1800, c.night); cfg.base_orders_per_day *= 1 + c.demand / 100; cfg.pick_base_min *= 1 + c.pickTime / 100; cfg.pick_per_unit_min *= 1 + c.pickTime / 100; cfg.task_priority = c.prio; }
  else Object.assign(cfg, JSON.parse(JSON.stringify(w.presets.find(p => p.id === id).cfg)));
  cfg.seed = seed; return cfg;
}
function labName(s) { const id = lab.sel[s]; if (id !== "custom") return lab.world.presets.find(p => p.id === id).name; const c = lab.custom[s];
  return `Custom: pick ${c.pickA}/${c.pickB}${c.early ? "+" + c.early + "E" : ""}${c.night ? "+" + c.night + "N" : ""}, pack ${c.packA}/${c.packB}${c.demand ? `, demand ${c.demand > 0 ? "+" : ""}${c.demand}%` : ""}${c.pickTime ? `, pick time ${c.pickTime > 0 ? "+" : ""}${c.pickTime}%` : ""}${c.prio === "fifo" ? ", FIFO" : ""}`; }
function labBusy(on, p) { lab.busy = on; $("labRun").disabled = on; $("labProg").hidden = !on; if (p !== undefined) $("labProg").firstElementChild.style.width = Math.round(p * 100) + "%"; }
async function runLab() {
  if (lab.busy) return; const seed = clamp(Math.round(+$("labSeed").value) || 42, 1, 99999), world = lab.world;
  const cfgA = labCfg("A", seed), cfgB = labCfg("B", seed), names = [labName("A"), labName("B")];
  labBusy(true, 0); const t0 = performance.now();
  try { const out = await simulateJobs([{ key: "A", cfg: cfgA }, { key: "B", cfg: cfgB }], "full", p => labBusy(true, p));
    const A = labRun("labA", names[0], world, cfgA, out.A), B = labRun("labB", names[1], world, cfgB, out.B);
    lab.result = { A, B, seed, world, ms: performance.now() - t0, stress: null, sameDemand: cfgA.base_orders_per_day === cfgB.base_orders_per_day };
    $("labStress").disabled = false; renderLabResult(); if (st.pair) watchLab(st.cmpView || "split");
  } catch (e) { console.error(e); $("labRes").innerHTML = `<div class="note" style="border-color:${STATUS.critical}">${ICON.critical} The simulation could not run: ${String(e.message || e)}</div>`; }
  labBusy(false);
}
async function stressLab() {
  const R = lab.result; if (!R || lab.busy) return; const jobs = [];
  for (let i = 1; i <= 10; i++) for (const s of ["A", "B"]) jobs.push({ key: s + i, cfg: Object.assign({}, R[s].cfg, { seed: R.seed + i }) });
  labBusy(true, 0);
  try { const out = await simulateJobs(jobs, "kpi", p => labBusy(true, p)), agg = s => { const v = []; for (let i = 1; i <= 10; i++) v.push(out[s + i].kpis.summary); const ot = v.map(x => x.on_time_rate);
      return { mean: ot.reduce((a, b) => a + b, 0) / 10, min: Math.min(...ot), ok: ot.filter(x => x >= TG.on_time_rate).length, cost: v.reduce((a, x) => a + x.labor_cost_with_premium_aed, 0) / 10, late: v.reduce((a, x) => a + x.late_orders, 0) / 10 }; };
    R.stress = { A: agg("A"), B: agg("B") }; renderLabResult();
  } catch (e) { console.error(e); }
  labBusy(false);
}
const arrow = (d, goodUp) => !d ? "" : `<span style="color:${(d > 0) === goodUp ? STATUS.good : STATUS.critical}">${d > 0 ? "▲" : "▼"}</span> `;
function labRows(R) { const a = R.A.kpi, b = R.B.kpi;
  return [["On-time dispatch", pct(a.summary.on_time_rate), pct(b.summary.on_time_rate), arrow(b.summary.on_time_rate - a.summary.on_time_rate, true) + ((b.summary.on_time_rate - a.summary.on_time_rate) * 100).toFixed(2) + " pts"],
    ["Late orders", fmt(a.summary.late_orders), fmt(b.summary.late_orders), arrow(b.summary.late_orders - a.summary.late_orders, false) + fmt(Math.abs(b.summary.late_orders - a.summary.late_orders))],
    ["Orders in the week", fmt(a.summary.orders), fmt(b.summary.orders), ""],
    ["Peak open orders", fmt(R.A.peak.open), fmt(R.B.peak.open), arrow(R.B.peak.open - R.A.peak.open, false) + fmt(Math.abs(R.B.peak.open - R.A.peak.open))],
    ["Pick utilisation", pct(a.util.pick, 1), pct(b.util.pick, 1), ""], ["Pack utilisation", pct(a.util.pack, 1), pct(b.util.pack, 1), ""],
    ["Labour cost (week)", "AED " + fmt(a.cost), "AED " + fmt(b.cost), arrow(b.cost - a.cost, false) + "AED " + fmt(Math.abs(b.cost - a.cost))],
    ["Labour / order", "AED " + a.costPer.toFixed(2), "AED " + b.costPer.toFixed(2), ""]]; }
function labTable(R) { return `<table class="cmpT"><thead><tr><th></th><th><i class="dotA"></i>A</th><th><i class="dotB"></i>B</th><th>B vs A</th></tr></thead><tbody>${labRows(R).map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`; }
function labVerdict(R) { const a = R.A.kpi.summary, b = R.B.kpi.summary, dc = R.B.kpi.cost - R.A.kpi.cost, ok = x => x.on_time_rate >= TG.on_time_rate;
  return `<b>What this tells you:</b> <span class="tag sim">simulated · seed ${R.seed}</span> plan B ships <b>${pct(b.on_time_rate)}</b> on time against <b>${pct(a.on_time_rate)}</b> for plan A, for AED ${fmt(Math.abs(dc))} ${dc >= 0 ? "more" : "less"} labour a week. `
    + `${ok(a) && ok(b) ? "Both meet" : ok(b) ? "Only B meets" : ok(a) ? "Only A meets" : "Neither meets"} the 98% target in this week. ${R.sameDemand ? "Both plans faced exactly the same orders and task times, so the gap is caused by the plan." : "Demand differs between the plans, so part of the gap is demand."} One week is one sample — use the stress test for 10 weeks.`; }
function renderLabResult() {
  const R = lab.result, S2 = R.stress;
  $("labRes").innerHTML = `<div class="lab-names"><span><i class="dotA"></i><b>A</b> ${R.A.label}</span><span><i class="dotB"></i><b>B</b> ${R.B.label}</span></div>${labTable(R)}<div class="note" style="margin-top:8px">${labVerdict(R)}</div>`
    + (S2 ? `<table class="cmpT" style="margin-top:8px"><thead><tr><th>10 weeks (seeds ${R.seed + 1}–${R.seed + 10})</th><th>A</th><th>B</th></tr></thead><tbody>
        <tr><td>Average on-time</td><td>${pct(S2.A.mean)}</td><td>${pct(S2.B.mean)}</td></tr><tr><td>Worst week</td><td>${pct(S2.A.min)}</td><td>${pct(S2.B.min)}</td></tr>
        <tr><td>Weeks ≥ 98%</td><td>${S2.A.ok} / 10</td><td>${S2.B.ok} / 10</td></tr><tr><td>Late orders / week</td><td>${fmt(S2.A.late)}</td><td>${fmt(S2.B.late)}</td></tr><tr><td>Labour cost / week</td><td>AED ${fmt(S2.A.cost)}</td><td>AED ${fmt(S2.B.cost)}</td></tr></tbody></table>` : "")
    + `<div class="lab-acts"><button class="ic wide primary" data-w="split">▶ Watch A and B side by side</button><button class="ic wide" data-w="A">Watch A</button><button class="ic wide" data-w="B">Watch B</button><button class="ic wide" data-w="chart">Backlog chart</button></div>
       <div class="muted" style="font-size:11px;margin-top:6px">Computed in ${(R.ms / 1000).toFixed(1)} s (${lab.engine}). Same model as the Python engine, ported to JavaScript and checked against it; random numbers differ from the recorded baseline, so compare A with B, not with the recorded baseline.</div>`;
  $("labRes").querySelectorAll("[data-w]").forEach(b => b.onclick = () => { if (b.dataset.w === "chart") { toggleCharts(true); document.querySelector('#chTabs [data-tab="lab"]').click(); } else watchLab(b.dataset.w); });
  if (chart && chartTab === "lab") renderChart();
}
function watchLab(view) { const R = lab.result; if (!R) return; st.pair = [R.A, R.B]; st.pairSource = "lab"; toggleLab(false); setCmpView(view); if (st.t < T0 + 300) seek(T0 + 356); }
function setCmpView(v) {
  if (!st.pair) return; if (st.mode !== "3d" && v === "split") v = "B"; if (v === "split" && innerWidth < 760) v = "B";
  st.cmpView = v; st.runs = v === "split" ? [st.pair[0], st.pair[1]] : v === "A" ? [st.pair[0]] : [st.pair[1]];
  if (st.mode === "3d") { const was = FC.split; FC.setSplit(v === "split"); if (v === "split" && innerWidth > 760) { collapsePanel("left", true); collapsePanel("right", true); } syncInsets(); if (was !== FC.split) FC.view("overview"); }
  applyRun();
}
function exitLab() { st.pair = null; st.cmpView = null; st.pairSource = null; st.runs = [REC]; if (st.mode === "3d") { const was = FC.split; FC.setSplit(false); if (was) FC.view("overview"); collapsePanel("left", false); collapsePanel("right", false); setTimeout(syncInsets, 500); } applyRun(); }
function renderCmp() {
  const on = !!st.pair; $("cmp").hidden = !on; document.body.classList.toggle("cmp-split", on && st.runs.length === 2); if (!on) return;
  const [A, B] = st.pair, tag = (x, s) => `<b>${s}</b> ${x.short} <span>· week on-time <b style="color:${x.kpi.summary.on_time_rate >= TG.on_time_rate ? STATUS.good : STATUS.critical}">${pct(x.kpi.summary.on_time_rate)}</b></span>`;
  $("cmpA").innerHTML = tag(A, "A"); $("cmpB").innerHTML = tag(B, "B"); $("cmpA").hidden = st.cmpView === "B"; $("cmpB").hidden = st.cmpView === "A";
  const fromGame = st.pairSource === "game";
  $("cmpBtns").innerHTML = [["A", "A only"], ["split", "A | B"], ["B", "B only"]].map(([k, l]) => `<button class="ic ${st.cmpView === k ? "on" : ""}" data-v="${k}">${l}</button>`).join("")
    + (fromGame ? `<button class="ic" data-v="game">🎮 Back to the game</button>` : `<button class="ic" data-v="lab">🧪 Change plans</button>`) + `<button class="ic" data-v="exit">✕ Recorded week</button>`;
  $("cmpBtns").querySelectorAll("button").forEach(b => b.onclick = () => { const v = b.dataset.v; if (v === "exit") exitLab(); else if (v === "lab") toggleLab(true); else if (v === "game") window.FCGame && window.FCGame.open("result"); else setCmpView(v); });
}
function updateCmp(S) {
  const [A, B] = st.pair, a = RP.state(A.X, S.t), b = RP.state(B.X, S.t), cell = (x, bad) => `<td style="${bad ? "color:" + STATUS.critical : ""}">${x}</td>`;
  const ot = x => x.onTimeSoFar === null ? "—" : pct(x.onTimeSoFar, 1);
  const html = `<table><tr><th>${hhmm(S.t)}</th><th>Open</th><th>To pick</th><th>Late now</th><th>On-time so far</th></tr>
    <tr><td><i class="dotA"></i>A</td>${cell(fmt(a.q.open))}${cell(fmt(a.q.pick))}${cell(fmt(a.lateOpen), a.lateOpen > 0)}${cell(ot(a), a.onTimeSoFar !== null && a.onTimeSoFar < TG.on_time_rate)}</tr>
    <tr><td><i class="dotB"></i>B</td>${cell(fmt(b.q.open))}${cell(fmt(b.q.pick))}${cell(fmt(b.lateOpen), b.lateOpen > 0)}${cell(ot(b), b.onTimeSoFar !== null && b.onTimeSoFar < TG.on_time_rate)}</tr></table>`;
  const el = $("cmpLive"); if (el._h !== html) { el.innerHTML = html; el._h = html; }
}

/* ------------------------------------------------------------------ 2D fallback (no WebGL) */
let c2, g2;
function size2D() { const dpr = Math.min(2, devicePixelRatio || 1); c2.width = innerWidth * dpr; c2.height = innerHeight * dpr; g2.setTransform(dpr, 0, 0, dpr, 0, 0); }
function start2D() {
  $("scene").hidden = true; c2 = $("plan2d"); c2.hidden = false; g2 = c2.getContext("2d"); size2D();
  $("camBtns").innerHTML = `<div class="muted" style="grid-column:span 2">2D floor plan (WebGL is not available on this device). All data, charts, alerts and the what-if lab still work.</div>`;
}
function draw2D(S) {
  const w = innerWidth, h = innerHeight, g = g2, a = S.a, X = primary().X; g.clearRect(0, 0, w, h);
  g.fillStyle = cssv("--bg"); g.fillRect(0, 0, w, h);
  const left = w > 760 ? 310 : 10, right = w > 760 ? 324 : 10, top = w > 760 ? 84 : 120, bottom = w > 760 ? 96 : 140;
  const W = w - left - right, Hh = h - top - bottom, sc = Math.min(W / 162, Hh / 72), ox = left + W / 2, oy = top + Hh / 2;
  const Xx = x => ox + x * sc, Z = z => oy + z * sc;
  g.strokeStyle = cssv("--line"); g.lineWidth = 2; g.fillStyle = st.theme === "dark" ? "#1a1a19" : "#fcfcfb"; g.fillRect(Xx(-60), Z(-30), 120 * sc, 60 * sc); g.strokeRect(Xx(-60), Z(-30), 120 * sc, 60 * sc);
  g.fillStyle = "#1f5fbf"; for (const zr of [-24, -18, -12, -6, 0, 6, 12]) g.fillRect(Xx(-34), Z(zr - 1.2), 36 * sc, 2.4 * sc);
  g.strokeStyle = "#555"; g.lineWidth = Math.max(2, 0.8 * sc); g.beginPath(); g.moveTo(Xx(5.2), Z(-28)); g.lineTo(Xx(5.2), Z(18.6)); g.lineTo(Xx(32), Z(18.6)); g.moveTo(Xx(12), Z(14.9)); g.lineTo(Xx(34), Z(14.9)); g.stroke();
  g.strokeRect(Xx(34), Z(-22), 12 * sc, 41.5 * sc);
  const bar = (x, z, val, max, col, lab2) => { const hh = Math.min(1, val / max) * 22 * sc; g.fillStyle = col; g.fillRect(Xx(x) - 3 * sc, Z(z) - hh, 6 * sc, hh);
    g.fillStyle = cssv("--ink"); g.font = `600 ${Math.max(10, 1.6 * sc)}px system-ui`; g.textAlign = "center"; g.fillText(lab2, Xx(x), Z(z) + 2.4 * sc); g.fillStyle = cssv("--ink2"); g.fillText(fmt(val), Xx(x), Z(z) - hh - 0.8 * sc); };
  const mx = Math.max(1, primary().peak.open);
  bar(-51, 26, a.q.receive, 400, STATUS.warning, "Receive"); bar(-40, 26, a.q.stow, 200, STATUS.warning, "Stow"); bar(8, -2, a.q.pick, mx, STATUS.critical, "Pick");
  bar(21, 12, a.q.pack, 100, STATUS.good, "Pack"); bar(40, 12, a.q.sort, 100, STATUS.good, "Sort"); bar(47, 26, a.q.stage || 0, 200, STATUS.good, "Stage"); bar(55, 26, a.q.staged, mx, cssv("--accent"), "In lanes");
  for (const x of a.docked) { g.fillStyle = "#c98500"; g.fillRect(Xx(-75), Z([-12, 0, 12][x.door % 3] - 1.3), 14 * sc, 2.6 * sc); }
  [-18, -6, 6, 18].forEach((z, l) => { g.fillStyle = l === a.nextLane ? "#2a78d6" : "#888"; g.fillRect(Xx(61), Z(z - 1.3), 14 * sc, 2.6 * sc); });
  g.fillStyle = cssv("--muted"); g.font = `600 ${Math.max(10, 1.5 * sc)}px system-ui`; g.textAlign = "left"; g.fillText("INBOUND", Xx(-74), Z(-16)); g.fillText("CARRIERS", Xx(61), Z(-22));
  // people on a task right now (exact count per station)
  const dots = { pick: [-16, -3], pack: [21, 16], sort: [33, 11], receive: [-50, 0], stow: [-38, -10], stage: [49, -12] };
  for (const r of ROLES) { const [x, z] = dots[r]; g.fillStyle = cssv("--ink"); for (let i = 0; i < (a.on[r] || 0); i++) { g.globalAlpha = i < a.busy[r] ? 1 : 0.3; g.beginPath(); g.arc(Xx(x + (i % 6) * 1.6), Z(z + Math.floor(i / 6) * 1.6), Math.max(2, 0.5 * sc), 0, 6.3); g.fill(); } g.globalAlpha = 1; }
}

/* ------------------------------------------------------------------ API for the game (game.js) */
window.__fc.api = { $, fmt, pct, clamp, hhmm, dayLabel, TG, STATUS, ICON, simulateJobs, labRun, toast, seek, setView, select, setPlay, toggleLab,
  watchPair(A, B, view, source) { st.pair = [A, B]; st.pairSource = source || "lab"; closeDrawers(); setCmpView(view || "split"); if (st.t < T0 + 300) seek(T0 + 356); } };

boot();
})();
