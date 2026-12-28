import os, sys, shutil, tempfile, time, math
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vipprofiler.store import Store, raw_dtype, open_archive, recoverable, F

def make(root, n=3, N=300_000, layout="mean", batch=777):
    ch = [{"name": f"c{i}", "unit": "V"} for i in range(n)]
    st = Store.create(root, ch, layout, 0.01, {})
    rng = np.random.default_rng(1)
    t0 = 1.7e9
    t = t0 + np.arange(N) * 0.01
    t[min(150_000, N//2):] += 30.0          # a gap of 30 s
    v = np.stack([np.sin(np.arange(N) / 5000.0) * 10 + rng.normal(0, 0.1, N) for _ in range(n)], 1).astype("f4")
    v[min(123_456, N-1), 1] = 99.0  # known peak
    v[min(200_001, N-2), 2] = -77.0  # known valley
    rec = np.zeros(N, raw_dtype(n, layout))
    rec["t"] = t; rec["v"] = v
    w = np.diff(t, prepend=t[0] - 0.01); w = np.minimum(w, 0.05); rec["w"] = w
    if layout == "mmm":
        rec["lo"] = v - 0.5; rec["hi"] = v + 0.5
    for a in range(0, N, batch):
        st.append(rec[a:a + batch])
    return st, rec

root = tempfile.mkdtemp()
st, rec = make(root)
print("levels:", [s.count for s in st.levels])
t, v, w = rec["t"], rec["v"].astype(float), rec["w"].astype(float)

for (a, b) in [(0, 300_000), (5, 17), (1234, 299_000), (149_990, 150_020), (40_000, 41_000)]:
    ta, tb = t[a], t[b - 1] + 1e-3
    s = st.stats(ta, tb)
    m = slice(a, b)
    for c in range(3):
        r = s["channels"][c]
        assert math.isclose(r["max"], v[m, c].max(), rel_tol=1e-6), (a, b, c, r["max"], v[m, c].max())
        assert math.isclose(r["min"], v[m, c].min(), rel_tol=1e-6)
        mean = (v[m, c] * w[m]).sum() / w[m].sum()
        assert math.isclose(r["mean"], mean, rel_tol=1e-6, abs_tol=1e-9), (r["mean"], mean)
        rms = math.sqrt((v[m, c] ** 2 * w[m]).sum() / w[m].sum())
        assert math.isclose(r["rms"], rms, rel_tol=1e-6)
        k = a + int(np.argmax(v[m, c]))
        assert r["t_max"] == t[k], (r["t_max"], t[k])
    assert s["samples"] == b - a
print("stats OK")

pk = st.peaks(1, t[0], t[-1] + 1, threshold=50)
assert pk and pk[0][0] == t[123_456] and pk[0][1] == 99.0, pk
vl = st.peaks(2, t[0], t[-1] + 1, threshold=-50, kind="min")
assert vl and vl[0][0] == t[200_001], vl
print("peaks OK", pk[:1], vl[:1])

res = st.view(t[0], t[-1], 1000)
print("view all: binned", res["binned"], "points", len(res["x"]), "gaps", int((~res["conn"]).sum()))
assert res["binned"] and 400 <= len(res["x"]) <= 1100
assert res["hi"][:, 1].max() == 99.0            # the peak survives any zoom level
assert (~res["conn"]).sum() == 1                # the 30 s hole is shown as a gap
res = st.view(t[100], t[300], 1000)
assert not res["binned"] and len(res["x"]) <= 203
print("value_at", st.value_at(t[777] + 0.001))
assert st.value_at(t[149_999] + 10) is None   # inside gap

# export
p = os.path.join(root, "x.csv")
n = st.export_csv(p, t[0], t[999] + 1e-3, [0, 2])
assert n == 1000
n2 = st.export_csv(p, t[0], t[-1] + 1, [0], avg=60)
print("csv rows", n, n2)

# archive + reopen
st.finish()
arc = os.path.join(root, "a.vip")
assert st.save_archive(arc)
st2 = open_archive(arc, os.path.join(root, "opened"))
s1 = st.stats(t[0], t[-1] + 1); s2 = st2.stats(t[0], t[-1] + 1)
assert s1["channels"][1]["max"] == s2["channels"][1]["max"]
print("archive OK", os.path.getsize(arc) // 1e6, "MB")

# crash recovery: cut the lod files and raw tail mid-record
root2 = tempfile.mkdtemp()
st3, rec3 = make(root2, N=100_003)
folder = st3.folder
st3.close()
with open(os.path.join(folder, "raw.bin"), "ab") as f: f.write(b"\x00" * 7)   # torn record
os.remove(os.path.join(folder, "lod2.bin"))
with open(os.path.join(folder, "lod1.bin"), "r+b") as f: f.truncate(1000 * st3.ndt.itemsize)
st3.meta["pid"] = 999999
st3.save_meta()
rc = recoverable(root2)
assert len(rc) == 1
st4 = Store(folder, writable=True)
print("recovered levels:", [s.count for s in st4.levels])
assert st4.count == 100_003
s = st4.stats(rec3["t"][0], rec3["t"][-1] + 1)
assert math.isclose(s["channels"][0]["max"], rec3["v"][:, 0].max(), rel_tol=1e-6)
# continue appending after recovery
more = rec3[-10:].copy(); more["t"] += 100
st4.append(more)
print("after append", st4.count, [s.count for s in st4.levels])
back = st4.raw.read(st4.count - 10, st4.count)
assert np.array_equal(back["t"], more["t"]) and np.array_equal(back["v"], more["v"]), "records misaligned"
assert os.path.getsize(os.path.join(folder, "raw.bin")) == st4.count * st4.rdt.itemsize
assert st4.t_end == more["t"][-1]

# mmm layout
st5, rec5 = make(tempfile.mkdtemp(), layout="mmm", N=50_000)
s = st5.stats(rec5["t"][0], rec5["t"][-1] + 1)
assert math.isclose(s["channels"][1]["max"], 99.5, rel_tol=1e-6)
print("mmm OK")

# speed: 5M records
st6 = Store.create(tempfile.mkdtemp(), [{"name": "a", "unit": "V"}] * 3, "mean", 0.1, {})
N = 5_000_000
r = np.zeros(N, raw_dtype(3, "mean")); r["t"] = 1.7e9 + np.arange(N) * 0.1; r["w"] = 0.1
r["v"] = np.random.default_rng(0).normal(0, 1, (N, 3))
t1 = time.time()
for a in range(0, N, 50_000): st6.append(r[a:a+50_000])
print(f"append 5M: {time.time()-t1:.1f}s  disk {st6.disk_size()/1e6:.0f} MB")
t1 = time.time(); s = st6.stats(r["t"][3], r["t"][-7]); print(f"stats all 5M: {(time.time()-t1)*1000:.0f} ms")
t1 = time.time(); vv = st6.view(r["t"][0], r["t"][-1], 1500); print(f"view all: {(time.time()-t1)*1000:.1f} ms pts {len(vv['x'])}")
for span in (60, 3600, 86400, 5 * 86400):
    t1 = time.time(); vv = st6.view(r["t"][-1] - span, r["t"][-1], 1500)
    print(f"  live window {span:>6d} s: {(time.time()-t1)*1000:.1f} ms pts {len(vv['x'])} binned {vv['binned']}")
t1 = time.time(); pk = st6.peaks(0, r["t"][0], r["t"][-1], min_sep=3600); print(f"peaks: {(time.time()-t1)*1000:.0f} ms n={len(pk)}")
t1 = time.time(); Store(st6.folder); print(f"reopen: {(time.time()-t1)*1000:.0f} ms")
print("ALL OK")
