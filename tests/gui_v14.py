"""Version 1.4: wheel guard, time source, view limits, add/remove trace, same/new session, tour."""
import os, sys, time, tempfile, threading
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
import numpy as np
from PySide6.QtWidgets import QApplication, QMessageBox, QComboBox, QAbstractSpinBox, QAbstractSlider, QScrollBar, QMenu
from PySide6.QtCore import QSettings, Qt, QPoint, QPointF, QTimer
from PySide6.QtTest import QTest
app = QApplication(sys.argv); app.setStyle("Fusion")
from vipprofiler import theme; theme.apply_palette(app)
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear(); S.setValue("root", tempfile.mkdtemp())
def pump(s):
    e = time.time() + s
    while time.time() < e: app.processEvents(); time.sleep(0.005)
T0 = time.time()
def ok(name, cond, extra=""):
    print(f"{time.time() - T0:6.1f}  " + ("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else "")); assert cond, name
def shot(name):
    if SHOTS: os.makedirs(SHOTS, exist_ok=True); w.grab().save(os.path.join(SHOTS, name + ".png"))
infos = []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2]))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Discard)
from vipprofiler import mainwindow
from vipprofiler.mainwindow import MainWindow
from vipprofiler.acquisition import DEMO

# ---- 1 settings that version 1.3 changed by accident go back to normal; hidden traces come back
S.setValue("rate", 3); S.setValue("timesrc", 1); S.setValue("diskfull", 2816); S.setValue("dur", 5); S.setValue("dur_unit", 0)
S.setValue("channels", '{"V": {"visible": false, "name": "Panel"}}'); S.setValue("power", '{"enabled": false, "visible": false}')
w = MainWindow(); w.resize(1500, 900); w.show()
L = w.left
ok("wrong old settings repaired", (L.timesrc.currentIndex(), L.diskfull.value(), L.duration()) == (0, 4096, None))
# ---- 2 tour: comes by itself once
pump(1.0)
ok("tour at the first start", w.tour is not None and S.value("tour_done"))
for k in range(len(w.tour.steps)):
    t = w.tour
    ok(f"tour step {k + 1} inside the window, text complete", t.rect().contains(t.card.geometry()) and not t.hole.isEmpty()
       and t.text.height() >= t.text.heightForWidth(t.text.width()), t.title.text())
    if k == 0: shot("v14_tour")
    QTest.mouseClick(t.next, Qt.LeftButton); pump(0.05)
pump(0.1); ok("tour finished", w.tour is None)
w.close(); w = MainWindow(); w.resize(1500, 900); w.show(); pump(1.0); L = w.left
ok("no tour at the second start", w.tour is None)
w.start_tour(); pump(0.1); QTest.keyClick(w.tour, Qt.Key_Escape); pump(0.1); ok("Help > Show tour, Esc closes", w.tour is None)
w.resize(900, 560); pump(0.2); w.start_tour()
for k in range(7):
    ok(f"small window step {k + 1}", w.tour.rect().contains(w.tour.card.geometry())); w.tour.go(k + 1); pump(0.03)
w.resize(1500, 900); pump(0.2)

# ---- 3 the mouse wheel over the panel never changes a setting
def values():
    return [x.currentText() if isinstance(x, QComboBox) else x.value() for x in ctl]
ctl = [x for x in L.findChildren((QComboBox)) + L.findChildren(QAbstractSpinBox) + L.findChildren(QAbstractSlider)
       if not isinstance(x, QScrollBar)] + [w.plot.mcombo]
w.connect_device(DEMO, "Simulated solar panel"); pump(1.3)
before = values()
ctl = [x for x in ctl if x.isVisible()]; before = values()
for x in ctl:
    if x is not w.plot.mcombo: L.ensureWidgetVisible(x); pump(0.02)
    for d in (120, -120, -120):
        QTest.wheelEvent(w.windowHandle(), QPointF(x.mapTo(w, x.rect().center())), QPoint(0, d)); pump(0.01)
ok(f"wheel over {len(ctl)} controls changes nothing", values() == before, "" if values() == before else str([(type(x).__name__, x.objectName(), x.parent(), a, b) for x, a, b in zip(ctl, before, values()) if a != b]))
w.resize(1500, 500); pump(0.2); sb = L.verticalScrollBar(); sb.setValue(0)
x = L.rate.s
QTest.wheelEvent(w.windowHandle(), QPointF(x.mapTo(w, QPoint(5, 5))), QPoint(0, -120)); pump(0.05)
ok("the wheel scrolls the panel instead", sb.value() > 0, f"{sb.value()} px"); w.resize(1500, 900); pump(0.2)

# ---- 4 all traces on, remove and add
ok("all three traces on by default", len(w.plot.lanes) == 3 and len(L.rows) == 3, str([c["name"] for c in w.device_channels()]))
ok("ready hint with Start", w.plot.hint.isVisible() and w.plot.hint.key == "start"); shot("v14_ready")
def menu_pick(text, opener):
    """Opens the real drop-down and clicks the entry."""
    seen = []
    def go():
        m = app.activePopupWidget()
        if m is None: return                     # closed
        if not seen: seen.extend(a.text() for a in m.actions() if a.text())
        a = next(a for a in m.actions() if a.text().startswith(text))
        QTimer.singleShot(500, go)               # click again if a slow PC lost the first click
        QTest.mouseClick(m, Qt.LeftButton, Qt.NoModifier, m.actionGeometry(a).center())
    QTimer.singleShot(150, go); opener(); pump(0.1); return seen
lab = w.plot.lanes[2].label
QTest.mouseClick(lab, Qt.LeftButton, Qt.NoModifier, lab._x_rect().center().toPoint()); pump(0.1)
ok("x on the trace removes it", len(w.plot.lanes) == 2 and "1 more" in L.add_trace.text(), L.add_trace.text())
seen = menu_pick("Power", lambda: QTest.mouseClick(w.plot.add_btn, Qt.LeftButton))
ok("Add trace in the plot brings it back", len(w.plot.lanes) == 3 and len(L.rows) == 3, str(seen))
QTest.mouseClick([b for b in L.rows[0].children() if hasattr(b, "clicked")][-1], Qt.LeftButton); pump(0.1)
ok("x in the side panel", len(w.plot.lanes) == 2)
w.start_record(); pump(1.5)
ok("recording has all channels, one is not shown", w.cur.store.n == 3 and len(w.plot.lanes) == 2)
menu_pick("Panel", lambda: QTest.mouseClick(L.add_trace, Qt.LeftButton)); pump(0.3)
ok("added while recording, with its old data", len(w.plot.lanes) == 3 and w.rec is not None)
for i in range(3): w.set_channel_visible(i, False)
pump(0.3); ok("all removed: the plot offers Add trace", w.plot.hint.key == "trace" and w.plot.hint.isVisible())
menu_pick("Show all", lambda: QTest.mouseClick(w.plot.hint.btn, Qt.LeftButton)); pump(0.3)
ok("Show all traces", len(w.plot.lanes) == 3 and not w.plot.hint.isVisible())
if SHOTS:
    def g():
        m = app.activePopupWidget(); m.grab().save(os.path.join(SHOTS, "v14_menu.png")); m.close()
    QTimer.singleShot(200, g); w.trace_menu(QPoint(200, 200))

extra = [x for x in app.topLevelWidgets() if x.isVisible() or x.testAttribute(Qt.WA_WState_Created)]
extra = [x for x in extra if x is not w and not isinstance(x, QMenu) and type(x).__name__ not in ("QFrame", "QComboBoxPrivateContainer", "QTipLabel", "MainWindow", "StartDialog")]
ok("no stray little windows", not extra, str([(type(x).__name__, x.size().toTuple()) for x in extra][:5]))

# ---- 5 live view grows from the left; view limits
a, b = w.plot.view(); end = w.cur.store.duration()
ok("live view grows from 0, then moves", (-0.1 < a <= 0 if end < 9.5 else a > 0) and abs(b - a - 10) < 1e-6, f"{a:.2f}..{b:.2f}, {end:.1f} s recorded")
w.stop_record(); pump(0.3)
s, e = w.plot._data_range()
for want in ((-3000, -2990), (5000, 5001), (-1e6, 1e6), (e + 1, e + 1.001)):
    w.plot.ruler.setXRange(*want, padding=0) if hasattr(w.plot.ruler, "setXRange") else w.plot.rvb.setXRange(*want, padding=0); pump(0.2)
    a, b = w.plot.view()
    ok(f"mouse view {want} stays on the data", a < e and b > s and b - a <= max(4 * (e - s), 20) + 0.01, f"{a:.3f}..{b:.3f}")
for _ in range(40): w.plot.pan(0.4)
a, b = w.plot.view(); ok("pan cannot leave the data", a < e)
for _ in range(60): w.plot.zoom(0.5)
a, b = w.plot.view(); ok("zoom in has a limit", b - a >= 1e-5 and a < e and b > s, f"{b - a:.2e} s")
for _ in range(80): w.plot.zoom(2)
a, b = w.plot.view(); ok("zoom out has a limit", b - a <= max(4 * (e - s), 20) + 1e-6, f"{b - a:.1f} s")
from vipprofiler.plots import _offset_text
ok("tick text", _offset_text(2.5, 0.5) == "+2.5 s" and _offset_text(0.5, 0.5) == "+500 ms")

# ---- 6 Start with existing data: ask, same, new, always
asked = []
def answer(choice, always=False):
    def fake(self):
        asked.append((choice, self.btns["same"].isEnabled()))
        if SHOTS and len(asked) == 1: self.show(); pump(0.2); self.grab().save(os.path.join(SHOTS, "v14_ask.png")); self.hide()
        if choice is None: return 0
        self.always.setChecked(always); self._pick(choice); return 1
    mainwindow.StartDialog.exec = fake
st = w.cur.store; n0, t0, tabs = st.count, st.t_end, len(w.sessions)
sum0 = st.stats(st.t_start, st.t_end + 1)["channels"][0]
answer(None); w.start_record(); pump(0.1); ok("Cancel: nothing starts", w.rec is None and st.count == n0)
answer("same"); w.start_record(); pump(2.5)
ok("same session: added to the same data", w.cur.store is st and len(w.sessions) == tabs and st.count > n0 + 15, f"{n0} -> {st.count}")
ok("live view follows the new data", w.plot.live and w.plot.view()[1] >= st.t_end - w.cur.origin() - 0.3)
w.stop_record(); pump(0.2)
r = st.raw.read(0, st.count)
ok("time never goes back, the pause is a gap", (np.diff(r["t"]) >= 0).all() and np.diff(r["t"]).max() > 0.3 and (r["w"][n0] < 0.15), f"gap {np.diff(r['t']).max():.2f} s")
tot = st.stats(st.t_start, st.t_end + 1)
ok("pause not counted in the charge / energy", abs(r["w"].sum() - (st.count) * 0.1) < 0.5, f"{r['w'].sum():.2f} s for {st.count} samples")
from vipprofiler.store import Store
x = Store(st.folder); full = x.stats(x.t_start, x.t_end + 1)
ok("summary levels are right after continuing", all(abs(full["channels"][c]["mean"] - np.average(r["v"][:, c], weights=r["w"])) < 1e-3 for c in range(3))); x.close()
shot("v14_continued")
answer("new"); w.start_record(); pump(0.8); ok("new session: new tab, old data kept", w.cur.store is not st and len(w.sessions) == tabs + 1); w.stop_record(); pump(0.1)
answer("same", True); w.start_record(); pump(0.5); w.stop_record(); pump(0.1)
k = len(asked); w.start_record(); pump(0.5); ok("always the same: no question any more", len(asked) == k and w.cur.store.meta["continued"] == 2 and S.value("on_start") == "same"); w.stop_record(); pump(0.1)
L.rate.setIndex(0); w.start_record(); pump(0.5); ok("same is not possible (every sample): new session", len(asked) == k and len(w.sessions) == tabs + 2); w.stop_record()
w.a_onstart["ask"].trigger(); answer("new"); L.rate.setIndex(3); w.start_record(); pump(0.3); ok("menu Capture: ask again; same is off with a reason", len(asked) == k + 1 and asked[-1][1] is False); w.stop_record(); pump(0.1)

# ---- 7 save, open, continue the opened file
from PySide6.QtWidgets import QFileDialog
p = os.path.join(tempfile.mkdtemp(), "a.vip"); QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (p, ""))
ok("save", w.save()); w.open_file(p); pump(0.3); n = w.cur.store.count
answer("same"); w.start_record(); pump(1.0); w.stop_record(); pump(0.1)
ok("an opened file can be continued and is marked unsaved", w.cur.store.count > n and w.cur.unsaved() and w.cur.name == "a")
ok("save into the same file", w.save() and not w.cur.unsaved()); w.open_file(p); pump(0.3); ok("saved data complete", w.cur.store.count == w.sessions[-2].store.count)

# ---- 8 time source
w.new_session(); L.timesrc.setCurrentIndex(1); pump(0.2)
ok("demo keeps all channels with board time", len(w.device_channels()) == 3)
w.start_record(); pump(1.5); ok("demo time is right", 1.0 < w.cur.store.duration() < 2.0); w.stop_record()
if sys.platform != "win32":
    import pty
    def board(fn):
        m, sl = pty.openpty(); stop = threading.Event()
        def run():
            k = 0; t = time.time()
            while not stop.is_set():
                os.write(m, (fn(k, time.time() - t) + "\n").encode()); k += 1; time.sleep(0.02)
        threading.Thread(target=run, daemon=True).start(); return os.ttyname(sl), stop
    w.new_session(); w.disconnect_device(); L.timesrc.setCurrentIndex(1)
    port, stop = board(lambda k, t: f"V:{12 + k % 7 * .01:.3f},I:0.5"); w.connect_device(port); pump(1.0)
    ok("a field named V is never the clock", L.timesrc.currentIndex() == 0 and len(w.device_channels()) == 3); stop.set()
    n = len(infos); L.timesrc.setCurrentIndex(1); ok("choosing it by hand explains why not", L.timesrc.currentIndex() == 0 and len(infos) == n + 1, infos[-1].split("\n")[0])
    w.new_session(); w.disconnect_device(); L.timesrc.setCurrentIndex(1)
    port, stop = board(lambda k, t: f"{12 + k % 7 * .01:.3f},0.5"); w.connect_device(port); pump(1.0)
    w.start_record(); pump(6.5)
    ok("numbers without names: found during recording, started again with all", L.timesrc.currentIndex() == 0 and w.rec and w.cur.store.n == 3 and len(w.plot.lanes) == 3 and w.cur.store.duration() < 4, f"{w.cur.store.duration():.1f} s"); w.stop_record(); stop.set()
    w.new_session(); w.disconnect_device(); L.timesrc.setCurrentIndex(1)
    port, stop = board(lambda k, t: f"{int(t * 1000)},12.0,0.5"); w.connect_device(port); pump(1.0); w.start_record(); pump(6.5)
    ok("a real clock is accepted", L.timesrc.currentIndex() == 1 and w.cur.store.n == 3 and 6 < w.cur.store.duration() < 7, f"{w.cur.store.duration():.2f} s"); w.stop_record(); stop.set()
    # ---- 9 power when the program does not know voltage and current
    w.new_session(); L.timesrc.setCurrentIndex(0); port, stop = board(lambda k, t: "a1:3,b1:4"); w.connect_device(port); pump(1.0)
    ok("unknown names: two traces", len(w.device_channels()) == 2)
    mainwindow.PowerDialog.exec = lambda self: 1
    seen = menu_pick("Power", lambda: w.trace_menu(QPoint(100, 100))); pump(0.3)
    ok("Add trace offers Power = V × I", len(w.device_channels()) == 3 and len(w.plot.lanes) == 3, str(seen)); w.start_record(); pump(1.0)
    ok("power is right", abs(w.cur.store.raw.read(0, 1)["v"][0][2] - 12) < 1e-6); w.stop_record(); stop.set()
# ---- 10 recovery window: Enter opens, Delete asks first (default: No)
from vipprofiler.dialogs import RecoverDialog
from vipprofiler.store import _last_time
m = dict(st.meta); m["t_end"] = m["t_start"]
ok("length of a crashed recording comes from the data", abs(_last_time(st.folder, m) - st.t_end) < 1e-6)
item = [(st.folder, dict(st.meta))]
d = RecoverDialog(w, item); d.show(); pump(0.2); QTest.keyClick(d, Qt.Key_Return); pump(0.1)
ok("Enter opens the recordings, it never deletes", d.result() == 1 and d.action is None and d.checked() == [st.folder])
d = RecoverDialog(w, item); d.show(); pump(0.2); QTest.keyClick(d.tree, Qt.Key_Return); pump(0.1); ok("the same from the list", d.action is None)
said = []
QMessageBox.question = staticmethod(lambda *a, **k: (said.append(a[2]), a[4])[1])
d = RecoverDialog(w, item); d.show(); d.delete.click(); pump(0.1); ok("Delete asks first, and the default is No", said and d.action is None and d.isVisible(), said[-1]); d.close()
# ---- 11 name and logo of the author (1.4.1)
from vipprofiler.dialogs import AboutDialog, LicensesDialog
from PySide6.QtWidgets import QLabel, QPlainTextEdit
d = AboutDialog(w); d.show(); pump(0.2); t = " ".join(x.text() for x in d.findChildren(QLabel))
ok("About shows the author, links, licence and logo", "Tarek Sharbo" in t and "github.com/tarek-sh" in t and "MIT" in t
   and not d.logo.pixmap().isNull() and d.logo.pixmap().deviceIndependentSize().width() >= 160)
if SHOTS: d.grab().save(os.path.join(SHOTS, "v14_about.png"))
d.close()
d = LicensesDialog(w); ok("MIT licence of the program is in Help > Licences", "Copyright (c) 2026 Tarek Sharbo" in d.findChild(QPlainTextEdit).toPlainText()); d.close()
ok("logo is not shown while a board or recording is open", not w.plot.credit.isVisible())
w.disconnect_device(); w.new_session(); pump(0.3)
ok("logo on the empty start screen", w.plot.credit.isVisible() and w.plot.rect().contains(w.plot.credit.geometry()) and not w.plot.credit.geometry().intersects(w.plot.hint.geometry())); shot("v14_start")
w.connect_device(DEMO, ""); pump(1.2); ok("it disappears when a board is connected", not w.plot.credit.isVisible())
print("V1.4 OK")
os._exit(0)
