"""The picture must not change style or 'breathe' while a log grows or scrolls."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from vipprofiler.store import Store, raw_dtype

PX = 1000
T0 = 1.79e9
rng = np.random.default_rng(1)


def make(layout, period):
    return Store.create(tempfile.mkdtemp(), [{"name": "V", "unit": "V"}], layout, period, {})


def add(st, n, period, k0):
    r = np.zeros(n, raw_dtype(1, st.layout))
    r["t"] = T0 + (k0 + np.arange(n)) * period
    r["w"] = period
    v = 18 + rng.normal(0, 0.05, (n, 1))
    r["v"] = v
    if st.layout == "mmm":
        r["lo"] = v - 0.05
        r["hi"] = v + 0.05
    for a in range(0, n, 997):
        st.append(r[a:a + 997])


# A) growing log, view = All: the band height must change smoothly, never collapse
for layout in ("mmm", "mean"):
    st = make(layout, 0.1)
    done, N, prev, worst = 0, 50, None, 1.0
    heights = []
    while N < 1_500_000:
        add(st, N - done, 0.1, done)
        done = N
        res = st.view(st.t_start, st.t_end, PX)
        h = float(np.median(res["hi"][:, 0].astype(float) - res["lo"][:, 0]))
        heights.append(h)
        if prev is not None and prev > 0:
            worst = min(worst, h / prev)
            assert h >= 0.8 * prev, f"{layout}: band collapsed at N={N}: {prev:.4f} -> {h:.4f}"
        assert len(res["x"]) <= 2 * PX + 4
        prev = h
        N = int(N * 1.07) + 1
    print(f"A {layout}: {len(heights)} steps, smallest step ratio {worst:.2f}, "
          f"height {heights[0]*1000:.0f} -> {heights[-1]*1000:.0f} mV   OK")


def bins(res):
    ids = np.floor(res["x"] / res["bw"]).astype(np.int64)
    return {int(i): (float(l), float(h), float(m))
            for i, l, h, m in zip(ids, res["lo"][:, 0], res["hi"][:, 0], res["mean"][:, 0])}


# B) scrolling a fixed window over recorded data: every column keeps its values
st = make("mmm", 0.1)
add(st, 400_000, 0.1, 0)
for span in (600, 3600, 6 * 3600):
    ref = None
    changed = 0
    for k in range(60):
        tb = T0 + 30_000 + k * 0.37 * span / PX          # move by a fraction of a pixel
        cur = bins(st.view(tb - span, tb, PX))
        if ref is not None:
            common = sorted(set(ref) & set(cur))[2:-2]
            changed += sum(ref[i] != cur[i] for i in common)
        ref = cur
    assert changed == 0, f"window {span}: {changed} columns changed while scrolling"
    print(f"B window {span:>6d} s: columns stable while scrolling   OK")

# C) live: fixed window following a growing log; only the newest columns may change
st = make("mmm", 0.1)
add(st, 100_000, 0.1, 0)
done = 100_000
for span in (3600, 600):
    ref, changed, total = None, 0, 0
    for k in range(80):
        add(st, 7, 0.1, done)
        done += 7
        cur = bins(st.view(st.t_end - span, st.t_end, PX))
        if ref is not None:
            common = sorted(set(ref) & set(cur))[2:-3]
            changed += sum(ref[i] != cur[i] for i in common)
            total += len(common)
        ref = cur
    assert changed == 0, f"live {span}: {changed}/{total} older columns changed"
    print(f"C live window {span:>5d} s: older columns never change   OK")

# D) the view must show the true extremes at every zoom
st = make("mean", 0.01)
r = np.zeros(300_000, raw_dtype(1, "mean"))
r["t"] = T0 + np.arange(300_000) * 0.01
r["w"] = 0.01
r["v"] = 1.0
r["v"][123_457] = 9.0
r["v"][222_222] = -5.0
st.append(r)
for span in (0.5, 5, 60, 600, 3000):
    c = T0 + 1234.57
    res = st.view(c - span / 2, c + span / 2, PX)
    assert res["hi"].max() == 9.0, span
res = st.view(st.t_start, st.t_end, PX)
assert res["hi"].max() == 9.0 and res["lo"].min() == -5.0
print("D spikes visible at every zoom   OK")
print("RENDER OK")
