"""Data tests: schema, keys, constraints, flow rules, the staging station, reproducibility."""
import numpy as np
import pandas as pd

from conftest import run_check


def test_phase1_data_checks():
    """31 data-quality checks (keys, FK, CHECK constraints, timestamps, priority rule, order lines, slotting, size, reproducibility)."""
    run_check("check_phase1.py")


def test_every_order_is_staged_after_sort(db):
    """Staging station: ready time = end of the 'stage' task, which starts after the sort task ends."""
    t = pd.read_sql("select entity_id, stage, start_min, end_min, queued_min from tasks where entity_type='order' and stage in ('sort','stage')", db)
    o = pd.read_sql("select order_id, ready_min from orders where ready_min is not null", db).set_index("order_id")
    srt = t[t.stage == "sort"].set_index("entity_id"); stg = t[t.stage == "stage"].set_index("entity_id")
    assert len(stg) == len(o) and set(stg.index) == set(o.index)
    assert np.allclose(stg.loc[o.index, "end_min"], o.ready_min)
    assert (stg.loc[srt.index, "queued_min"].to_numpy() >= srt.end_min.to_numpy() - 1e-9).all()


def test_release_view_is_wave_based(db):
    r = pd.read_sql("select release_wait_min from release_operations", db)
    assert (r.release_wait_min >= -1e-9).all() and (r.release_wait_min <= 15 + 1e-9).all()


def test_no_negative_or_impossible_times(db):
    k = pd.read_sql("select wait_min, duration_min, start_min, end_min, queued_min from tasks", db)
    assert (k.wait_min >= 0).all() and (k.duration_min > 0).all() and (k.end_min > k.start_min).all()
    o = pd.read_sql("select created_min, released_min, ready_min, ship_min from orders", db)
    shipped = o.ship_min.notna()
    assert (o.loc[shipped, "ship_min"] >= o.loc[shipped, "created_min"]).all()


def test_all_eleven_master_prompt_tables_exist(db):
    names = set(pd.read_sql("select name from sqlite_master where type in ('table','view')", db).name)
    need = {"orders", "order_items", "picking_operations", "packing_operations", "sorting_operations", "staging_operations",
            "dispatch_operations", "workforce", "shift_schedule", "station_capacity", "simulation_scenarios"}
    assert need <= names, need - names


def test_dataset_size_in_target(db):
    n = pd.read_sql("select count(*) n from orders where is_measured = 1", db).n[0]
    assert 50_000 <= n <= 100_000
