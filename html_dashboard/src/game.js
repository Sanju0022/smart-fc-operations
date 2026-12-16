/* Smart FC — "FC Manager" game. A short course on how a fulfilment centre works, then five levels: change the plan
   (people per team and shift, breaks, training, maintenance), simulate the week in the browser with the same engine as
   the what-if lab, get stars for service, budget and safety, read the coach's diagnosis, and watch "today vs your plan"
   side by side in 3D. Rules live in gamecore.js; the coach's reference plans are built at build time (tools/game_reference.js). */
(function () {
"use strict";
const A = window.__fc && window.__fc.api, G = window.FCGameCore, D = window.FC_DATA;
if (!A || !G || !D || !D.game) { const b = document.getElementById("btnGame"); if (b) b.hidden = true; return; }
const { $, fmt, pct, clamp, STATUS } = A;
const REF = Object.fromEntries(D.game.levels.map(l => [l.id, l])), BASE = D.game.base;
const KEY = "smartfc.game.v1";
const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } };
const save = s => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { /* storage blocked: progress lasts this visit only */ } };
const g = { screen: "intro", card: 0, level: null, plan: null, attempts: {}, today: {}, last: null, busy: false, prog: load() };
window.__fc.game = g;
const el = $("game"), body = $("gBody");
const money = v => "AED " + fmt(v);
const starStr = n => "★".repeat(n) + "☆".repeat(3 - n);
const totalStars = () => G.LEVELS.reduce((a, l) => a + ((g.prog[l.id] || {}).stars || 0), 0);
function header() { $("gStars").textContent = `${totalStars()} / ${G.LEVELS.length * 3} ★`; }

/* ------------------------------------------------------------------ open / close */
function open(screen) { el.hidden = false; $("btnGame").classList.add("on"); A.setPlay(false); if (screen) g.screen = screen; else if (g.screen === "running") g.screen = "plan"; render(); }
function close() { el.hidden = true; $("btnGame").classList.remove("on"); }
window.FCGame = { open, close, state: g };
$("btnGame").onclick = () => (el.hidden ? open() : close());
$("gClose").onclick = close; $("gHome").onclick = () => { g.screen = "levels"; render(); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && !el.hidden) close();
  if ((e.key === "g" || e.key === "G") && !/INPUT|SELECT|TEXTAREA/.test((e.target || {}).tagName || "") && !e.ctrlKey && !e.metaKey) { el.hidden ? open() : close(); } });

/* ------------------------------------------------------------------ 1. the short course */
const CARDS = [
  { i: "🛒", h: "Orders arrive all day", p: "People shop online at all hours, most between 10:00 and 22:00, and most on Monday and Tuesday. That pattern comes from real public e-commerce data (Olist); the number of orders is simulated.", v: "overview" },
  { i: "🧺 → 📦 → 🔀 → 🚚", h: "Every order visits four stations", p: "<b>Pick</b>: a picker walks the racks and collects the items. <b>Pack</b>: they are packed in a box. <b>Sort</b>: the box rides the sorter to its truck lane. <b>Stage</b>: a dispatch associate puts it on the pallet for its truck.", v: "pick", z: "pick" },
  { i: "⏰", h: "Trucks do not wait", p: "Carrier trucks leave at <b>10:00, 14:00, 18:00 and 21:30</b>. Each order is promised to one of them. If it is not on that truck, it is <b>late</b>. The goal is 98% on time.", v: "outbound", z: "ship" },
  { i: "🐢", h: "The slowest station sets the pace", p: "If pickers are busy all the time, orders queue in front of them — that station is the <b>bottleneck</b>. Adding packers then helps nobody. Find the bottleneck first.", v: "pick", z: "pick" },
  { i: "☕ 🤧 🧑‍🎓 🛠️", h: "Real life gets in the way", p: "People need <b>breaks</b> (UAE law: no more than 5 hours without one). Some <b>call in sick</b>. <b>New hires</b> are slower for their first weeks. The <b>sorter jams</b> now and then. All of that is in this simulation.", v: "outbound", z: "sort" },
  { i: "🎯", h: "Your job as the manager", p: "Choose how many people work on each team and shift, how breaks are organised, and whether to pay for training or maintenance. Then run the week. You win a star for <b>service</b> (98% on time), for staying in <b>budget</b>, and for <b>safety</b>.", v: "overview" },
];
function intro() {
  const c = CARDS[g.card], n = CARDS.length;
  return `<div class="g-intro"><div class="g-dots">${CARDS.map((_, i) => `<i class="${i === g.card ? "on" : ""}"></i>`).join("")}</div>
    <div class="g-card"><div class="g-emoji">${c.i}</div><h2>${c.h}</h2><p>${c.p}</p>
      ${c.v ? `<button class="ic wide" data-show="${g.card}">👀 Show me in the 3D warehouse</button>` : ""}</div>
    <div class="g-nav"><button class="ic wide" data-card="-1" ${g.card ? "" : "disabled"}>‹ Back</button>
      ${g.card < n - 1 ? `<button class="ic wide primary" data-card="1">Next ›</button>` : `<button class="ic wide primary" data-go="levels">Choose a level ›</button>`}
      <button class="ic wide" data-go="levels">Skip to the levels</button></div></div>`;
}

/* ------------------------------------------------------------------ 2. levels */
function levels() {
  return `<p class="g-lead">Five weeks, five problems. Each level is the same simulated week every time you play it, so you can see exactly what your changes did.</p>
    <div class="g-levels">${G.LEVELS.map(L => { const p = g.prog[L.id] || {}, R = REF[L.id];
      return `<button class="g-level" data-level="${L.id}"><span class="g-li">${L.icon}</span><b>Level ${L.id} · ${L.name}</b><small>${L.curve}</small>
        <span class="g-ls">${starStr(p.stars || 0)}${p.best ? ` · best ${fmt(p.best)} pts` : ""}</span>
        <span class="g-lm">Today's staffing: ${pct(R.today.on_time, 1)} on time · budget ${money(R.budget)}</span></button>`; }).join("")}</div>
    <div class="muted g-foot">Stars are kept in this browser only. <button class="ic" data-go="intro">Replay the short course</button></div>`;
}

/* ------------------------------------------------------------------ 3. the plan */
const stepper = (k, v, lo, hi) => `<span class="g-step"><button class="ic" data-k="${k}" data-d="-1" ${v <= lo ? "disabled" : ""} aria-label="fewer">−</button><output>${v}</output><button class="ic" data-k="${k}" data-d="1" ${v >= hi ? "disabled" : ""} aria-label="more">+</button></span>`;
function gauge(v) { const w = clamp(v, 0, 1.2) / 1.2 * 100, col = v > 0.97 ? STATUS.critical : v > 0.9 ? STATUS.warning : STATUS.good;
  return `<span class="g-gauge" title="Estimated workload"><i style="width:${w}%;background:${col}"></i></span><small style="color:${col}">${isFinite(v) ? Math.round(v * 100) + "%" : "no one!"}</small>`; }
function plan() {
  const L = G.LEVELS.find(x => x.id === g.level), R = REF[g.level], p = g.plan, est = G.estimateCost(p), load = G.estimateLoad(BASE, L, p), tries = g.attempts[g.level] || [];
  const row = r => `<tr><td>${G.ROLE_NAME[r]}</td><td>${stepper(r + "A", p[r + "A"], 1, G.LIMITS[r])}</td><td>${stepper(r + "B", p[r + "B"], 1, G.LIMITS[r])}</td><td class="g-load">${gauge(load[r])}</td></tr>`;
  const over = est > R.budget;
  return `<div class="g-plan">
    <div class="g-brief"><div class="g-li big">${L.icon}</div><div><b>Level ${L.id} · ${L.name}</b><p>${L.story}</p><p class="g-goal">🎯 ${L.goal} Budget <b>${money(R.budget)}</b> a week.</p></div></div>
    <table class="g-team"><thead><tr><th>Team</th><th>Shift A<br><small>06:00–14:00</small></th><th>Shift B<br><small>14:00–22:00</small></th><th>Estimated workload<br><small>above 90% = trouble</small></th></tr></thead>
      <tbody>${G.ROLES.map(row).join("")}
      <tr><td>Extra pickers</td><td colspan="2"><span class="g-x">Early 04:00–12:00 ${stepper("early", p.early, 0, G.LIMITS.early)}</span><span class="g-x">Night 22:00–06:00 <small>(+25% pay)</small> ${stepper("night", p.night, 0, G.LIMITS.night)}</span></td><td></td></tr></tbody></table>
    <div class="g-opts">
      <fieldset><legend>☕ Breaks</legend>${Object.entries(G.BREAKS).map(([k, b]) => `<label class="g-opt ${b.legal ? "" : "bad"}"><input type="radio" name="gbrk" value="${k}" ${p.breaks === k ? "checked" : ""}><span><b>${b.name}</b>${b.legal ? "" : ' <span class="g-badge">illegal</span>'}<small>${b.note}</small></span></label>`).join("")}</fieldset>
      <fieldset><legend>🧰 Extras</legend>
        <label class="g-opt"><input type="checkbox" data-t="training" ${p.training ? "checked" : ""}><span><b>Buddy training for new hires</b> · ${money(G.TRAINING_AED_WEEK)} / week<small>New people start faster (30% slower instead of 50%) and learn twice as quickly.</small></span></label>
        <label class="g-opt"><input type="checkbox" data-t="maintenance" ${p.maintenance ? "checked" : ""}><span><b>Sorter preventive maintenance</b> · ${money(G.MAINT_AED_DAY * 7)} / week<small>Half as many jams.</small></span></label>
        <label class="g-opt"><input type="checkbox" data-t="fifo" ${p.rule === "fifo" ? "checked" : ""}><span><b>Work oldest orders first</b><small>Instead of the order whose truck leaves first.</small></span></label>
      </fieldset></div>
    <div class="g-bar"><div class="g-budget"><span>Estimated cost <b style="color:${over ? STATUS.critical : "inherit"}">${money(est)}</b> / budget ${money(R.budget)}</span><span class="g-gauge wide"><i style="width:${clamp(est / R.budget, 0, 1.3) / 1.3 * 100}%;background:${over ? STATUS.critical : STATUS.good}"></i><em style="left:${100 / 1.3}%"></em></span></div>
      <div class="g-acts"><button class="ic wide" data-reset="1">↺ Today's staffing</button>${tries.length ? `<button class="ic wide" data-coach="1">🧑‍🏫 Load the coach's plan</button>` : ""}<button class="ic wide primary" id="gRun">▶ Run the week</button></div></div>
    <div class="muted g-foot">The workload numbers are a quick estimate to help you plan. The real answer comes from simulating the whole week, order by order (about a second).</div></div>`;
}

/* ------------------------------------------------------------------ 4. run */
async function runWeek() {
  if (g.busy) return; g.busy = true; const L = G.LEVELS.find(x => x.id === g.level), R = REF[g.level], p = Object.assign({}, g.plan);
  g.screen = "running"; render();
  const jobs = [{ key: "you", cfg: G.config(BASE, L, p) }]; if (!g.today[L.id]) jobs.push({ key: "today", cfg: G.config(BASE, L, G.todayPlan(BASE)) });
  try {
    const out = await A.simulateJobs(jobs, "full", f => { const b = $("gProg"); if (b) b.style.width = Math.round(f * 100) + "%"; });
    if (out.today) g.today[L.id] = out.today;
    const you = out.you, K = you.kpis, sc = G.score(K, p, R.budget), dg = G.diagnose(K, p, L, R.budget, sc.cost, BASE.start_date);
    const tries = g.attempts[L.id] = g.attempts[L.id] || [], prev = tries.length ? tries[tries.length - 1].plan : G.todayPlan(BASE);
    tries.push({ plan: p, on_time: K.summary.on_time_rate, cost: sc.cost, stars: sc.nStars, points: sc.points, change: G.changes(prev, p) });
    const pr = g.prog[L.id] = g.prog[L.id] || {}; pr.stars = Math.max(pr.stars || 0, sc.nStars); pr.best = Math.max(pr.best || 0, sc.points); save(g.prog);
    g.last = { level: L.id, plan: p, K, sc, dg, msg: you, cfg: jobs[0].cfg };
    g.screen = "result";
  } catch (e) { console.error(e); g.screen = "plan"; A.toast("critical", `The simulation could not run: ${String(e.message || e)}`); }
  g.busy = false; render();
}

/* ------------------------------------------------------------------ 5. result */
function result() {
  const r = g.last, L = G.LEVELS.find(x => x.id === r.level), R = REF[r.level], s = r.K.summary, sc = r.sc, T = g.today[r.level] && g.today[r.level].kpis.summary;
  const tile = (ok, h, v, sub) => `<div class="g-tile ${ok ? "ok" : "bad"}"><small>${h}</small><b>${v}</b><span>${sub}</span></div>`;
  const tries = g.attempts[r.level] || [];
  const cmp = [["Today's staffing", R.today.on_time, R.today.cost, R.today.compliance >= 0.9999], ["Your plan", s.on_time_rate, sc.cost, sc.stars.safety], ["Coach's plan", R.coach.on_time, R.coach.cost, R.coach.compliance >= 0.9999]];
  const beat = sc.stars.service && sc.stars.safety && sc.cost < R.coach.cost;
  return `<div class="g-res">
    <div class="g-top"><div class="g-bigstars" aria-label="${sc.nStars} of 3 stars">${["service", "budget", "safety"].map((k, i) => `<span class="${sc.stars[k] ? "on" : ""}" style="animation-delay:${i * 0.18}s">★</span>`).join("")}</div>
      <div><b class="g-pts">${fmt(sc.points)} points</b><div class="muted">Level ${L.id} · ${L.name} · attempt ${tries.length}${beat ? ` · <span style="color:${STATUS.good}">you beat the coach!</span>` : ""}</div></div></div>
    <div class="g-tiles">${tile(sc.stars.service, "★ Service", pct(s.on_time_rate), `${fmt(s.late_orders)} late of ${fmt(s.orders)}`)}${tile(sc.stars.budget, "★ Budget", money(sc.cost), `budget ${money(R.budget)}`)}
      ${tile(sc.stars.safety, "★ Safety", sc.legal ? (r.K.safety.break_compliance >= 0.9999 ? "All breaks taken" : pct(r.K.safety.break_compliance, 0) + " compliant") : "No breaks", sc.legal ? `longest stretch ${r.K.safety.longest_stretch_h.toFixed(1)} h (limit 5 h)` : "against UAE labour law")}</div>
    <div class="g-coach"><h4>🧑‍🏫 What happened</h4><ul>${r.dg.lines.map(x => `<li>${x}</li>`).join("")}</ul><h4>Try next</h4><ul class="tips">${r.dg.tips.map(x => `<li>${x}</li>`).join("")}</ul></div>
    <table class="cmpT g-cmp"><thead><tr><th></th><th>On time</th><th>Cost / week</th><th>Safety</th></tr></thead><tbody>${cmp.map(([n, ot, c, sf]) => `<tr><td>${n}</td><td style="color:${ot >= G.TARGET ? STATUS.good : STATUS.critical}">${pct(ot)}</td><td>${money(c)}</td><td>${sf ? "✔" : "✖"}</td></tr>`).join("")}</tbody></table>
    <details class="g-journey" open><summary>📈 Your improvement journey (${tries.length} ${tries.length > 1 ? "tries" : "try"})</summary>
      <ol>${tries.map((t, i) => `<li><b>${pct(t.on_time, 1)}</b> on time · ${money(t.cost)} · ${starStr(t.stars)} <small>${i ? t.change : "first try: " + t.change}</small></li>`).join("")}</ol></details>
    <details class="g-journey"><summary>🧭 How the coach improved today's staffing, step by step</summary>
      <ol>${R.steps.map((st, i) => `<li><b>${pct(st.on_time, 1)}</b> on time · ${money(st.cost)} <small>${i ? st.change : "start: today's staffing"}</small></li>`).join("")}</ol>
      <div class="muted">The coach tried every single change, kept the one with the most on-time gain per dirham, repeated until 98%, then removed whatever was not needed. Every step is a full simulated week — the same week you are playing.</div></details>
    <div class="g-acts"><button class="ic wide primary" data-watch="split">▶ Watch today vs your plan in 3D</button><button class="ic wide" data-go="plan">✎ Change my plan</button>
      ${L.id < G.LEVELS.length ? `<button class="ic wide" data-level="${L.id + 1}">Next level ›</button>` : `<button class="ic wide" data-go="levels">All levels</button>`}</div></div>`;
}
function watch(view) {
  const r = g.last, L = G.LEVELS.find(x => x.id === r.level), world = { start_date: BASE.start_date || D.lab.worlds[0].start_date }, today = g.today[r.level];
  if (!today) return;
  const Arun = A.labRun("gameA", `Today's staffing · level ${L.id}`, world, G.config(BASE, L, G.todayPlan(BASE)), today);
  const Brun = A.labRun("gameB", `Your plan · level ${L.id}`, world, r.cfg, r.msg);
  close(); A.watchPair(Arun, Brun, view, "game");
}

/* ------------------------------------------------------------------ render + events */
function render() {
  header();
  $("gHome").hidden = g.screen === "levels" || g.screen === "intro";
  body.innerHTML = g.screen === "intro" ? intro() : g.screen === "levels" ? levels() : g.screen === "plan" ? plan()
    : g.screen === "running" ? `<div class="g-running"><div class="g-emoji spin">⚙️</div><b>Simulating your week, order by order…</b><div class="lab-prog"><i id="gProg"></i></div></div>` : result();
  body.scrollTop = 0;
}
body.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.card) { g.card = clamp(g.card + +d.card, 0, CARDS.length - 1); render(); }
  else if (d.show !== undefined) { const c = CARDS[+d.show]; close(); A.setView(c.v); if (c.z) A.select({ kind: "zone", id: c.z }); A.toast("info", "Press <b>🎮 Play</b> (or G) to go back to the game.", { quiet: true }); }
  else if (d.go) { g.screen = d.go; render(); }
  else if (d.level) { const lv = +d.level; if (g.planLevel !== lv || !g.plan) g.plan = G.todayPlan(BASE); g.level = g.planLevel = lv; g.screen = "plan"; render(); }
  else if (d.k) { const lim = d.k === "early" || d.k === "night" ? G.LIMITS[d.k] : G.LIMITS[d.k.slice(0, -1)], lo = d.k === "early" || d.k === "night" ? 0 : 1;
    g.plan[d.k] = clamp(g.plan[d.k] + +d.d, lo, lim); render(); }
  else if (d.reset) { g.plan = G.todayPlan(BASE); render(); }
  else if (d.coach) { g.plan = Object.assign({}, REF[g.level].coach.plan); render(); }
  else if (d.watch) watch(d.watch);
  else if (b.id === "gRun") runWeek();
});
body.addEventListener("change", e => {
  const t = e.target; if (t.name === "gbrk") g.plan.breaks = t.value;
  else if (t.dataset.t === "fifo") g.plan.rule = t.checked ? "fifo" : "cutoff";
  else if (t.dataset.t) g.plan[t.dataset.t] = t.checked;
  render();
});
header();
if (new URLSearchParams(location.search).has("game")) open();
})();
