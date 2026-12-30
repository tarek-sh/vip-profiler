"""Functional test of every main feature through the real window (offscreen)."""
import os, sys, time, tempfile, subprocess, signal, csv, json, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PySide6.QtCore import QSettings, Qt, QMimeData, QUrl, QPoint
from PySide6.QtGui import QDropEvent
app = QApplication(sys.argv); app.setStyle("Fusion")
from vipprofiler import theme; theme.apply_palette(app)
root = tempfile.mkdtemp(); work = tempfile.mkdtemp()
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear(); S.setValue("root", root); S.setValue("tour_done", "1"); S.setValue("on_start", "new")
def pump(s):
    e = time.time() + s
    while time.time() < e: app.processEvents(); time.sleep(0.01)
def ok(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else "")); assert cond, name

# ---- 1 crash: a recording process is killed; the next start offers the data
child = subprocess.Popen([sys.executable, os.path.join(HERE, "crash_child.py"), root], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
child.stdout.readline(); time.sleep(3.0); child.kill(); child.wait()
from vipprofiler import dialogs, mainwindow
from vipprofiler.mainwindow import MainWindow, SPANS
from vipprofiler.acquisition import DEMO
dialogs.RecoverDialog.exec = lambda self: True
mainwindow.RecoverDialog = dialogs.RecoverDialog
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)
errs = []
QMessageBox.critical = staticmethod(lambda *a, **k: errs.append(a[2]))
w = MainWindow(); w.resize(1500, 900); w.show(); pump(1.0)
rec = [s for s in w.sessions if s.store]
ok("crashed recording recovered", len(rec) == 1 and rec[0].store.count > 150, f"{rec[0].store.count if rec else 0} samples")
st = rec[0].store
ok("recovered data readable", st.stats(st.t_start, st.t_end + 1)["channels"][0]["mean"] > 10 and st.duration() > 2.0)

# ---- 2 save recovered, reopen
path1 = os.path.join(work, "recovered.vip")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path1, ""))
ok("save recovered session", w.save() and os.path.getsize(path1) > 1000)
ok("no unsaved star after save", not rec[0].unsaved())

# ---- 3 record: lock-Y on before data, every-sample mode, save + export while recording
w.new_session(); w.lock.setChecked(True)
w.left.rate.setIndex(0); w.connect_device(DEMO, ""); pump(1.3)
w.start_record(); pump(2.5)
ln = w.plot.lanes[0]; yr = ln.vb.viewRange()[1]
ok("lock Y before data still shows the curve", yr[0] > 5 and yr[1] < 30, f"{yr[0]:.2f}..{yr[1]:.2f}")
w.lock.setChecked(False)
path2 = os.path.join(work, "live.vip")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path2, ""))
n_before = w.cur.store.count
ok("save while recording", w.save() and os.path.exists(path2))
pump(1.0)
ok("recording continued after save", w.rec is not None and w.cur.store.count > n_before)
csv1 = os.path.join(work, "live.csv")
w.cur.store.export_csv(csv1, w.cur.store.t_start, w.cur.store.t_end + 1, [0, 1, 2])
rows = list(csv.reader(open(csv1)))
ok("export while recording", len(rows) > 100 and rows[0][:3] == ["time", "elapsed_s", "V (V)"])
p_ok = abs(float(rows[5][4]) - float(rows[5][2]) * float(rows[5][3])) < 1e-3
ok("power = V x I in the data", p_ok)

# ---- 4 view controls during live
for k, (name, span) in enumerate(SPANS):
    w.spans.button(k).click(); pump(0.15)
    a, b = w.plot.view()
    if span: ok(f"window {name}", abs((b - a) - span) < 1e-6 and w.plot.live)
w.spans.button(1).click(); pump(0.2)
w.plot.zoom(0.5); pump(0.1)
ok("zoom turns live view off", not w.plot.live and not w.live.isChecked())
w.live.setChecked(True); pump(0.3)
ok("live view back on", w.plot.live)
w.left.opt_time.setChecked(True); pump(0.2); w.left.opt_time.setChecked(False)
w.left.opt_mini.setChecked(False); pump(0.1); w.left.opt_mini.setChecked(True)

# ---- 5 analysis tools while recording
w.plot.set_selection((0.5, 2.0)); pump(0.3)
ok("selection stats", "V" in w.stats.selection._sig[0][0][1] if w.stats.selection._sig else False)
w.add_measurement(); w.add_markers(); pump(0.3)
ok("measurement + markers added", len(w.cur.store.meta["measurements"]) == 1 and len(w.cur.store.meta["markers"]) == 1)
w.dock.peaks.where.setIndex(2); w.dock.peaks.sep.setCurrentIndex(1); w.find_peaks(); pump(0.2)
ok("peaks found", w.dock.peaks.tree.topLevelItemCount() >= 1)
w.jump_extreme("max"); pump(0.1)
w.dock.notes.edit.setPlainText("test note"); pump(1.0)
w.set_channel_visible(1, False); pump(0.2)
ok("hide channel", len(w.plot.lanes) == 2)
w.show_all_channels(); pump(0.2)
ok("show all channels", len(w.plot.lanes) == 3)
w.plot.mcombo.setCurrentIndex(1); w.plot._mini_pick(1)

# ---- 6 stop, save, reopen: everything is kept
w.stop_record(); pump(0.4)
ok("stopped, session unsaved", w.cur.unsaved() and w.rec is None)
path3 = os.path.join(work, "final.vip")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (path3, ""))
n_final = w.cur.store.count
ok("save as", w.save(True))
w.open_file(path3); pump(0.5)
m = w.cur.store.meta
ok("reopened: samples, note, marker, measurement, minimap", w.cur.store.count == n_final and m["notes"] == "test note"
   and len(m["markers"]) == 1 and len(m["measurements"]) == 1 and m.get("minimap") == 1)
a, b = w.plot.view()
ok("reopened: zoomed to all", b - a > w.cur.store.duration() * 0.9)

# ---- 7 drag and drop a file
md = QMimeData(); md.setUrls([QUrl.fromLocalFile(path1)])
n_tabs = len(w.sessions)
w.dropEvent(QDropEvent(QPoint(10, 10), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)); pump(0.4)
ok("drag and drop opens a session", len(w.sessions) == n_tabs + 1)

# ---- 8 Excel CSV + averaged export
csv2 = os.path.join(work, "avg.csv")
st = w.cur.store
n = st.export_csv(csv2, st.t_start, st.t_end + 1, [0, 2], avg=1.0, sep=";", dec=",")
first = open(csv2).read().splitlines()[1]
ok("Excel CSV (; and ,)", ";" in first and "," in first.split(";")[2] and n >= 2, first)

# ---- 9 close tabs, quit, settings kept
while len(w.sessions) > 1:
    w.close_session(0)
ok("tabs closed", len(w.sessions) == 1)
w.disconnect_device(); w.close(); pump(0.2)
left = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
ok("no session folders left behind", left == [], str(left))
ok("no error dialogs", not errs, str(errs))
w2 = MainWindow(); pump(0.3)
ok("settings restored", w2.left.rate.index() == 0 and w2.root() == root)
w2.close()
print("FULL OK")
