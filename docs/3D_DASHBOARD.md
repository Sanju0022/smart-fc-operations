# Smart FC — 3D HTML Dashboard

`Smart_FC_3D_Dashboard.html` is one file (about 6.3 MB). Double-click it to open in Chrome, Edge, Firefox or Safari. It needs no internet and no Python: Three.js, ECharts and fflate are bundled inside it.

All data is **simulated** (see `docs/ASSUMPTIONS.md`). KPIs come from the same SQL files as the reports (`sql/*.sql`). The 3D scene replays the **full task log** of the 3-week baseline (19 Oct – 8 Nov 2026, 321,878 tasks).

## Rebuild it
```bash
python build_3d_dashboard.py      # writes Smart_FC_3D_Dashboard.html
python tests/check_3d_dashboard.py
node tests/ui/check_3d_dashboard.js [screenshotDir]   # browser test, needs Node.js + Playwright
```
Source: `html_dashboard/template.html` and `html_dashboard/src/`:

| File | Job |
|---|---|
| `scene.js` | Building, yard, racks, conveyors, lighting, sky, camera, split-screen rendering |
| `models.js` | Detailed models: articulated people (hard hat, hi-vis vest), tractor-trailers, counterbalance forklifts, pick carts, roll cages |
| `actors.js` | Exact replay: puts every person, forklift, truck, tote, parcel and pile where the task log says at minute *t* |
| `replay.js` | Indexes the task log for fast "what is happening at minute *t*" lookups (binary search, exact counts) |
| `simcore.js` | The simulation engine in JavaScript (same model as `fc_sim/model.py`, incl. breaks, no-shows, new hires and sorter jams), used by the What-if lab and the game |
| `app.js` | Timeline, panels, charts, lab, notifications, command palette, 2D fallback |
| `gamecore.js` | Game rules (levels, the plan you edit, how a plan becomes a simulation config, scoring, the coach's diagnosis) — no DOM, also used in Node |
| `game.js` | The 🎮 FC Manager game panel |

The task log is packed by `fc_sim/replay.py` (typed arrays → zlib → base64) and unpacked in the browser.

## Exact replay: what drives each object
Every moving object is a real record in the log, at its real time. Nothing is interpolated from hourly totals.

| Object | Driven by |
|---|---|
| **People** (orange = pick, green = pack, purple = sort, blue = receive) | One figure per worker who **showed up** (no-shows never walk in). They walk in through the staff entrance 4 min before their shift and leave after it. While a task runs, they do that task for exactly its logged duration. During each logged **break** they walk to the break area by the staff entrance and back (the "Break area" label counts people on a break and absences today). |
| **Sorter jams** | Red beacons flash on the sorter's corners for exactly the logged jam; the Sort label shows "JAMMED · back in N min" and sort associates wait. |
| **Pickers** | During each pick task: push the cart to the **real bin of each order line** (aisle, side, bay from `order_items` × `skus`; up to 3 stops), reach in (bend for the bottom shelf), return to the induction belt and drop the tote. |
| **Totes on the belt** | One tote per pick that just ended, released at its real end time. Red = that order later fails pack QC. |
| **Packers / parcels** | A carton grows on the bench during each pack task. When it ends, a parcel rides the sorter to the lane of the truck that will carry it. |
| **Receivers** | Carry each carton from the truck at its door to the stow buffer (damaged cartons go to the quarantine area). |
| **Forklifts** | One per stow worker. Each stow task: pick up a pallet at the buffer, drive to a rack slot, lift, put away, return. |
| **Supplier trucks** | Arrive, wait if their door is busy, reverse in, empty during the logged unloading time, and leave. |
| **Carrier trucks** | Leave at each cut-off (10:00, 14:00, 18:00, 21:30); an empty trailer backs in 20 min later. |
| **Piles** | Red totes = orders waiting to pick (1 per 10). Roll cages = staged parcels (1 per 50). Green pallets in racks = cartons stowed since the start (1 pallet = 10 cartons, more for long runs so the racks never overflow; the legend shows the number). |

**Visual only (not in the simulation):** walking routes, belt speeds, and how a task's time splits between walking and handling. The bins are real data, but pick time in the model does not depend on them.

**Checks:** live counts read from the log equal `sql/08_hourly_backlog.sql` at all 168 hour starts (difference 0). The people shown equal the workers the log has on shift. Jumping away and back gives identical positions.

## The 3D warehouse
120 m × 60 m, built in the browser from shapes and procedural textures (no image files).
- **Building:** steel portal frames, cladding, high-bay lamps, cut-away south wall, office mezzanine, staff entrance.
- **Yard:** asphalt, markings, fence, gatehouse, lamp posts.
- **Docks:** 3 inbound and 4 outbound doors with roll-up doors and red/green signal lights.
- **Storage:** 7 double rows of pallet racking, 4 levels.
- **Material flow:** induction belt, pack benches, sorter loop, chutes, 4 shipping lanes.
- **Lighting:** physically based materials, an environment map for reflections, soft shadows, and ACES tone mapping. The sun and sky follow the simulated clock.
- **LED wall:** live open orders, waiting to pick, staged, late now.

## 🎮 FC Manager game (key G)
A game for people who have never been in a warehouse. Press **🎮 Play** in the top bar.

1. **A six-card course:** orders arrive all day (the shape comes from real public Olist data) → four stations → trucks do not wait → the slowest station sets the pace → real life (breaks, no-shows, new hires, jams) → your job. Each card has a *Show me in the 3D warehouse* button.
2. **Five levels**, each a fixed simulated week (2–8 Nov, one fixed seed per level) so every attempt sees the same orders: *Your first week*, *Flu season* (8% no-shows), *Peak hiring* (30% brand-new hires, demand +10%), *Sorter trouble* (jams every ~2.5 h), *White Friday sale* (demand +10% → +50% by Friday).
3. **Your plan:** people per team and shift (pick, pack, sort, stage; plus early and night pickers), the break plan (two waves, after the trucks, everyone at once, or none — which is illegal), buddy training for new hires, sorter maintenance and the work-order rule. A live estimate of each team's workload and the weekly cost against the level's budget helps you plan before you run.
4. **Run the week:** simulated order by order in the browser (about a second, same engine as the lab).
5. **Score:** ★ service (98% on time), ★ budget, ★ safety (everyone got 1 h of breaks and nobody worked 5 h without one) and points. The **coach** explains what happened in plain words (bottleneck, worst truck and day, no-shows, jams, safety) and suggests the next change.
6. **Compare and learn:** today's staffing vs your plan vs the **coach's plan**, your improvement journey (every attempt and what you changed), the coach's own step-by-step path, and **▶ Watch today vs your plan in 3D** side by side.

**The coach's plan** is computed when the dashboard is built (`tools/game_reference.js`, cached in `html_dashboard/game_reference.json`): a greedy search in the same engine — start from today's staffing, repeatedly add the single change with the most on-time gain per dirham until 98%, then remove whatever is not needed. Every step is a full simulated week of the level. The level budget is the coach's cost + 4%, rounded up to AED 500. Stars are kept in the browser's local storage only.

## What-if lab (🧪, key L)
Simulates two plans **order by order inside your browser** (in a Web Worker, so the page stays responsive), then lets you watch them.

1. Choose the week:
   - **Normal week (2–8 Nov):** the 16 Phase 3 scenarios, simulated over one week so a browser run takes seconds.
   - **Next week (9–15 Nov, 11.11 sale):** today's staffing, +1 picker, the optimised roster (P90 or point forecast).
2. Pick plan A and plan B, or **Custom what-if…** with these sliders:
   - pickers and packers per shift
   - extra early (04–12) or night (22–06, +25% pay) pickers
   - demand change %
   - pick-time change %
   - work rule: earliest truck first, or oldest order first
3. Set a seed and press **Run both weeks** (about 2–5 s for two weeks).
4. Read the comparison table and its "What this tells you" note. **Stress test** runs 10 more weeks for each plan.
5. **Watch A and B side by side:** split screen, same camera and clock. Plan A is on the left, plan B on the right. Click either half to inspect it. **Watch A** / **Watch B** shows one plan full screen. On a phone, an A/B switch shows one plan at a time.

Both plans use the same seed, so they face exactly the same orders and task times; the difference comes from the plan.

**Honest note:** the browser engine is the Python model ported to JavaScript and checked against it (`tests/check_simcore.py`). Its random numbers are different, and the lab simulates one week while the recorded baseline covers three, so a lab run is not the recorded baseline. Compare A with B, not with the recorded baseline.

## Controls
| Control | What it does |
|---|---|
| ▶ / ❚❚, ⏮ ⏭, speed | Play the week; step an hour. Presets **0.5×, 1×, 2×, 4×** (1× = 1 simulated minute per second), then 10×, 20×, 60× (1 sim-hour/s), 180×, plus real time and 10× real time |
| Overlay (O) | Heat-map on the floor zones: **worker utilisation**, **processing capacity**, **queue congestion**, **backlog growth**, **dispatch risk**. Same green/amber/red thresholds as every Streamlit page (≤ 90% / 90–97% / > 97%; queue clear time < 30 / 30–120 / ≥ 120 min). Colours ease in and out; legend explains each mode |
| Timeline | Drag to any moment; red marks = carrier trucks that left orders behind |
| Views (1–6) | Overview, inbound docks, storage, pick & pack, sort & shipping, floor plan; **Guided tour** |
| Mouse / touch | Drag = rotate · right-drag or Shift+drag = pan · scroll/pinch = zoom · click = inspect |
| Inspector | Click a person, forklift, truck, station or the LED wall. For a person: role, shift, current task and its timing, tasks done this shift, utilisation so far. **Follow** keeps the camera on it |
| 📊 Analytics | Tabs: backlog, daily service, stations, carrier trucks, scenarios, **forecast**, **staffing plan**, **lab** — each with "What this tells you" |
| 🔔 Notifications | Carrier departures, missed trucks, backlog over 600/1,000, shift changes — click to jump |
| Ctrl+K | Command palette: jump to a day, peak backlog, worst truck, views, speed, theme |
| ◐ / 〰 / HQ / ⛶ | Theme · motion on/off (also follows reduced-motion) · graphics quality · fullscreen |
| Keys | Space play · ←/→ hour · 1–6 views · T tour · A analytics · L lab · F fps meter · Esc close |

Phone: panels become a bottom sheet (Now / Inspect / Charts / Lab). No WebGL: an automatic 2D floor plan with the same data, charts and lab.

Link options (add after `.html`): `?paused`, `?t=<minutes from Mon 00:00>`, `?speed=<sim-min per s>`, `?theme=light|dark`, `?lq` (no shadows), `?2d`, `?lab=this|next` (runs the lab on open), `?noworker`.

## Honest labels
- **Simulated**: everything in the 3D view, the "Right now" numbers, and all lab results.
- **Calculated**: the run KPIs from the SQL files (incl. express vs standard on-time).
- **Predicted / optimised**: the forecast and staffing-plan tabs (Phase 6 outputs, `reports/FORECAST_AND_STAFFING.md`).

## Known limitations
- **Frame rate was not measured on a real graphics card.** The test machine has none, so WebGL ran in software at about 0.4 frames per second. On the CPU, the animation update costs about 2–5 ms per frame (median), so a normal laptop GPU should run smoothly. If it stutters, press **HQ** to switch to LQ (no shadows).
- The first frame after loading a run takes about 70 ms, while the people and vehicle models are built.
- The file is 6.3 MB because the full 3-week task log (321,878 tasks and 115,845 order lines) is inside it. Times in it are rounded to at most 0.12 s.
- Shapes are detailed but stylised (built from primitives), not scanned or photo-real models.
- Stock does not run down when orders are picked (the model assumes stock is always available).
- In the browser stress test (10 more weeks, different random numbers from Python), the optimised next-week roster met 98% in 10 of 10 weeks (worst 99.79%), matching the Python validation (10 of 10, worst 99.84%).
- Tested in Chromium only (desktop and a 390 px phone emulation). Not tested on Safari, Firefox or real phones.

## Inside Streamlit (two-way)
The same page is written to `dashboard/components/fc_twin/index.html` by `build_3d_dashboard.py` and served as a Streamlit component
(`dashboard/twin3d.py`). When it detects `?streamlitUrl=` it sends `streamlit:componentReady`, applies each new command from Python once
(`{nonce, t, view, overlay, speed, play, select}`), and posts `streamlit:setComponentValue` with `{event, kind, id, worker, t, state}` whenever
the user clicks something, pauses, or releases the timeline. In the Control Room (`compact=True`) its side panels fold away because Streamlit shows the details.
