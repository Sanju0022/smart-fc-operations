// UI interaction test: chart click drill-down, 3D twin play + click, what-if run, animations toggle.
// Start the app first:  streamlit run dashboard/app.py --server.port 8599 ;  then: node tests/ui/interactions.js
const { chromium } = require('playwright');
const SP = process.cwd(); // screenshots are written to the current folder
const wait = async p => { await p.waitForSelector('.fc-hero h1, [data-testid="stException"]', { timeout: 120000 }); await p.waitForTimeout(2500); };
const exc = p => p.$$eval('[data-testid="stException"]', e => e.map(x => x.innerText.slice(0, 300)));
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: 'dark' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  // 1. Click Sat bar on the daily chart -> focus day changes, service page shows that day
  await p.goto('http://localhost:8599/overview'); await wait(p);
  const bars = p.locator('[data-testid="stPlotlyChart"]').first().locator('g.point path');
  console.log('daily bars found:', await bars.count());
  const bb = await bars.nth(5).boundingBox(); await p.mouse.click(bb.x + bb.width / 2, bb.y + 15); await p.waitForTimeout(4000);
  const focus = await p.locator('[data-testid="stSidebar"] [data-testid="stSelectbox"] input').first().inputValue();
  console.log('1 focus day after clicking Sat bar:', focus);
  await p.locator('[data-testid="stSidebarNav"] a:has-text("Service")').click(); await p.waitForTimeout(1000); await wait(p);
  const sub = await p.locator('h3').filter({ hasText: 'Hourly backlog' }).first().innerText().catch(() => 'n/a');
  console.log('   service heading:', sub, '| exceptions', (await exc(p)).length);

  // 2. Digital twin inside Streamlit: iframe renders 3D, play advances hour, click on pick station opens panel
  await p.goto('http://localhost:8599/digital-twin'); await wait(p); await p.waitForTimeout(3000);
  // 2a. full task-by-task twin (default)
  let ff = null; for (let i = 0; i < 120 && !ff; i++) { for (const fr of p.frames()) { if (await fr.evaluate(() => !!(window.__fc && window.__fc.ready)).catch(() => false)) ff = fr; } if (!ff) await p.waitForTimeout(1000); }
  console.log('2a full twin ready:', !!ff, 'mode:', ff && await ff.evaluate(() => __fc.st.mode));
  if (ff) {
    const t0 = await ff.evaluate(() => __fc.st.t); await ff.selectOption('#selSpeed', '4'); await ff.evaluate(() => { if (!__fc.st.playing) document.getElementById('btnPlay').click(); });
    await p.waitForTimeout(3000); const t1 = await ff.evaluate(() => __fc.st.t);
    await ff.selectOption('#selOverlay', 'queue'); await p.waitForTimeout(800);
    console.log('   sim minutes advanced at 4x in ~3 s:', (t1 - t0).toFixed(1), '| overlay:', await ff.evaluate(() => __fc.overlay));
  }
  // 2b. light hourly twin
  await p.getByText('Light twin (hourly)').click(); await p.waitForTimeout(5000);
  const f = p.frameLocator('iframe[title="st.iframe"], iframe').first();
  const mode = await p.frames().find(fr => fr.url().startsWith('about:') || fr.url().includes('srcdoc') || fr !== p.mainFrame())
                 ?.evaluate(() => window.__twin && window.__twin.mode).catch(() => null);
  const frames = p.frames().filter(fr => fr !== p.mainFrame());
  let tf = null; for (const fr of frames) { if (await fr.evaluate(() => !!window.__twin).catch(() => false)) tf = fr; }
  console.log('2 twin frame found:', !!tf, 'mode:', tf && await tf.evaluate(() => window.__twin.mode));
  if (tf) {
    const h0 = await tf.evaluate(() => window.__twin.getHour());
    await tf.click('#play'); await p.waitForTimeout(2000); await tf.click('#play');
    const h1 = await tf.evaluate(() => window.__twin.getHour());
    console.log('   hour before/after play:', h0, h1);
    await tf.click('button[data-cam="top"]'); await p.waitForTimeout(1200);
    // find pick station on screen by projecting: click where label "Pick" is
    const lbl = await tf.evaluate(() => { const el = [...document.querySelectorAll('.lbl')].find(e => e.textContent.startsWith('Pick'));
      const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.bottom + 30 }; });
    await tf.locator('#c').click({ position: lbl }); await p.waitForTimeout(600);
    const panel = await tf.evaluate(() => getComputedStyle(document.getElementById('panel')).display + ' | ' + document.getElementById('panel').innerText.split('\n')[0]);
    console.log('   panel after clicking pick:', panel);
    await p.screenshot({ path: SP + '/i_twin.png' });
  }

  // 3. What-if: set pickers B to 12 and run
  await p.goto('http://localhost:8599/what-if'); await wait(p);
  const sl = p.locator('[data-testid="stSlider"]').nth(1).locator('input[type="range"]');
  await sl.focus(); await sl.press('ArrowRight');
  const t0 = Date.now();
  await p.getByRole('button', { name: 'Run simulation' }).click();
  await p.waitForSelector('#kp-wi', { timeout: 180000 });
  await p.waitForTimeout(2500);
  const cards = await p.$$eval('#kp-wi .card', cs => cs.map(c => c.querySelector('.lab').innerText + ': ' + c.querySelector('.val').innerText + ' (' + c.querySelector('.sub').innerText + ')'));
  console.log('3 what-if ran in', ((Date.now() - t0) / 1000).toFixed(1), 's'); cards.forEach(c => console.log('   ', c));
  console.log('   exceptions', (await exc(p)).length);
  await p.screenshot({ path: SP + '/i_whatif.png', fullPage: false });

  // 4. Animations off -> KPI shows final value immediately
  await p.goto('http://localhost:8599/overview'); await wait(p);
  await p.locator('[data-testid="stSidebar"] [data-testid="stCheckbox"], [data-testid="stSidebar"] label:has-text("Animations")').first().click();
  await p.waitForTimeout(2500);
  const v = await p.$eval('#kp-ov .val', e => e.textContent);
  console.log('4 first KPI with animations off:', v);
  console.log('page errors:', errs.length ? errs : 0);
  await b.close();
})();
