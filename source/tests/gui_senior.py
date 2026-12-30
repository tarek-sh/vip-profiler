"""Senior-user scenarios on a real pseudo serial port (offscreen, 125 % scaling)."""
import os, sys, time, pty, threading, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
os.environ["QT_SCALE_FACTOR"] = "1.25"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QSettings
app = QApplication(sys.argv); app.setStyle("Fusion")
from vipprofiler import theme; theme.apply_palette(app)
import tempfile as _tf
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear()
S.setValue("root", _tf.mkdtemp()); S.setValue("tour_done", "1"); S.setValue("on_start", "new")
from vipprofiler.mainwindow import MainWindow
from vipprofiler.dialogs import FirmwareDialog
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
msgs = []
QMessageBox.critical = staticmethod(lambda *a, **k: msgs.append(a[2]))
QMessageBox.warning = staticmethod(lambda *a, **k: msgs.append(a[2]))
w = MainWindow(); w.resize(1440, 900); w.show()
logs = []
_log = w.log
w.log = lambda t: (logs.append(t), _log(t))
def pump(s):
    e = time.time() + s
    while time.time() < e: app.processEvents(); time.sleep(0.01)
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name); assert cond, name
pump(0.5)

# 1 missing port -> clear reason
w.connect_device("/dev/does_not_exist", ""); pump(1.0)
check("missing port explained", "not found" in w.left.input_info.text())
w.disconnect_device()

# 2 wrong baud -> garbage hint
m, sl = pty.openpty(); port = os.ttyname(sl)
mode = {"v": "garbage"}; stop = threading.Event()
def board():
    k = 0
    while not stop.is_set():
        if mode["v"] == "garbage":
            os.write(m, bytes([0x80 | (k * 37 % 120) for _ in range(30)]) + b"\xfe\xff")
        elif mode["v"] == "ok":
            os.write(m, f"V:{18 + (k % 50) * 0.01:.3f},I:{0.5:.3f}\n".encode())
        elif mode["v"] == "three":
            os.write(m, b"1,2,3\n")
        k += 1; time.sleep(0.02)
threading.Thread(target=board, daemon=True).start()
w.connect_device(port, "pty"); pump(2.5)
check("garbage hint", "baud rate" in w.left.input_info.text())

# 3 start before data -> waiting -> cancel; start again -> starts when data comes
w.toggle_record(); pump(0.2)
check("waiting shown", "Waiting" in w.left.start.text())
w.toggle_record(); pump(0.2)
check("cancel works", w.left.start.text() == "Start" and not w.pending_start)
w.toggle_record(); mode["v"] = "ok"; pump(2.0)
check("auto start after first data", w.rec is not None)

# 4 wrong field count during recording -> logged
mode["v"] = "three"; pump(1.5); mode["v"] = "ok"; pump(1.2)
check("dropped lines reported", any("ignored" in l for l in logs))

# 5 board stops -> watchdog
mode["v"] = "silent"; pump(11.5)
check("no data warning", any("No data from" in l for l in logs))
mode["v"] = "ok"; pump(2.0)
check("resume logged", any("resumed" in l for l in logs))

# 6 minimap channel choice persists in session
w.plot.mcombo.setCurrentIndex(0); w.plot._mini_pick(0); pump(0.2)
check("minimap choice saved", w.cur.store.meta.get("minimap") == 0)

# 7 disk error -> recording stops safely with message
orig = w.rec.store.append
def boom(rec): raise OSError(28, "No space left on device")
w.rec.store.append = boom; pump(1.0)
check("disk error stops recording", w.rec is None and msgs and "No space" in msgs[-1])
stop.set()

# 8 resize side panel by dragging the splitter
sz = w.hsplit.sizes(); w.hsplit.moveSplitter(380, 1); pump(0.2)
check("side panel resized", abs(w.hsplit.sizes()[0] - 380) < 6)
w.grab().save(f"{out}/s1_wide_panel_125pct.png")
w.hsplit.moveSplitter(250, 1); pump(0.2)
w.grab().save(f"{out}/s2_narrow_panel_125pct.png")
w.dock.show_panel(w.dock.measure); pump(0.3)
w.grab().save(f"{out}/s3_dock.png")

d = FirmwareDialog(w, "115200"); d.mcu.setCurrentText("nRF52 / nRF53 / nRF54"); d.ide.setCurrentText("nRF Connect SDK (Zephyr)")
d.show(); pump(0.3); d.grab().save(f"{out}/s4_firmware.png")
d.line.setText("Vpv:18.43,Ipv:0.512"); d.findChildren(type(d).__mro__[0])  # noop
from PySide6.QtWidgets import QTabWidget
d.findChild(QTabWidget).setCurrentIndex(2); pump(0.2); d.grab().save(f"{out}/s5_check.png")
print("prompt chars", len(d.prompt.toPlainText()))
d.close()
for s in w.sessions:
    s.store and s.store.meta.__setitem__("status", "saved")
w.disconnect_device(); w.close()
print("SENIOR OK")
