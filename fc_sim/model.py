"""
Smart FC — discrete-event simulation of a fulfillment center (SimPy).

Flow
  Inbound : truck arrives -> dock door -> unload -> receive (damage check) -> stow
  Outbound: order arrives -> released to the floor (WMS wave every 15 min) -> pick -> pack
            (pick-error check, pack QC) -> sort -> stage (a dispatch associate moves the package into
            its truck lane) -> loaded on the carrier truck at the next cut-off

Orders are standard or express (express: tighter promise, and picked first when two orders
are promised to the same truck). Each order has lines (SKU, quantity); every SKU has a fixed
storage location (aisle, side, bay, level) chosen by ABC slotting: fast movers nearest the
pick induction at waist height.

Workers are individual processes that pull tasks from a station queue only
during their shift. A task started just before shift end is finished
(recorded as overtime). All random values for an order/carton are drawn up
front from separate random streams, so changing staffing in a scenario does
not change the demand or the task times (common random numbers).

Realism layer (Phase 11)
  * breaks   : every worker takes the break plan of config.break_plan, in waves (legal 5-hour limit is a KPI)
  * absence  : each rostered worker-day is a no-show with probability absence_rate
  * new hires: a share of positions starts slow and error-prone and improves with hours on the floor
  * sorter   : random jams stop the sorter; no sort task can start until the jam is cleared
Absence and new-hire draws come from a random stream per POSITION (role, shift, slot), and jams from their own
stream, so adding a worker in a scenario does not change anybody else's attendance or the jam times.
"""
from __future__ import annotations

import bisect
import itertools
import math

import numpy as np
import simpy

from .config import FCConfig

OUTBOUND_STAGES = ("pick", "pack", "sort", "stage")
INBOUND_STAGES = ("receive", "stow")
ROLES = OUTBOUND_STAGES + INBOUND_STAGES
ROLE_CODE = {"stage": "SG"}   # worker-id prefix (stage and stow would both give "ST")


def lognormal(rng: np.random.Generator, mean, cv, size=None):
    """Lognormal draw parameterised by its mean and coefficient of variation."""
    sigma = math.sqrt(math.log(1.0 + cv * cv))
    mu = np.log(mean) - 0.5 * sigma * sigma
    return rng.lognormal(mu, sigma, size)


class FCSimulation:
    def __init__(self, cfg: FCConfig):
        self.cfg = cfg
        ss = np.random.SeedSequence(cfg.seed)
        # 6 independent streams; children 0-4 are identical to earlier versions (SeedSequence.spawn is index-based),
        # the 6th (staging times) was added with the staging station so older draws are unchanged
        s_demand, s_proc, s_quality, s_inbound, s_attr, s_stage, s_equip = ss.spawn(7)
        self.rng_stage = np.random.default_rng(s_stage)
        self.rng_equip = np.random.default_rng(s_equip)      # sorter jams (7th stream)
        self.rng_demand = np.random.default_rng(s_demand)
        self.rng_proc = np.random.default_rng(s_proc)
        self.rng_quality = np.random.default_rng(s_quality)
        self.rng_inbound = np.random.default_rng(s_inbound)
        self.rng_attr = np.random.default_rng(s_attr)

        self.env = simpy.Environment()
        self.queues = {r: simpy.PriorityStore(self.env) for r in ROLES}
        self.docks = simpy.Resource(self.env, capacity=cfg.dock_doors)
        self._seq = itertools.count()

        self.staged: list[int] = []     # order ids sorted and waiting for a truck

        # output records
        self.orders: dict[int, dict] = {}
        self.order_lines: list[dict] = []
        self.skus: list[dict] = []
        self.cartons: dict[int, dict] = {}
        self.inbound_trucks: list[dict] = []
        self.outbound_trucks: list[dict] = []
        self.tasks: list[dict] = []
        self.shift_log: list[dict] = []
        self.break_log: list[dict] = []
        self.jams: list[tuple[float, float]] = []   # sorter down (start, end)
        self._jam_starts: list[float] = []
        self.positions: list[dict] = []             # one row per worker position (new hire or not)

    # ------------------------------------------------------------------ helpers
    def _all_cutoffs(self):
        c = self.cfg
        return [d * 1440 + m for d in range(c.total_days + 1) for m in c.cutoffs_min]

    def _promised_cutoff(self, t, lead=None):
        target = t + (self.cfg.min_lead_time_min if lead is None else lead)
        for ct in self._cutoff_list:
            if ct >= target:
                return ct
        raise ValueError("ran out of cut-offs")

    def _priority(self, item: dict):
        if item["entity_type"] == "order" and self.cfg.task_priority == "cutoff":
            # earliest promised truck first; on the same truck express goes first, then oldest order
            return (item["promise_key"], 0 if item["express"] else 1, item["created_min"], next(self._seq))
        return (self.env.now, next(self._seq))  # FIFO

    def _enqueue(self, stage, entity_type, entity_id, attempt, duration, outcome, **extra):
        item = {
            "entity_type": entity_type, "entity_id": entity_id, "stage": stage,
            "attempt": attempt, "duration": float(duration), "outcome": outcome,
            "queued_min": self.env.now, **extra,
        }
        self.queues[stage].put(simpy.PriorityItem(self._priority(item), item))

    # ------------------------------------------------------------- demand gen
    def _generate_orders(self):
        c = self.cfg
        w = np.array(c.hourly_weights, dtype=float)
        w = w / w.sum()
        start_wd = np.datetime64(c.start_date).astype("datetime64[D]").item().weekday()
        times = []
        for d in range(c.arrival_days):
            mult = c.weekday_multiplier[(start_wd + d) % 7]
            if c.day_multiplier is not None:
                mult *= c.day_multiplier[min(d, len(c.day_multiplier) - 1)]
            for h in range(24):
                n = self.rng_demand.poisson(c.base_orders_per_day * mult * w[h])
                times.extend(d * 1440 + h * 60 + self.rng_demand.uniform(0, 60, n))
        times = np.sort(np.array(times))
        n = len(times)

        units = np.minimum(self.rng_demand.geometric(c.units_geometric_p, n), c.max_units_per_order)
        pick_mean = c.pick_base_min + c.pick_per_unit_min * units
        pack_mean = c.pack_base_min + c.pack_per_unit_min * units
        pick_t = lognormal(self.rng_proc, pick_mean[:, None], c.pick_cv, (n, 2))
        pack_t = lognormal(self.rng_proc, pack_mean[:, None], c.pack_cv, (n, 2))
        sort_t = lognormal(self.rng_proc, c.sort_mean_min, c.sort_cv, n)
        pick_err_u = self.rng_quality.random(n)           # wrong pick if u < error rate of the picker (decided at pick time)
        pack_def = self.rng_quality.random(n) < c.pack_defect_rate
        stage_t = lognormal(self.rng_stage, c.stage_mean_min, c.stage_cv, n)

        # ---- order attributes and lines (own stream, so demand/process draws are unaffected)
        ra = self.rng_attr
        if not self.skus:
            self._generate_skus()
        pop = self._sku_p
        express = ra.random(n) < c.express_share
        n_lines = 1 + ra.binomial(units - 1, c.lines_extra_p)
        sku_draw = ra.choice(len(pop), size=int(n_lines.sum()), p=pop)
        rel = c.release_interval_min
        k = 0
        for i in range(n):
            t = float(times[i])
            u, nl = int(units[i]), int(n_lines[i])
            qty = 1 + ra.multinomial(u - nl, [1.0 / nl] * nl) if nl > 1 else np.array([u])
            lines: dict[int, int] = {}
            for j in range(nl):                      # duplicate SKU in one order -> one line, summed quantity
                sk = int(sku_draw[k]) + 1; k += 1
                lines[sk] = lines.get(sk, 0) + int(qty[j])
            zones = {self.skus[sk - 1]["zone"] for sk in lines}
            weight = sum(q * self.skus[sk - 1]["weight_kg"] for sk, q in lines.items())
            for ln, (sk, q) in enumerate(lines.items(), start=1):
                self.order_lines.append({"order_id": i + 1, "line_no": ln, "sku_id": sk, "quantity": q})
            ex = bool(express[i])
            self.orders[i + 1] = {
                "order_id": i + 1, "created_min": t, "sim_day": int(t // 1440),
                "units": u, "order_priority": "express" if ex else "standard",
                "order_type": "single_unit" if u == 1 else "multi_unit",
                "order_lines": len(lines), "total_weight_kg": round(weight, 3),
                "warehouse_zone": zones.pop() if len(zones) == 1 else "MULTI",
                "released_min": float(math.ceil(t / rel - 1e-9) * rel) if rel > 0 else t,
                "promised_cutoff_min": float(self._promised_cutoff(t, c.express_lead_time_min if ex else None)),
                "had_pick_error": False, "had_pack_defect": bool(pack_def[i]), "_err_u": float(pick_err_u[i]),
                "_pick_t": pick_t[i], "_pack_t": pack_t[i], "_sort_t": float(sort_t[i]), "_stage_t": float(stage_t[i]),
                "pick_attempts": 0, "pack_attempts": 0,
                "ready_min": None, "ship_min": None, "ship_truck_id": None,
            }

    def _generate_skus(self):
        """SKU master: popularity ~ 1/rank^s, weight per SKU, and ABC slotting into the rack layout."""
        c, ra = self.cfg, self.rng_attr
        r = np.arange(1, c.n_skus + 1, dtype=float)
        pop = r ** -c.sku_popularity_s
        pop /= pop.sum()
        self._sku_p = pop
        cum = np.cumsum(pop)
        weight = lognormal(ra, c.sku_weight_kg_mean, c.sku_weight_cv, c.n_skus)
        # pick faces: aisle 1 has racks on its right only, the last aisle on its left only, the others both
        faces = [(a, sd) for a in range(1, c.n_aisles + 1) for sd in ("L", "R")
                 if not (a == 1 and sd == "L") and not (a == c.n_aisles and sd == "R")]
        level_cost = {1: 1.0, 2: 0.0, 3: 0.3, 4: 1.5}          # waist / chest height is fastest to pick from
        bins = [(a, sd, b, lv) for a, sd in faces for b in range(1, c.n_bays + 1) for lv in range(1, c.n_levels + 1)]
        # bay n_bays is next to the pick induction; travel ~ distance along the aisle + across aisles
        bins.sort(key=lambda x: (c.n_bays - x[2]) * 3.0 + abs(x[0] - (c.n_aisles + 1) / 2) * 1.5 + level_cost.get(x[3], 1.0) * 2.0
                  + 1e-3 * (x[0] * 100 + (x[1] == "R") * 10 + x[3]))
        for i in range(c.n_skus):                         # rank 1 -> best bin, rank 2 -> 2nd best, ... then round again
            a, sd, b, lv = bins[i % len(bins)]
            self.skus.append({"sku_id": i + 1, "popularity_rank": i + 1, "demand_share": float(pop[i]),
                              "velocity_class": "A" if cum[i] <= 0.5 else ("B" if cum[i] <= 0.8 else "C"),
                              "weight_kg": round(float(weight[i]), 3), "zone": c.zone_of_aisle[a - 1],
                              "aisle": a, "side": sd, "bay": b, "level": lv,
                              "location": f"{c.zone_of_aisle[a - 1]}{a:02d}-{sd}-{b:02d}-{lv}"})

    def _order_arrivals(self):
        for oid, o in self.orders.items():            # orders are in creation order, so releases are too
            wait = o["released_min"] - self.env.now
            if wait > 0:
                yield self.env.timeout(wait)
            self._send_to_pick(o, attempt=1)

    @staticmethod
    def _okeys(o):
        return {"promise_key": o["promised_cutoff_min"], "created_min": o["created_min"],
                "express": o["order_priority"] == "express"}

    def _send_to_pick(self, o, attempt):
        o["pick_attempts"] = attempt
        self._enqueue("pick", "order", o["order_id"], attempt, o["_pick_t"][attempt - 1], "ok", **self._okeys(o))

    # ------------------------------------------------------------- inbound gen
    def _generate_inbound(self):
        c = self.cfg
        cid = itertools.count(1)
        tid = itertools.count(1)
        lo, hi = c.inbound_window_min
        slots = np.linspace(lo, hi, c.inbound_trucks_per_day)
        for d in range(c.arrival_days):
            for s in slots:
                sched = d * 1440 + float(s)
                arr = max(d * 1440, sched + self.rng_inbound.normal(0, c.truck_lateness_sd_min))
                k = int(self.rng_inbound.integers(c.cartons_per_truck[0], c.cartons_per_truck[1] + 1))
                truck = {
                    "truck_id": next(tid), "scheduled_min": sched, "arrival_min": float(arr),
                    "sim_day": d, "cartons": k,
                    "unload_min": float(lognormal(self.rng_inbound, c.unload_min_per_carton * k, c.unload_cv)),
                    "dock_start_min": None, "dock_end_min": None,
                }
                rec = lognormal(self.rng_inbound, c.receive_mean_min, c.receive_cv, k)
                stow = lognormal(self.rng_inbound, c.stow_mean_min, c.stow_cv, k)
                dmg = self.rng_inbound.random(k) < c.damage_rate
                truck["_carton_ids"] = []
                for j in range(k):
                    i = next(cid)
                    self.cartons[i] = {
                        "carton_id": i, "truck_id": truck["truck_id"], "damaged": bool(dmg[j]),
                        "_rec_t": float(rec[j]), "_stow_t": float(stow[j]),
                        "available_min": None, "received_min": None, "stowed_min": None,
                    }
                    truck["_carton_ids"].append(i)
                self.inbound_trucks.append(truck)
        self.inbound_trucks.sort(key=lambda t: t["arrival_min"])

    def _truck_process(self, truck):
        yield self.env.timeout(truck["arrival_min"] - self.env.now)
        with self.docks.request() as req:
            yield req
            truck["dock_start_min"] = self.env.now
            yield self.env.timeout(truck["unload_min"])
            truck["dock_end_min"] = self.env.now
        for i in truck["_carton_ids"]:
            ct = self.cartons[i]
            ct["available_min"] = self.env.now
            self._enqueue("receive", "carton", i, 1, ct["_rec_t"],
                          "damaged" if ct["damaged"] else "ok")

    def _inbound_arrivals(self):
        for truck in self.inbound_trucks:
            self.env.process(self._truck_process(truck))
        yield self.env.timeout(0)

    # ------------------------------------------------------------- equipment
    def _generate_jams(self):
        """Sorter jams: exponential running time between jams, lognormal time to clear (own random stream)."""
        c, r = self.cfg, self.rng_equip
        if not c.sorter_mtbf_h or c.sorter_mtbf_h <= 0:
            return
        lo, hi = c.sorter_hours
        for d in range(c.total_days):
            t, end = d * 1440 + lo, d * 1440 + hi
            while True:
                t += float(r.exponential(c.sorter_mtbf_h * 60))
                if t >= end:
                    break
                dur = float(lognormal(r, c.sorter_mttr_min, c.sorter_mttr_cv))
                self.jams.append((t, t + dur))
                t += dur
        self._jam_starts = [a for a, _ in self.jams]

    def _sorter_free_at(self, t):
        """Time the sorter can take a new package if asked at time t (t itself when it is running)."""
        i = bisect.bisect_right(self._jam_starts, t) - 1
        if i >= 0 and self.jams[i][1] > t:
            return self.jams[i][1]
        return t

    # ------------------------------------------------------------- people
    def _position_profile(self, role, shift_name, k):
        """New-hire flag and daily attendance for one position, from its own random stream (stable across scenarios)."""
        c = self.cfg
        rng = np.random.default_rng([c.seed, 7919, ROLES.index(role), ord(shift_name[0]), k])
        new_hire = bool(rng.random() < c.new_hire_share)
        start_h = float(rng.random() * c.new_hire_start_hours_max)
        absent = rng.random(c.total_days) < c.absence_rate
        return new_hire, start_h, absent

    def _speed_mult(self, new_hire, hours):
        c = self.cfg
        if not new_hire:
            return 1.0, 1.0
        if c.new_hire_cycle_h > 0:
            hours = hours % c.new_hire_cycle_h               # turnover: the position gets a new person every cycle
        f = math.exp(-hours / c.learning_tau_h)
        return 1.0 + (c.new_hire_start_mult - 1.0) * f, 1.0 + (c.new_hire_error_mult - 1.0) * f

    def _break_offsets(self, k):
        c = self.cfg
        wave = k % max(1, c.break_waves)
        return [(off + wave * c.break_wave_offset_min, ln) for off, ln in c.break_plan]

    # ------------------------------------------------------------- routing
    def _route(self, task):
        now = self.env.now
        if task["entity_type"] == "carton":
            ct = self.cartons[task["entity_id"]]
            if task["stage"] == "receive":
                ct["received_min"] = now
                if not ct["damaged"]:
                    self._enqueue("stow", "carton", ct["carton_id"], 1, ct["_stow_t"], "ok")
            else:
                ct["stowed_min"] = now
            return

        o = self.orders[task["entity_id"]]
        st = task["stage"]
        if st == "pick":
            # pack attempt 1 after a wrong pick = short check, then reject back to pick
            if o["had_pick_error"] and task["attempt"] == 1:
                self._enqueue("pack", "order", o["order_id"], 1, self.cfg.pick_error_check_min,
                              "reject_pick_error", **self._okeys(o))
                o["pack_attempts"] = 1
            else:
                self._send_to_pack(o)
        elif st == "pack":
            if task["outcome"] == "reject_pick_error":
                self._send_to_pick(o, attempt=2)
            elif task["outcome"] == "repack":
                self._send_to_pack(o, force_ok=True)
            else:
                self._enqueue("sort", "order", o["order_id"], 1, o["_sort_t"], "ok", **self._okeys(o))
        elif st == "sort":
            self._enqueue("stage", "order", o["order_id"], 1, o["_stage_t"], "ok", **self._okeys(o))
        elif st == "stage":
            o["ready_min"] = now                     # in its truck lane, ready to load
            self.staged.append(o["order_id"])

    def _send_to_pack(self, o, force_ok=False):
        o["pack_attempts"] += 1
        good_packs_done = o["pack_attempts"] - (1 if o["had_pick_error"] else 0)
        repack = o["had_pack_defect"] and good_packs_done == 1 and not force_ok
        idx = 0 if good_packs_done == 1 else 1
        self._enqueue("pack", "order", o["order_id"], o["pack_attempts"], o["_pack_t"][idx],
                      "repack" if repack else "ok", **self._okeys(o))

    # ------------------------------------------------------------- workers
    def _worker(self, worker_id, role, shift, k=0, day_counts=None):
        env, q, c = self.env, self.queues[role], self.cfg
        new_hire, start_h, absent = self._position_profile(role, shift.name, k)
        self.positions.append({"worker_id": worker_id, "role": role, "shift": shift.name, "slot": k + 1, "new_hire": int(new_hire)})
        breaks_rel = self._break_offsets(k)
        hours_on_floor = start_h if new_hire else 0.0
        for day in range(c.total_days):
            if day_counts is not None and k >= day_counts[min(day, len(day_counts) - 1)]:
                continue                                   # this worker is not rostered on this day
            s = day * 1440 + shift.start_min
            e = day * 1440 + shift.end_min
            if env.now < s:
                yield env.timeout(s - env.now)
            speed, err_mult = self._speed_mult(new_hire, hours_on_floor)
            row = {"worker_id": worker_id, "role": role, "shift": shift.name, "shift_day": day,
                   "scheduled_start_min": s, "scheduled_end_min": e, "present": 1, "new_hire": int(new_hire),
                   "speed_mult": round(speed, 4), "busy_min": 0.0, "tasks_done": 0, "overtime_min": 0.0,
                   "break_min": 0.0, "blocked_min": 0.0, "max_stretch_min": 0.0}
            if absent[day]:
                row["present"] = 0
                self.shift_log.append(row)
                continue
            pending = [(s + off, ln) for off, ln in breaks_rel if off < shift.end_min - shift.start_min]
            busy = blocked = brk = 0.0
            tasks_done = 0
            last_end = s
            stretch_start, max_stretch = s, 0.0
            while env.now < e:
                if pending and env.now >= pending[0][0] - 1e-9:      # break due: take it now (task in hand already finished)
                    planned, ln = pending.pop(0)
                    max_stretch = max(max_stretch, env.now - stretch_start)
                    b0 = env.now
                    yield env.timeout(ln)
                    self.break_log.append({"worker_id": worker_id, "role": role, "shift": shift.name, "shift_day": day,
                                           "planned_start_min": planned, "start_min": b0, "end_min": env.now})
                    brk += ln
                    stretch_start = env.now
                    continue
                limit = min(e, pending[0][0]) if pending else e
                get = q.get()
                yield get | env.timeout(max(0.0, limit - env.now))
                if not get.triggered:
                    get.cancel()
                    if env.now >= e - 1e-9:
                        break
                    continue                                     # break time reached while waiting for work
                task = get.value.item
                if role == "sort":                               # sorter jammed: put the package back, wait until it runs
                    free = self._sorter_free_at(env.now)          # again, then take the most urgent one (priority kept)
                    if free > env.now:
                        q.put(get.value)
                        wait = min(free, e) - env.now
                        blocked += wait
                        yield env.timeout(wait)
                        continue
                dur = task["duration"] * speed
                if role == "pick" and task["entity_type"] == "order" and task["attempt"] == 1:
                    o = self.orders[task["entity_id"]]
                    o["had_pick_error"] = o["_err_u"] < c.pick_error_rate * err_mult
                start = env.now
                yield env.timeout(dur)
                end = env.now
                busy += end - start
                tasks_done += 1
                last_end = end
                self.tasks.append({
                    "entity_type": task["entity_type"], "entity_id": task["entity_id"],
                    "stage": role, "attempt": task["attempt"], "outcome": task["outcome"],
                    "worker_id": worker_id, "shift": shift.name, "shift_day": day,
                    "queued_min": task["queued_min"], "start_min": start, "end_min": end,
                })
                self._route(task)
            max_stretch = max(max_stretch, max(last_end, e) - stretch_start)
            hours_on_floor += (e - s - brk) / 60.0
            row.update(busy_min=busy, tasks_done=tasks_done, overtime_min=max(0.0, last_end - e),
                       break_min=brk, blocked_min=blocked, max_stretch_min=max_stretch)
            self.shift_log.append(row)

    def _dispatcher(self):
        for ct in self._cutoff_list:
            if ct > self.cfg.total_days * 1440:
                break
            yield self.env.timeout(ct - self.env.now)
            loaded = self.staged
            self.staged = []
            tid = len(self.outbound_trucks) + 1
            late = express = 0
            for oid in loaded:
                o = self.orders[oid]
                o["ship_min"] = self.env.now
                o["ship_truck_id"] = tid
                late += o["promised_cutoff_min"] < ct
                express += o["order_priority"] == "express"
            self.outbound_trucks.append({"truck_id": tid, "cutoff_min": float(ct), "sim_day": int(ct // 1440),
                                         "lane": self.cfg.cutoffs_min.index(int(ct % 1440)) + 1,
                                         "packages": len(loaded), "express_packages": int(express),
                                         "late_packages": int(late)})

    # ------------------------------------------------------------- run
    def run(self):
        c = self.cfg
        self._cutoff_list = self._all_cutoffs()
        self._generate_orders()
        self._generate_inbound()
        self._generate_jams()
        self.env.process(self._order_arrivals())
        self.env.process(self._inbound_arrivals())
        self.env.process(self._dispatcher())
        for role, by_shift in c.headcount.items():
            by_day = (c.headcount_by_day or {}).get(role)
            for sh in c.shifts:
                if by_day is not None:                      # day-by-day roster (staffing optimiser)
                    counts = list(by_day.get(sh.name, [0]))
                    n = max(counts) if counts else 0
                else:
                    counts, n = None, by_shift.get(sh.name, 0)   # a role may not work every shift
                for k in range(n):
                    wid = f"{ROLE_CODE.get(role, role[:2].upper())}-{sh.name}-{k + 1:02d}"
                    self.env.process(self._worker(wid, role, sh, k, counts))
        self.env.run(until=c.total_days * 1440 + 1)
        return self
