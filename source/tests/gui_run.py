"""Run the GUI offscreen with the demo source and save screenshots."""
import os, sys, time, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
app = QApplication(sys.argv)
app.setStyle("Fusion")
from vipprofiler import theme
theme.apply_palette(app)
import tempfile as _tf
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear()
S.setValue("root", _tf.mkdtemp()); S.setValue("tour_done", "1"); S.setValue("on_start", "new")
from vipprofiler.mainwindow import MainWindow
from vipprofiler.acquisition import DEMO
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(out, exist_ok=True)
w = MainWindow(); w.resize(1600, 980); w.show()
def pump(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents(); time.sleep(0.01)
pump(0.6)
w.grab().save(f"{out}/0_empty.png")
w.left.rate.setIndex(1)   # 1000/s -> every 1 ms (demo sends 100/s)
w.connect_device(DEMO, "Simulated solar panel")
pump(1.5)
w.grab().save(f"{out}/1_connected.png")
w.start_record()
pump(8)
w.grab().save(f"{out}/2_recording.png")
w.stop_record()
pump(0.5)
# selection, measurement, markers, peaks
w.plot.set_selection((2.0, 6.0)); pump(0.3)
w.add_measurement(); pump(0.3)
w.add_markers(); pump(0.3)
w.grab().save(f"{out}/3_measure.png")
w.dock.show_panel(w.dock.markers); pump(0.3)
w.grab().save(f"{out}/4_markers.png")
w.dock.show_panel(w.dock.peaks); w.dock.peaks.sep.setCurrentIndex(1); w.find_peaks(); pump(0.3)
w.grab().save(f"{out}/5_peaks.png")
w.plot.show_cursor(4.0); pump(0.2)
w.grab().save(f"{out}/6_cursor.png")
w.left.opt_time.setChecked(True); w.bottom.log.setChecked(True); pump(0.3)
w.grab().save(f"{out}/7_abs_log.png")
st = w.cur.store
print("samples", st.count, "dur", round(st.duration(), 2), "levels", [s.count for s in st.levels])
print("channels", [c["name"] for c in st.meta["channels"]])
p = os.path.join(tempfile.mkdtemp(), "t.vip")
assert st.save_archive(p); print("saved", os.path.getsize(p))
w.open_file(p); pump(0.5)
w.grab().save(f"{out}/8_opened.png")
print("sessions", [s.name for s in w.sessions])
for s in w.sessions:
    if s.store: s.store.meta["status"] = "saved"
w.close()
print("GUI OK")
