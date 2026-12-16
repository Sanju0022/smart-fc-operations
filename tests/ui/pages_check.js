// UI smoke test: loads every page, checks for Streamlit exceptions, JS errors and horizontal overflow.
// Start the app first:  streamlit run dashboard/app.py --server.port 8599
// Then:  node tests/ui/pages_check.js dark 1440 900 desk   (args: theme width height tag)
const { chromium } = require('playwright');
const pages = ['','how-it-works','follow-an-order','find-the-bottleneck','mission','benchmarks','overview','control-room','digital-twin','service','backlog','labour','quality','safety-people','eda','scenarios','what-if','optimiser','forecast','methods'];
const [scheme, w, h, tag] = [process.argv[2] || 'dark', +(process.argv[3]||1440), +(process.argv[4]||900), process.argv[5] || 'desk'];
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ viewport: { width: w, height: h }, colorScheme: scheme, deviceScaleFactor: 1 });
  for (const pg of pages) {
    const p = await ctx.newPage(); const errs = [];
    p.on('pageerror', e => errs.push('pageerror: ' + e.message));
    await p.goto(`http://localhost:8599/${pg}`, { waitUntil: 'networkidle' });
    await p.waitForSelector('[data-testid="stAppViewContainer"]');
    await p.waitForSelector('.fc-hero h1, [data-testid="stException"]', { timeout: 120000 }).catch(() => {});
    await p.waitForTimeout(pg === 'digital-twin' ? 4000 : 2500);
    const exc = await p.$$eval('[data-testid="stException"]', els => els.map(e => e.innerText.slice(0, 400)));
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    const title = await p.$eval('.fc-hero h1', e => e.textContent).catch(() => 'NO HERO');
    await p.screenshot({ path: `${process.env.SHOT_DIR || '.'}/app_${tag}_${scheme}_${pg || 'academy'}.png`, fullPage: true });
    console.log((pg || 'academy').padEnd(20), 'hero=', title, '| exceptions=', exc.length ? JSON.stringify(exc) : 0, '| h-overflow=', overflow, '| errs=', errs.length ? JSON.stringify(errs).slice(0, 300) : 0);
    await p.close();
  }
  await b.close();
})();
