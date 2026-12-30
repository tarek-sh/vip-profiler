import os, sys, time, tempfile, pty, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
from PySide6.QtCore import QCoreApplication
import numpy as np
from vipprofiler.acquisition import Acquisition
from vipprofiler.store import Store
app = QCoreApplication([])
def pump(s):
    e = time.time() + s
    while time.time() < e: app.processEvents(); time.sleep(0.01)

# 1) board time in first field (ms), board sends bursts; field count change mid-way is ignored
m, sl = pty.openpty(); port = os.ttyname(sl)
stop = threading.Event()
def board():
    k = 0
    while not stop.is_set():
        lines = "".join(f"{(k+j)*20},{12+(k+j)*0.001:.3f},0.5\n" for j in range(5)); k += 5
        if k == 200: lines += "1,2,3,4\n"          # wrong field count
        os.write(m, lines.encode()); time.sleep(0.1)
threading.Thread(target=board, daemon=True).start()
acq = Acquisition(); acq.cfg = {"power": (0, 1), "time": "ms"}
states = []
acq.state.connect(lambda s, t: states.append(s))
acq.connect_source(port, 115200); pump(1.0)
st = Store.create(tempfile.mkdtemp(), [{"name": "V"}, {"name": "I"}, {"name": "P"}], "mean", 0.02, {})
acq.start_recording(st, 0); pump(3.0)
acq.stop_recording()
r = st.raw.read(0, st.count)
dt = np.diff(r["t"])
print("board-time records", st.count, "dt mean %.4f  min %.4f max %.4f" % (dt.mean(), dt.min(), dt.max()))
assert abs(dt.mean() - 0.02) < 0.002 and dt.min() >= 0
# 2) unplug: close the master side -> connection lost -> retry
stop.set(); time.sleep(0.2); os.close(m); pump(1.5)
print("states", states[:6], "...", states[-1])
assert "retry" in states
acq.disconnect_source()
print("ROBUST OK")
