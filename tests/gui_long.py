"""Open a synthetic 30-day solar log (1 sample / 10 s) and take screenshots."""
import os, sys, time, math, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setStyle("Fusion")
from vipprofiler import theme; theme.apply_palette(app)
from vipprofiler.store import Store, raw_dtype
from vipprofiler.mainwindow import MainWindow
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
root = tempfile.mkdtemp()
ch = [{"name": "Panel V", "unit": "V", "color": theme.channel_color(0), "visible": True, "key": "V"},
      {"name": "Panel I", "unit": "A", "color": theme.channel_color(1), "visible": True, "key": "I"},
      {"name": "Power", "unit": "W", "color": theme.channel_color(2), "visible": True, "key": "power", "derived": True}]
st = Store.create(root, ch, "mmm", 10.0, {})
t0 = time.mktime(time.strptime("2026-10-20 00:00:00", "%Y-%m-%d %H:%M:%S"))
N = 30 * 8640
t = t0 + np.arange(N) * 10.0
hour = ((t - t0) / 3600.0) % 24
day = ((t - t0) // 86400).astype(int)
rng = np.random.default_rng(3)
cloud = np.clip(1 - 0.6 * (rng.random(30)[day]) * (np.sin((t - t0) / 1800.0) > 0.3), 0.2, 1)
sun = np.clip(np.sin((hour - 6.5) / 11 * math.pi), 0, None) * cloud
I = 0.62 * sun + rng.normal(0, 0.003, N); I = np.clip(I, 0, None)
V = np.where(sun > 0.01, 17.2 + 1.6 * np.log10(1 + 9 * sun), 0.4) + rng.normal(0, 0.02, N)
P = V * I
v = np.column_stack([V, I, P]).astype("f4")
rec = np.zeros(N, raw_dtype(3, "mmm")); rec["t"] = t; rec["v"] = v; rec["w"] = 10.0
rec["lo"] = v * 0.98; rec["hi"] = v * 1.02
for a in range(0, N, 5000): st.append(rec[a:a + 5000])
st.meta["origin"] = t0; st.meta["notes"] = "South facing, 30° tilt"; st.finish(); st.seal()
w = MainWindow(); w.resize(1600, 980); w.show()
def pump(s):
    e = time.time() + s
    while time.time() < e: app.processEvents(); time.sleep(0.01)
s = w.cur; s.store = st; s.name = "south_30deg"; w._activate(s); pump(0.5)
w.plot.zoom_all(); pump(0.4)
w.grab().save(f"{out}/l1_all.png")
w.left.opt_time.setChecked(True); pump(0.2)
w.plot.set_view(86400 * 3, 86400 * 5); pump(0.4)
w.plot.set_selection((86400 * 3 + 6 * 3600, 86400 * 3 + 19 * 3600)); pump(0.2)
w.add_measurement(); pump(0.4)
w.grab().save(f"{out}/l2_two_days_meas.png")
w.plot.set_view(86400 * 3 + 11 * 3600, 86400 * 3 + 11.5 * 3600); pump(0.3)
w.plot.show_cursor(86400 * 3 + 11.25 * 3600); pump(0.2)
w.grab().save(f"{out}/l3_zoom_cursor.png")
w.dock.show_panel(w.dock.peaks); p = w.dock.peaks
p.channel.setCurrentIndex(2); p.where.setIndex(2); p.sep.setCurrentIndex(6); p.count.setValue(40)
w.find_peaks(); pump(0.3)
w.grab().save(f"{out}/l4_daily_peaks.png")
print("peaks found:", p.tree.topLevelItemCount())
s.store.meta["status"] = "saved"
w.close()
print("LONG OK")
