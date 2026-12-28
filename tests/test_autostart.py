"""--port ... --record : unattended start (e.g. from the Windows Startup folder after a reboot)."""
import os, sys, time, pty, threading, tempfile, subprocess, signal
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from PySide6.QtCore import QSettings, QCoreApplication
app = QCoreApplication([])
root = tempfile.mkdtemp()
S = QSettings("VIPProfiler", "VIPProfiler"); S.clear(); S.setValue("root", root); S.sync()
m, sl = pty.openpty(); port = os.ttyname(sl); stop = threading.Event()
def board():
    time.sleep(2.5)                       # the board starts sending later than the program
    while not stop.is_set():
        os.write(m, b"V:18.4,I:0.51\n"); time.sleep(0.05)
threading.Thread(target=board, daemon=True).start()
p = subprocess.Popen([sys.executable, "-m", "vipprofiler", "--port", port, "--baud", "9600", "--record"],
                     cwd=ROOT, stderr=subprocess.PIPE, text=True)
time.sleep(7.5)
alive = p.poll() is None
p.kill(); p.wait(); stop.set()
from vipprofiler.store import recoverable, Store
items = recoverable(root)
assert alive, "program exited: " + p.stderr.read()[-800:]
assert len(items) == 1, items
st = Store(items[0][0], writable=True)
print(f"auto-recorded {st.count} samples over {st.duration():.1f} s, port {st.meta['source']['port']}, baud {st.meta['source']['baud']}")
assert st.count > 30 and st.meta["source"]["baud"] == "9600"
print("AUTOSTART OK")
