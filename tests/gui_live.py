"""Real-time live logging in 'All' view: no style flipping, steady Y range, responsive UI."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
app = QApplication(sys.argv); app.setStyle("Fusion")
from vipprofiler import theme; theme.apply_palette(app)
import tempfile as _tf
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear()
S.setValue("root", _tf.mkdtemp()); S.setValue("tour_done", "1"); S.setValue("on_start", "new")
from vipprofiler.mainwindow import MainWindow, SPANS
from vipprofiler.acquisition import DEMO, DemoSource
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 45
DemoSource.__init__.__defaults__ = (1000.0,)          # fast board: 1000 lines per second
w = MainWindow(); w.resize(1500, 900); w.show()
frame_ms, heights, yranges = [], [], []
def pump(sec, sample=False):
    e = time.time() + sec
    while time.time() < e:
        t = time.perf_counter(); app.processEvents(); d = (time.perf_counter() - t) * 1000
        if sample and d > 0.5: frame_ms.append(d)
        time.sleep(0.005)
pump(0.3)
w.left.rate.setIndex(2)                               # store 100 samples per second (min/max kept)
w.connect_device(DEMO, ""); pump(1.3)
k_all = [k for k, (t, s) in enumerate(SPANS) if s is None][0]
w.spans.button(k_all).click()
w.start_record()
t0 = time.time(); shot = 0
while time.time() - t0 < SECONDS:
    pump(0.5, True)
    ln = w.plot.lanes[0]
    st = w.cur.store
    res = st.view(st.t_start, st.t_end, ln.vb.width()) if st.count else None
    if res is not None and len(res["x"]) > 20:
        heights.append(float(np.median(res["hi"][:, 0].astype(float) - res["lo"][:, 0])))
        yr = ln.vb.viewRange()[1]; yranges.append(yr[1] - yr[0])
    if time.time() - t0 > (shot + 1) * SECONDS / 3:
        shot += 1; w.grab().save(f"{out}/live_all_{shot}.png")
st = w.cur.store
print(f"recorded {st.count:,} samples in {SECONDS:.0f} s, levels {[s.count for s in st.levels]}")
h = np.array(heights)
drops = int(np.sum(h[1:] < 0.7 * h[:-1]))
print(f"band height: {h[0]*1000:.0f} -> {h[-1]*1000:.0f} mV, sudden collapses: {drops}")
yr = np.array(yranges); flips = int(np.sum(np.abs(np.diff(yr)) > 0.2 * yr[:-1]))
print(f"Y-range changes larger than 20 %: {flips} in {len(yr)} checks")
f = np.array(frame_ms)
print(f"UI work per event-loop pass: median {np.median(f):.0f} ms, 95 % {np.percentile(f, 95):.0f} ms, max {f.max():.0f} ms")
assert drops == 0 and np.percentile(f, 95) < 120
w.stop_record(); pump(0.3)
w.grab().save(f"{out}/live_all_stopped.png")
for s in w.sessions:
    s.store and s.store.meta.__setitem__("status", "saved")
w.close()
print("LIVE OK")
