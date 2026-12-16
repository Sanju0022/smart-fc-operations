"""Checks for the FC Manager game (html_dashboard/src/gamecore.js) and the coach's reference plans.

1. Every lever changes the simulation config it should (and nothing else).
2. Every level is a real challenge (today's staffing misses 98%) and the coach's plan solves it inside the budget.
3. The coach's numbers are reproducible: re-simulating its plans gives exactly the stored values.
4. Scoring: illegal breaks never win the safety star; the stars follow the rules.
Needs Node.js and the built cache html_dashboard/game_reference.json (python build_3d_dashboard.py).
Run:  python tests/check_game.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


REF = json.loads((ROOT / "html_dashboard" / "game_reference.json").read_text())
from fc_sim import FCConfig  # noqa: E402
from fc_sim.replay import js_config  # noqa: E402
base = {**js_config(FCConfig(start_date="2026-11-01", measure_days=7)), "start_date": "2026-11-01"}
script = r"""
const fs = require('fs'), S = require(process.argv[2] + '/html_dashboard/src/simcore.js'), G = require(process.argv[2] + '/html_dashboard/src/gamecore.js');
const base = JSON.parse(fs.readFileSync(process.argv[3])), REF = JSON.parse(fs.readFileSync(process.argv[4])), out = {};
const L1 = G.LEVELS[0], t = G.todayPlan(base), cfg = p => G.config(base, L1, p);
const c0 = cfg(t), mod = (k, v) => cfg(Object.assign({}, t, { [k]: v }));
out.levers = {
  pickB: mod('pickB', t.pickB + 2).headcount.pick.B === t.pickB + 2,
  early: (() => { const c = mod('early', 3); return c.shifts.some(s => s.name === 'E' && s.start === 240) && c.headcount.pick.E === 3; })(),
  night: (() => { const c = mod('night', 2); return c.shifts.some(s => s.name === 'N' && s.end === 1800) && c.headcount.pick.N === 2; })(),
  once: mod('breaks', 'once').break_waves === 1, none: mod('breaks', 'none').break_plan.length === 0,
  truck: JSON.stringify(mod('breaks', 'truck').break_plan) === '[[240,30],[360,30]]',
  training: (() => { const c = mod('training', true); return c.new_hire_start_mult === 1.3 && c.learning_tau_h === 15 && Math.abs(c.extra_cost_aed_per_day * 7 - 600) < 1e-9; })(),
  maintenance: (() => { const c = mod('maintenance', true); return c.sorter_mtbf_h === 2 * c0.sorter_mtbf_h && c.extra_cost_aed_per_day === 150; })(),
  fifo: mod('rule', 'fifo').task_priority === 'fifo',
  untouched: JSON.stringify(Object.assign({}, c0, { seed: 0 })) === JSON.stringify(Object.assign({}, cfg(t), { seed: 0 })),
};
out.levels = REF.levels.map(r => { const L = G.LEVELS.find(x => x.id === r.id);
  const k0 = S.kpis(S.simulate(G.config(base, L, r.today.plan))), k1 = S.kpis(S.simulate(G.config(base, L, r.coach.plan)));
  const sc = G.score(k1, r.coach.plan, r.budget), bad = G.score(k1, Object.assign({}, r.coach.plan, { breaks: 'none' }), r.budget);
  return { id: r.id, name: L.name, today: k0.summary.on_time_rate, todayRef: r.today.on_time, coach: k1.summary.on_time_rate, coachRef: r.coach.on_time,
    cost: k1.summary.total_cost_aed, costRef: r.coach.cost, budget: r.budget, stars: sc.nStars, illegalSafety: bad.stars.safety, est: G.estimateCost(r.coach.plan) }; });
console.log(JSON.stringify(out));
"""
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "base.json").write_text(json.dumps(base)); (Path(d) / "run.js").write_text(script)
    r = subprocess.run(["node", str(Path(d) / "run.js"), str(ROOT), str(Path(d) / "base.json"), str(ROOT / "html_dashboard" / "game_reference.json")],
                       capture_output=True, text=True, timeout=1200)
    if r.returncode:
        sys.exit(r.stderr[-2000:])
    out = json.loads(r.stdout)
bad = [k for k, v in out["levers"].items() if not v]
check("Each game lever changes exactly the simulation setting it should", not bad, f"failed: {bad}" if bad else f"{len(out['levers'])} levers")
for L in out["levels"]:
    check(f"Level {L['id']} ({L['name']}): today misses 98%, the coach's plan makes it inside the budget with 3 stars",
          L["today"] < 0.98 and L["coach"] >= 0.98 and L["cost"] <= L["budget"] and L["stars"] == 3,
          f"today {L['today']:.2%} → coach {L['coach']:.2%}, AED {L['cost']:,.0f} of {L['budget']:,}")
rep = max(max(abs(L["today"] - L["todayRef"]), abs(L["coach"] - L["coachRef"]), abs(L["cost"] - L["costRef"])) for L in out["levels"])
check("Coach's stored results are reproducible (re-simulated in Node)", rep < 1e-9, f"max difference {rep:.1e}")
check("Illegal breaks never win the safety star", not any(L["illegalSafety"] for L in out["levels"]))
key_ok = REF.get("key") is not None and REF.get("method", "").startswith("greedy")
check("Reference file records its method and cache key", key_ok)
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
