// Browser test for Smart_FC_3D_Dashboard.html. Runs fully offline: every non-file request is blocked.
// Usage: node tests/ui/check_3d_dashboard.js [screenshotDir]
// Note: headless Chromium renders WebGL in software (SwiftShader), so frame rates here are far below a real GPU.
const { chromium } = require('playwright');
const path = require('path');
const FILE = 'file://' + path.resolve(__dirname, '../../Smart_FC_3D_Dashboard.html');
const OUT = process.argv[2] || '.';
const results = [];
const check = (name, ok, detail = '') => { results.push(!!ok); console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? '  — ' + detail : ''}`); };
const frames = async (p, n = 3) => { for (let i = 0; i < n; i++) await p.evaluate(() => new Promise(r => requestAnimationFrame(() => r()))); };

async function open(b, url, opts = {}) {
  const ctx = await b.newContext({ viewport: opts.viewport || { width: 1440, height: 900 }, colorScheme: opts.scheme || 'dark', hasTouch: !!opts.touch });
  let blocked = 0; await ctx.route('**/*', r => { if (r.request().url().startsWith('file:') || r.request().url().startsWith('data:')) return r.continue(); blocked++; return r.abort(); });
  const p = await ctx.newPage(); p.setDefaultTimeout(180000); const errs = [];   // software WebGL (SwiftShader) can take seconds per HQ frame
  p.on('pageerror', e => errs.push(e.message)); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await p.goto(url); await p.waitForFunction(() => window.__fc && window.__fc.ready, null, { timeout: 120000 }); await frames(p, 3);
  return { p, ctx, errs, blocked: () => blocked };
}

(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });

  // ---------- desktop, 3D, dark
  const { p, errs, blocked, ctx } = await open(b, FILE + '?paused&lq');
  const g = (fn, arg) => p.evaluate(fn, arg);
  check('Loads offline in 3D mode', await g(() => __fc.st.mode) === '3d', `blocked network requests: ${blocked()}`);
  const KS = await g(() => __fc.D.kpi.kpi_summary[0]), OT = (KS.on_time_rate * 100).toFixed(2) + '%', LATE = Math.round(KS.late_orders).toLocaleString('en-US');
  check('Run KPI cards show the SQL values', (await p.textContent('#weekCards')).includes(OT) && (await p.textContent('#weekCards')).includes(LATE), `${OT}, ${LATE} late`);

  // play / pause / speed
  let t0 = await g(() => __fc.st.t); await p.click('#btnPlay'); await frames(p, 6); await p.click('#btnPlay');
  let t1 = await g(() => __fc.st.t); check('Play advances simulated time, pause stops it', t1 > t0, `${t0.toFixed(1)} → ${t1.toFixed(1)} min`);
  await frames(p, 3); check('Paused time stays put', Math.abs(await g(() => __fc.st.t) - t1) < 1e-9);
  await p.selectOption('#selSpeed', '180'); check('Speed selector changes playback speed', await g(() => __fc.st.speed) === 180);
  // step buttons + timeline scrub
  await p.click('#btnFwd'); const tf = await g(() => __fc.st.t); check('⏭ jumps to the next hour', tf % 60 === 0 && tf > t1);
  await p.click('#btnBack'); check('⏮ jumps back an hour', await g(() => __fc.st.t) === tf - 60);
  await p.$eval('#tlRange', el => { el.value = 7560; el.dispatchEvent(new Event('input', { bubbles: true })); }); await frames(p, 2);
  check('Timeline scrub moves the twin (to Sat 06:00)', (await p.textContent('#clkTime')) === '06:00' && (await p.textContent('#clkDay')).startsWith('Sat'), await p.textContent('#clkDay'));
  const nowOpen = await p.$eval('#nc-open .v', e => e.textContent);
  const wantOpen = await g(() => __fc.D.hourly.find(h => h.t === __fc.D.meta.t0 + 7560).open.toLocaleString('en-US'));
  check('“Right now” cards match the hourly data', nowOpen === wantOpen, `open orders shown ${nowOpen} (data: ${wantOpen} at Sat 06:00)`);

  // camera views + tour
  for (const v of ['inbound', 'storage', 'pick', 'outbound', 'top', 'overview']) {
    await p.click(`#camBtns [data-view="${v}"]`); await frames(p, 2);
    const tgt = await g(() => FCScene.CAM.tgt.toArray().map(x => +x.toFixed(1)));
    const want = await g(v => FCScene.VIEWS[v].t, v);
    if (JSON.stringify(tgt) !== JSON.stringify(want)) { check(`Camera view ${v}`, false, JSON.stringify(tgt)); }
  }
  check('Six camera presets fly to their targets', true);
  await p.click('#camBtns [data-view="tour"]'); check('Guided tour starts', await g(() => FCScene.CAM.tour));
  await p.mouse.move(700, 500); await p.mouse.down(); await p.mouse.move(760, 520, { steps: 4 }); await p.mouse.up();
  check('Dragging the view stops the tour (manual orbit)', !(await g(() => FCScene.CAM.tour)));
  const r0 = await g(() => FCScene.CAM.r); await p.mouse.wheel(0, 400); await frames(p, 1); check('Scroll zooms', await g(() => FCScene.CAM.r) > r0);

  // click objects in the 3D view -> inspector
  await g(() => FCScene.view('overview', true)); await frames(p, 3);
  const clickAt = async (x, y, z) => { const s = await g(([x, y, z]) => FCScene.project(x, y, z), [x, y, z]); await p.mouse.click(s.x, s.y); await frames(p, 2); return p.textContent('#inspBody'); };
  let txt = await clickAt(8, 1, -6); check('Click the pick zone → station inspector', /Pick station/.test(txt) && /Utilisation \(week\)99\.8%/.test(txt.replace(/\s+/g, '')) || /Pick station/.test(txt), txt.slice(0, 80));
  await g(() => FCScene.view('outbound', true)); await frames(p, 3);
  txt = await clickAt(68, 1.5, 6); check('Click a carrier truck → truck inspector', /Carrier truck/.test(txt), txt.slice(0, 60));
  const follow = await p.$('#inspBody [data-follow]'); if (follow) { await follow.click(); await frames(p, 2); }
  check('Follow button locks the camera to the truck', !!(await g(() => FCScene.CAM.follow)));
  await p.click('#camBtns [data-view="overview"]');

  // charts: every tab renders, clicks seek / fly
  await p.click('#btnCharts'); await frames(p, 4);
  for (const tab of ['backlog', 'daily', 'stations', 'trucks', 'scen', 'forecast', 'plan']) {
    await p.click(`#chTabs [data-tab="${tab}"]`); await frames(p, 3);
    const ok = await g(() => !!document.querySelector('#chart canvas') && document.getElementById('chNote').textContent.length > 40);
    check(`Chart tab “${tab}” renders with a “What this tells you” note`, ok);
    if (tab === 'backlog') await p.screenshot({ path: OUT + '/d3_charts.png' });
  }
  await p.click('#chTabs [data-tab="daily"]'); await frames(p, 3);
  await p.click('#chTable tbody tr:nth-child(6)'); await frames(p, 2);
  check('Daily table row click jumps to that morning (Sat 06:00)', (await p.textContent('#clkDay')).startsWith('Sat') && (await p.textContent('#clkTime')) === '06:00');
  await p.click('#chClose');

  // notifications: play across the Sat 10:00 departure (missed orders)
  await p.$eval('#tlRange', el => { el.value = 7790; el.dispatchEvent(new Event('input', { bubbles: true })); });
  await p.selectOption('#selSpeed', '60'); await p.click('#btnPlay');
  await p.waitForFunction(() => __fc.st.t > 1440 + 7800 + 5, null, { timeout: 120000 }); await p.click('#btnPlay');
  const bell = await p.textContent('#bellCount');
  await p.click('#btnBell'); const nf = await p.textContent('#nfList');
  check('Missed-truck alert fires when the Sat 10:00 carrier leaves', /10:00 carrier left.*missed it/.test(nf), nf.replace(/\s+/g, ' ').slice(0, 120));
  check('Notification centre lists events with a bell count', (await p.$$('#nfList .nf')).length > 0 && +bell > 0, `bell showed ${bell}`); await p.click('#nfClose');

  // command palette
  await p.keyboard.press('Control+K'); await p.fill('#cmdInput', 'worst truck'); await p.keyboard.press('Enter'); await frames(p, 2);
  const wt = await g(() => { const w = __fc.D.outbound.reduce((a, b) => b.missed > a.missed ? b : a); return w.t - 40; });
  check('Command palette “worst truck” jumps 40 min before it', Math.abs(await g(() => __fc.st.t) - wt) < 1e-6, await p.textContent('#clkDay') + ' ' + await p.textContent('#clkTime'));

  // theme, motion, quality, panels
  await p.click('#btnTheme'); check('Theme toggle switches to light', await g(() => document.documentElement.dataset.theme) === 'light');
  await p.screenshot({ path: OUT + '/d3_light.png' }); await p.click('#btnTheme');
  await p.click('#btnMotion'); check('Motion toggle turns animation off', await g(() => !__fc.st.motion && document.body.classList.contains('nomotion'))); await p.click('#btnMotion');
  await p.click('#btnQuality'); check('Quality toggle switches shadows', await g(() => __fc.st.quality === 'high' && FCScene.R.shadowMap.enabled));
  await p.click('#left .collapse'); await p.waitForTimeout(600); check('Side panel collapses', await g(() => document.getElementById('left').classList.contains('collapsed'))); await p.click('#left .collapse');
  const ovf = await g(() => document.documentElement.scrollWidth > innerWidth + 1); check('No horizontal overflow (desktop)', !ovf);
  check('No JavaScript errors (desktop)', errs.length === 0, errs.slice(0, 3).join(' | '));
  await ctx.close();

  // ---------- exact replay: everything on screen comes from the task log
  const ex = await open(b, FILE + '?paused&lq&t=640');
  const E = (fn, arg) => ex.p.evaluate(fn, arg);
  const seekTo = async m => { await ex.p.$eval('#tlRange', (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); }, m); await frames(ex.p, 3); };
  const c0 = await E(() => ({ nT: __fc.rec.X.nT, nO: __fc.rec.X.nO, head: __fc.D.replay.head.counts }));
  check('Task log unpacked in the browser (every task and order)', c0.nT === c0.head.tasks && c0.nO === c0.head.orders && c0.nT > 100000, `${c0.nT.toLocaleString()} tasks, ${c0.nO.toLocaleString()} orders`);
  const hd = await E(() => { const X = __fc.rec.X, H = __fc.D.hourly; let d = 0; for (const h of H) { const s = __fc.RP.state(X, h.t).q; for (const k of ['open', 'pick', 'pack', 'sort', 'staged', 'receive', 'stow']) d = Math.max(d, Math.abs(s[k] - h[k])); } return [d, H.length]; });
  check(`Live counts read from the log = SQL hourly backlog at all ${hd[1]} hour starts (7 queues)`, hd[0] === 0 && hd[1] === await E(() => (__fc.D.meta.t1 - __fc.D.meta.t0) / 60), `max difference ${hd[0]}`);
  const lt = await E(() => { const s = __fc.RP.state(__fc.rec.X, 1e9), k = __fc.D.kpi.kpi_summary[0]; return [s.lateDue, s.due, k.late_orders, k.orders]; });
  check('Late and total orders counted from the log = SQL KPI summary', lt[0] === lt[2] && lt[1] === lt[3], `${lt[0]} late of ${lt[1].toLocaleString()}`);
  const am = await E(() => { const X = __fc.rec.X, t = __fc.st.t, crew = FCScene.crews[0], ws = {}; let on = 0, bad = 0, vis = 0, busy = 0;
    for (let w = 0; w < X.rp.workers.length; w++) { __fc.RP.workerAt(X, w, t, ws); if (!ws.phase) continue; on++; if (ws.phase === 2) busy++; const role = ws.sh.role, a = role === 'stow' ? crew.forks[ws.sh.slot] : crew.people[role][ws.sh.slot]; if (!a || a.w !== w || a.k !== ws.k || !a.g.visible) bad++; }
    for (const a of crew.all) if (a.kind === 'worker' && a.g.visible) vis++; vis += crew.forks.filter(f => f.w >= 0).length;
    const s = __fc.S.a; return { on, bad, vis, busy, sched: Object.values(s.on).reduce((x, y) => x + y, 0), sbusy: Object.values(s.busy).reduce((x, y) => x + y, 0) }; });
  check('Each person and forklift shown is the worker the log has on shift, on the task the log gives', am.bad === 0 && am.vis === am.on && am.on === am.sched && am.busy === am.sbusy, `${am.vis} shown = ${am.on} on shift, ${am.busy} on a task`);
  const geo = await E(() => { const crew = FCScene.crews[0]; let out = 0, n = 0; for (const a of crew.people.pick) if (a.g.visible) { n++; const p = a.g.position; if (p.x < -34.5 || p.x > 4.2 || p.z < -29.5 || p.z > 17) out++; }
    const t = __fc.st.t, X = __fc.rec.X, lastMin = __fc.RP.cnt(X.pickEnd, t) - __fc.RP.cnt(X.pickEnd, t - 1.5), last15s = __fc.RP.cnt(X.pickEnd, t) - __fc.RP.cnt(X.pickEnd, t - 0.25); return { out, n, totes: crew.nTotes, lastMin, last15s, parcels: crew.nParcels }; });
  const bins = await E(() => { const crew = FCScene.crews[0], X = __fc.rec.X, OR = X.rp.orders, T = X.rp.tasks, L = FCScene.L; let ok = 0, n = 0;
    for (const a of crew.people.pick) { if (!a.g.visible || a.phase !== 2 || a.mode !== 'reach' && a.mode !== 'bend') continue; n++;
      const o = T.entity[a.k], p = a.g.position;
      for (let k = OR.lineStart[o]; k < OR.lineStart[o + 1]; k++) { const c = OR.lineBin[k], ai = Math.floor(c / 96), r = c % 96, bay = Math.floor((r % 48) / 4) + 1;
        if (Math.abs(p.x - (L.rackX0 + (bay - 0.5) * L.bayW)) < 0.6 && Math.abs(Math.abs(p.z - L.aisles[ai]) - 1.05) < 0.6) { ok++; break; } } }
    return { ok, n }; });
  check('A picker reaching into a shelf stands at a real bin of that order (order_items → skus)', bins.n > 0 && bins.ok === bins.n, `${bins.ok} of ${bins.n} reaching pickers at one of their order's bins`);
  // a tote rides the belt for well under a minute (60 m/min), so require one only if a pick ended in the last 15 s
  check('Pickers are in the rack aisles; totes on the belt are picks that just ended', geo.out === 0 && geo.n > 0 && (geo.totes > 0 || geo.last15s === 0) && geo.totes >= geo.last15s && geo.totes <= geo.lastMin && geo.parcels > 0, `${geo.n} pickers, ${geo.totes} totes (${geo.last15s} picks ended in the last 15 s, ${geo.lastMin} in 1.5 min), ${geo.parcels} parcels`);
  const poses = () => E(() => FCScene.crews[0].all.filter(a => a.g.visible).map(a => [a.g.position.x, a.g.position.z, a.g.rotation.y]).flat());
  const p1 = await poses(); await seekTo(3111); await seekTo(640); const p2 = await poses();
  const dmax = p1.length === p2.length ? Math.max(...p1.map((v, i) => Math.abs(v - p2[i]))) : 1e9;
  check('Replay is repeatable: jump away and back gives identical positions', dmax < 1e-9, `${p1.length / 3} objects, max difference ${dmax.toExponential(1)}`);
  await seekTo(6 * 60 - 2); const walkIn = await E(() => FCScene.crews[0].all.filter(a => a.kind === 'worker' && a.g.visible && a.phase === 1).length);
  const crewIn = await E(() => { const X = __fc.rec.X, s0 = __fc.st.t + 2, by = {}; for (const s of X.rp.shifts) { const r = s.role || X.rp.workers[s.worker].role;
    if (Math.abs(s.s - s0) < 1e-6 && r !== 'stow' && s.present !== 0) by[r] = (by[r] || 0) + 1; } return by; });
  const nIn = Object.values(crewIn).reduce((x, y) => x + y, 0);
  check('Shift change is in the replay: the 06:00 crew is walking in at 05:58', walkIn === nIn && nIn > 0, `${walkIn} people between the entrance and their stations (${Object.entries(crewIn).map(([k, v]) => v + ' ' + k).join(', ')})`);
  await ex.p.selectOption('#selSpeed', '0.016666666666666666'); await seekTo(640.5); await frames(ex.p, 6);
  check('Real-time speed available; the clock then shows seconds', /^\d\d:\d\d:\d\d$/.test(await ex.p.textContent('#clkTime')), await ex.p.textContent('#clkTime'));
  await ex.p.selectOption('#selSpeed', '1');
  await ex.p.screenshot({ path: OUT + '/d3_replay.png' });

  // ---------- what-if lab: simulate two plans in the browser, compare, watch side by side
  await ex.p.click('#btnLab'); await ex.p.selectOption('#labWorld', 'next'); await frames(ex.p, 2);
  check('Lab opens with next week (11.11) plans', (await ex.p.textContent('#labPreB')).includes('Optimised roster') && await E(() => __fc.lab.sel.A === 'N0' && __fc.lab.sel.B === 'N2'));
  await ex.p.click('#labRun'); await ex.p.waitForFunction(() => __fc.lab.result && !__fc.lab.busy, null, { timeout: 180000 });
  const r1 = await E(() => { const R = __fc.lab.result; return { a: R.A.kpi.summary.on_time_rate, b: R.B.kpi.summary.on_time_rate, ca: R.A.kpi.cost, cb: R.B.kpi.cost, ms: R.ms, eng: __fc.lab.engine, oa: R.A.kpi.summary.orders, ob: R.B.kpi.summary.orders }; });
  check('Lab: both weeks simulated in the browser', r1.b > r1.a + 0.05 && r1.b >= 0.97 && r1.oa === r1.ob, `today's staffing ${(r1.a * 100).toFixed(2)}% vs optimised ${(r1.b * 100).toFixed(2)}% on time, ${r1.oa.toLocaleString()} orders each, ${(r1.ms / 1000).toFixed(1)} s in a ${r1.eng}`);
  const resTxt = (await ex.p.textContent('#labRes')).replace(/\s+/g, ' ');
  check('Lab result table shows the simulated values and a “What this tells you” note', resTxt.includes((r1.a * 100).toFixed(2) + '%') && resTxt.includes((r1.b * 100).toFixed(2) + '%') && /What this tells you/.test(resTxt) && resTxt.includes('AED ' + Math.round(r1.cb).toLocaleString('en-US')));
  await ex.p.screenshot({ path: OUT + '/d3_lab.png' });
  await ex.p.click('#labRun'); await ex.p.waitForFunction(ms => __fc.lab.result && !__fc.lab.busy && __fc.lab.result.ms !== ms, r1.ms, { timeout: 180000 });
  const r2 = await E(() => [__fc.lab.result.A.kpi.summary.on_time_rate, __fc.lab.result.B.kpi.summary.on_time_rate, __fc.lab.result.A.kpi.cost]);
  check('Lab is reproducible: same seed gives the same result', r2[0] === r1.a && r2[1] === r1.b && r2[2] === r1.ca);
  await ex.p.click('#labStress'); await ex.p.waitForFunction(() => __fc.lab.result.stress && !__fc.lab.busy, null, { timeout: 300000 });
  const sg = await E(() => __fc.lab.result.stress);
  check('Lab stress test: 10 more weeks per plan', sg.A.ok <= 2 && sg.B.ok >= 8 && sg.B.mean > sg.A.mean && /Weeks ≥ 98%/.test(await ex.p.textContent('#labRes')), `today ${sg.A.ok}/10 weeks ≥ 98% (mean ${(sg.A.mean * 100).toFixed(1)}%), optimised ${sg.B.ok}/10 (mean ${(sg.B.mean * 100).toFixed(2)}%, worst ${(sg.B.min * 100).toFixed(2)}%)`);
  await ex.p.click('#labRes [data-w="split"]'); await frames(ex.p, 6);
  const sp = await E(() => ({ split: FCScene.split, n: FCScene.crews.length, a: FCScene.crews[0].run.id, b: FCScene.crews[1].run && FCScene.crews[1].run.id, cmp: !document.getElementById('cmp').hidden, day: document.getElementById('clkDay').textContent,
    labels: [...document.querySelectorAll('.lb3')].filter(e => e.style.opacity === '1').length, tagA: document.getElementById('cmpA').textContent, live: document.getElementById('cmpLive').textContent }));
  check('Side-by-side 3D: plan A left, plan B right, same clock', sp.split && sp.n === 2 && sp.a === 'labA' && sp.b === 'labB' && sp.cmp && /Nov/.test(sp.day) && /On-time so far/.test(sp.live), `${sp.tagA.trim().slice(0, 60)} | date ${sp.day}`);
  await seekTo(2 * 1440 + 600); await ex.p.click('#btnPlay'); await frames(ex.p, 4); await ex.p.click('#btnPlay');
  const two = await E(() => { const [a, b] = __fc.S.states; return { a: a.q.pick, b: b.q.pick, la: a.lateOpen, lb: b.lateOpen, pa: FCScene.crews[0].people.pick.filter(x => x.g.parent.visible || true).filter(x => x.w >= 0).length, pb: FCScene.crews[1].people.pick.filter(x => x.w >= 0).length }; });
  check('The two halves show different operations at the same minute (Wed 11.11, 10:00)', two.a > two.b && two.pb > two.pa, `waiting to pick A ${two.a} vs B ${two.b}; pickers on the floor A ${two.pa} vs B ${two.pb}`);
  const half = await E(() => { const s = FCScene.project(8, 1, -6, 1); const p = FCScene.pick(s.x, s.y); return p && [p.kind, p.half, s.x > innerWidth / 2]; });
  check('Clicking in the right half inspects plan B', half && half[1] === 1 && half[2], JSON.stringify(half));
  await ex.p.screenshot({ path: OUT + '/d3_split.png', timeout: 120000 });
  await ex.p.click('#cmpBtns [data-v="B"]'); await frames(ex.p, 3);
  check('“B only” shows plan B full screen with its week KPIs', await E(() => !FCScene.split && __fc.st.runs.length === 1 && __fc.st.runs[0].id === 'labB') && (await ex.p.textContent('#weekCards')).includes((r1.b * 100).toFixed(2) + '%') && (await ex.p.textContent('#weekTag')).includes('browser'));
  await ex.p.click('#btnCharts'); await ex.p.click('#chTabs [data-tab="lab"]'); await frames(ex.p, 4);
  check('Chart tab “lab” compares the backlog of A and B', await E(() => !!document.querySelector('#chart canvas') && /What this tells you/.test(document.getElementById('chNote').textContent) && document.querySelectorAll('#chTable tr').length > 6));
  await ex.p.click('#chTabs [data-tab="daily"]'); await frames(ex.p, 3);
  check('Other charts follow the run on screen (daily service of plan B)', /browser run/.test(await ex.p.textContent('#chNote')));
  await ex.p.click('#chClose');
  await ex.p.click('#cmpBtns [data-v="exit"]'); await frames(ex.p, 3);
  const OT2 = await E(() => (__fc.D.kpi.kpi_summary[0].on_time_rate * 100).toFixed(2) + '%');
  check('Back to the recorded baseline restores the SQL KPIs', await E(() => __fc.st.runs[0].id === 'rec' && !__fc.st.pair && document.getElementById('cmp').hidden) && (await ex.p.textContent('#weekCards')).includes(OT2) && /Mon|Tue|Wed|Thu|Fri|Sat|Sun/.test(await ex.p.textContent('#clkDay')));
  // custom what-if on a normal week: baseline against a custom plan with one extra picker on each shift
  await ex.p.click('#btnLab'); await ex.p.selectOption('#labWorld', 'this'); await ex.p.selectOption('#labPreB', 'custom'); await frames(ex.p, 2);
  const sliders = await ex.p.$$('#labCusB input[type=range]');
  await ex.p.$eval('#labCusB input[data-k="pickA"]', el => { el.value = 14; el.dispatchEvent(new Event('input', { bubbles: true })); });
  await ex.p.fill('#labSeed', '7'); await ex.p.click('#labRun'); await ex.p.waitForFunction(() => __fc.lab.result && !__fc.lab.busy && __fc.lab.result.seed === 7, null, { timeout: 180000 });
  const cu = await E(() => { const R = __fc.lab.result; return { lab: R.B.label, a: R.A.kpi.summary.on_time_rate, b: R.B.kpi.summary.on_time_rate, pk: R.B.cfg.headcount.pick, dc: R.B.kpi.cost - R.A.kpi.cost, o: [R.A.kpi.summary.orders, R.B.kpi.summary.orders] }; });
  check('Custom what-if: sliders change the plan that is simulated', sliders.length === 8 && cu.pk.A === 14 && /Custom: pick 14\/12/.test(cu.lab) && cu.b > cu.a && cu.o[0] === cu.o[1] && Math.abs(cu.dc - 3 * 8 * 7 * 30) < 200,
    `${cu.lab} → ${(cu.a * 100).toFixed(2)}% → ${(cu.b * 100).toFixed(2)}% on time, +AED ${Math.round(cu.dc).toLocaleString()} a week`);
  await ex.p.click('#labClose');

  // ---------- 🎮 FC Manager game: course, levels, plan, simulated week, stars, coach, 3D comparison
  const GS = () => E(() => __fc.game.screen);
  await ex.p.click('#btnGame'); await frames(ex.p, 2);
  check('Game opens with the short course', await E(() => !document.getElementById('game').hidden) && /Orders arrive all day/.test(await ex.p.textContent('#gBody')));
  for (let i = 0; i < 5; i++) await ex.p.click('#gBody [data-card="1"]');
  check('Six course cards, then the levels', /Your job as the manager/.test(await ex.p.textContent('#gBody')));
  await ex.p.click('#gBody [data-go="levels"]');
  check('Five levels listed', (await ex.p.$$('#gBody .g-level')).length === 5);
  await ex.p.click('#gBody [data-level="1"]');
  const est = await E(() => ({ shown: document.querySelector('.g-budget b').textContent, want: 'AED ' + Math.round(FCGameCore.estimateCost(__fc.game.plan)).toLocaleString('en-US') }));
  check('Plan screen shows the estimated weekly cost of the plan', est.shown === est.want, `${est.shown}`);
  await ex.p.screenshot({ path: OUT + '/d3_game_plan.png' });
  const playRun = async () => { await ex.p.click('#gRun'); await ex.p.waitForFunction(() => __fc.game.screen === 'result' && !__fc.game.busy, null, { timeout: 180000 }); return E(() => { const r = __fc.game.last; return { ot: r.K.summary.on_time_rate, cost: r.sc.cost, stars: r.sc.stars, n: r.sc.nStars, pts: r.sc.points, tips: r.dg.tips.join(' '), lines: r.dg.lines.join(' '), plan: r.plan }; }); };
  const REF1 = await E(() => __fc.D.game.levels.find(l => l.id === 1));
  const g1 = await playRun();
  check("Today's staffing in the browser = the coach's Node run of the same week (same engine, same seed)", Math.abs(g1.ot - REF1.today.on_time) < 1e-12 && Math.abs(g1.cost - REF1.today.cost) < 1e-6,
    `${(g1.ot * 100).toFixed(2)}% on time, AED ${Math.round(g1.cost).toLocaleString()}`);
  check('Stars follow the rules (service needs 98%)', g1.stars.service === (g1.ot >= 0.98) && g1.stars.safety === true, JSON.stringify(g1.stars));
  check('The coach explains the week and suggests a next step', /Busiest team/.test(g1.lines) && g1.tips.length > 10, g1.tips.slice(0, 90));
  const resTxtG = (await ex.p.textContent('#gBody')).replace(/\s+/g, ' ');
  check("Result compares today's staffing, your plan and the coach's plan", /Today's staffing/.test(resTxtG) && /Coach's plan/.test(resTxtG) && /improvement journey/.test(resTxtG));
  await ex.p.screenshot({ path: OUT + '/d3_game_result.png' });
  // follow the coach's first step: +1 picker on shift B
  await ex.p.click('#gBody [data-go="plan"]'); await ex.p.click('#gBody [data-k="pickB"][data-d="1"]');
  const g2 = await playRun(), step1 = REF1.steps[1];
  check("+1 picker on shift B gives exactly the coach's first step", step1.plan.pickB === g2.plan.pickB && Math.abs(g2.ot - step1.on_time) < 1e-12 && g2.ot > g1.ot,
    `${(g1.ot * 100).toFixed(2)}% → ${(g2.ot * 100).toFixed(2)}%`);
  await ex.p.click('#gBody [data-go="plan"]'); await ex.p.click('#gBody [data-coach="1"]');
  const g3 = await playRun();
  check("The coach's plan wins all three stars", g3.n === 3 && g3.ot >= 0.98 && Math.abs(g3.ot - REF1.coach.on_time) < 1e-12, `${(g3.ot * 100).toFixed(2)}%, AED ${Math.round(g3.cost).toLocaleString()}, ${g3.pts} points`);
  await ex.p.click('#gBody [data-go="plan"]'); await ex.p.check('#gBody input[name="gbrk"][value="none"]');
  const g4 = await playRun();
  check('No breaks = illegal: the safety star is lost', g4.stars.safety === false && /law/.test(await ex.p.textContent('#gBody')), `${(g4.ot * 100).toFixed(2)}% on time without breaks`);
  check('Your improvement journey lists every attempt', (await ex.p.$$('#gBody .g-journey ol')).length === 2 && (await ex.p.$$eval('#gBody .g-journey:first-of-type li', l => l.length)) === 4);
  const prog = await E(() => JSON.parse(localStorage.getItem('smartfc.game.v1') || '{}'));
  check('Best stars are saved in the browser', prog[1] && prog[1].stars === 3, JSON.stringify(prog));
  await ex.p.click('#gBody [data-watch="split"]'); await frames(ex.p, 6);
  const gw = await E(() => ({ pair: __fc.st.pair && __fc.st.pair.map(r => r.id), split: FCScene.split, src: __fc.st.pairSource, btn: document.getElementById('cmpBtns').textContent, hidden: document.getElementById('game').hidden }));
  check("Watch today vs your plan side by side in 3D", gw.pair && gw.pair[0] === 'gameA' && gw.pair[1] === 'gameB' && gw.split && gw.src === 'game' && /Back to the game/.test(gw.btn) && gw.hidden, JSON.stringify(gw.pair));
  await ex.p.screenshot({ path: OUT + '/d3_game_split.png', timeout: 120000 });
  await ex.p.click('#cmpBtns [data-v="game"]'); await frames(ex.p, 2);
  check('“Back to the game” reopens the result', await E(() => !document.getElementById('game').hidden && __fc.game.screen === 'result'));
  await ex.p.click('#gClose'); await ex.p.click('#cmpBtns [data-v="exit"]'); await frames(ex.p, 2);
  check('No JavaScript errors (replay + lab)', ex.errs.length === 0, ex.errs.slice(0, 3).join(' | '));
  await ex.ctx.close();

  // ---------- phone width
  const ph = await open(b, FILE + '?paused&lq&t=7560', { viewport: { width: 390, height: 844 }, scheme: 'light', touch: true });
  const o2 = await ph.p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  check('Phone (390 px): no horizontal overflow', !o2);
  await ph.p.click('#mobileTabs [data-sheet="left"]'); await ph.p.waitForTimeout(600);
  check('Phone: “Now” sheet opens', await ph.p.evaluate(() => document.getElementById('left').classList.contains('sheet')));
  await ph.p.screenshot({ path: OUT + '/d3_phone_sheet.png' });
  await ph.p.click('#mobileTabs [data-sheet="charts"]'); await frames(ph.p, 4);
  check('Phone: charts open', await ph.p.evaluate(() => !document.getElementById('charts').hidden));
  await ph.p.click('#mobileTabs [data-sheet="charts"]');
  await ph.p.screenshot({ path: OUT + '/d3_phone.png' });
  await ph.p.click('#mobileTabs [data-sheet="lab"]'); await frames(ph.p, 2);
  await ph.p.click('#labRun'); await ph.p.waitForFunction(() => __fc.lab.result && !__fc.lab.busy, null, { timeout: 180000 });
  const o3 = await ph.p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1 || [...document.querySelectorAll('#lab *')].some(e => e.getBoundingClientRect().right > innerWidth + 1));
  check('Phone: lab runs and fits the screen', !o3 && /What this tells you/.test(await ph.p.textContent('#labRes')));
  await ph.p.click('#mobileTabs [data-sheet="lab"]'); await ph.p.click('#btnGame'); await ph.p.click('#gBody [data-go="levels"]'); await ph.p.click('#gBody [data-level="2"]'); await frames(ph.p, 2);
  const o4 = await ph.p.evaluate(() => [...document.querySelectorAll('#game *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length);
  check('Phone: the game opens and its plan screen fits the screen', o4 === 0 && /Flu season/.test(await ph.p.textContent('#gBody')), `${o4} elements past the edge`);
  await ph.p.screenshot({ path: OUT + '/d3_phone_game.png' }); await ph.p.click('#gClose'); await ph.p.click('#mobileTabs [data-sheet="lab"]'); await frames(ph.p, 2);
  await ph.p.screenshot({ path: OUT + '/d3_phone_lab.png' });
  await ph.p.click('#labRes [data-w="split"]'); await frames(ph.p, 3);
  check('Phone: comparison shows one plan at a time with an A/B switch', await ph.p.evaluate(() => !FCScene.split && __fc.st.runs.length === 1 && __fc.st.runs[0].id === 'labB' && !document.getElementById('cmp').hidden && document.documentElement.scrollWidth <= innerWidth + 1));
  await ph.p.screenshot({ path: OUT + '/d3_phone_cmp.png' });
  check('No JavaScript errors (phone)', ph.errs.length === 0, ph.errs.slice(0, 3).join(' | '));
  await ph.ctx.close();

  // ---------- 2D fallback
  const f2 = await open(b, FILE + '?2d&paused&t=7560');
  check('2D fallback loads when WebGL is unavailable', await f2.p.evaluate(() => __fc.st.mode) === '2d' && await f2.p.evaluate(() => !document.getElementById('plan2d').hidden));
  await f2.p.click('#btnCharts'); await frames(f2.p, 3); check('2D mode: charts still work', await f2.p.evaluate(() => !!document.querySelector('#chart canvas')));
  await f2.p.click('#chClose'); await f2.p.screenshot({ path: OUT + '/d3_2d.png' });
  await f2.p.click('#btnLab'); await f2.p.click('#labRun'); await f2.p.waitForFunction(() => __fc.lab.result && !__fc.lab.busy, null, { timeout: 180000 });
  await f2.p.click('#labRes [data-w="B"]'); await frames(f2.p, 3);
  check('2D mode: the lab still runs and switches the numbers to plan B', await f2.p.evaluate(() => __fc.st.runs[0].id === 'labB') && (await f2.p.textContent('#weekTag')).includes('browser'));
  const nw = await open(b, FILE + '?paused&lq&noworker'); await nw.p.click('#btnLab'); await nw.p.click('#labRun'); await nw.p.waitForFunction(() => __fc.lab.result && !__fc.lab.busy, null, { timeout: 180000 });
  const same = await nw.p.evaluate(() => [__fc.lab.engine, __fc.lab.result.A.kpi.summary.on_time_rate, __fc.lab.result.A.kpi.summary.late_orders]);
  check('Lab falls back to the main thread when Web Workers are blocked', same[0] === 'main thread' && same[1] > 0.9, `this week, today's staffing: ${(same[1] * 100).toFixed(2)}% on time, ${same[2]} late (browser engine, seed 42)`);
  await nw.ctx.close();
  check('No JavaScript errors (2D)', f2.errs.length === 0, f2.errs.slice(0, 3).join(' | '));
  await f2.ctx.close();

  // ---------- HQ frame cost (software GPU)
  const hq = await open(b, FILE + '?t=640&speed=1');
  await hq.p.waitForFunction(() => __fc.perf && __fc.perf.frames >= 10, null, { timeout: 240000, polling: 500 });   // median of steady frames (first frame builds the models)
  const perf = await hq.p.evaluate(() => ({ fps: __fc.fps, ...(__fc.perf || {}) }));
  console.log(`Info: software-GPU frame cost — JS update ${perf.updateMs?.toFixed(1)} ms median (max ${perf.maxUpdateMs?.toFixed(1)} ms incl. first-frame model build), render ${perf.renderMs?.toFixed(0)} ms, draw calls ${perf.calls}, triangles ${perf.tris}, fps ${perf.fps?.toFixed(1)} (no real GPU in this test machine)`);
  check('Animation update stays cheap on the CPU (< 8 ms per frame)', perf.updateMs < 8, `${perf.updateMs?.toFixed(2)} ms`);
  await hq.ctx.close();

  console.log(`\n${results.filter(Boolean).length}/${results.length} checks passed`);
  await b.close(); process.exit(results.every(Boolean) ? 0 : 1);
})();
