"""Browser test of the two-way 3D Control Room (Streamlit <-> 3D component).
Start the app first:  streamlit run dashboard/app.py --server.port 8599
Then:                 python tests/ui/check_control_room.py
"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = "http://localhost:8599"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""))


def twin(pg, n=180):
    for _ in range(n):
        for f in pg.frames:
            try:
                if f.evaluate("() => !!(window.__fc && window.__fc.ready)"):
                    return f
            except Exception:
                pass
        time.sleep(1)


def wait_for(fn, timeout=150, step=1.0):
    """Poll until fn() is truthy. Software WebGL (SwiftShader) makes each Streamlit
    rerun -> component render round trip take 30-70 s here; on a GPU it is < 1 s."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return fn()


def wait_idle(pg, quiet=3, timeout=150):
    """Wait until Streamlit has not shown its 'running' indicator for `quiet` seconds."""
    end, calm = time.time() + timeout, 0
    while time.time() < end and calm < quiet:
        calm = calm + 1 if pg.locator("[data-testid=stStatusWidget]").count() == 0 else 0
        time.sleep(1)


def panel(pg):
    return [h for h in pg.locator("h3").all_inner_texts() if h.strip()]


with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    pg = b.new_page(viewport={"width": 1500, "height": 1100}, color_scheme="dark"); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL + "/control-room", timeout=240000)
    f = twin(pg); time.sleep(2)
    check("3D twin loads as a Streamlit component", f is not None and "streamlitUrl" in f.url and f.evaluate("__fc.st.mode") == "3d")
    f.evaluate("() => __fc.stEmit('select', {kind: 'zone', id: 'pick'})")
    ok = wait_for(lambda: any(h.startswith("Pick") for h in panel(pg)))
    check("3D -> Streamlit: clicking the pick zone opens the Pick drill-down", ok, str(panel(pg)[:2]))
    t_before = f.evaluate("__fc.st.t")
    pg.get_by_role("button", name="⏩ Peak backlog").click()
    ok = wait_for(lambda: f.evaluate("__fc.overlay") == "queue" and f.evaluate("__fc.st.selected && __fc.st.selected.id") == "pick"
                  and not f.evaluate("__fc.st.playing"))
    t = f.evaluate("__fc.st.t")
    check("Streamlit -> 3D: jump button moves the clock, camera target and overlay", ok and abs(t - t_before) > 60, f"t {t_before:.0f} -> {t:.0f}")
    sb = pg.locator("[data-testid=stSelectbox]").filter(has_text="Heat-map overlay")
    seen = []
    for want, code in [("Worker", "util"), ("Dispatch", "risk"), ("Queue", "queue")]:
        sb.locator("input").click(); time.sleep(1); pg.keyboard.type(want); time.sleep(0.8); pg.keyboard.press("Enter")
        wait_for(lambda: f.evaluate("__fc.overlay") == code)
        seen.append((code, f.evaluate("__fc.overlay")))
    check("Streamlit -> 3D: three successive overlay changes all reach the 3D", all(a == b_ for a, b_ in seen), str(seen))
    wait_idle(pg)
    tl = pg.locator("[data-testid=stPlotlyChart]").last; tl.scroll_into_view_if_needed(); time.sleep(2); wait_idle(pg)
    pts = tl.locator("g.points path"); k = pts.count(); bb = pts.nth(k // 2).bounding_box()
    x, y = bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2
    t0 = f.evaluate("__fc.st.t"); pg.mouse.move(x, y); time.sleep(0.5); pg.mouse.click(x, y)
    ok = wait_for(lambda: abs(f.evaluate("__fc.st.t") - t0) > 60)
    check("Streamlit -> 3D: clicking the backlog timeline moves the 3D clock", ok, f"{t0:.0f} -> {f.evaluate('__fc.st.t'):.0f}")
    check("No JavaScript errors", not errs, "; ".join(errs[:2]))
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
