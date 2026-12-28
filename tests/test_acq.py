import os, sys, time, tempfile, pty, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
from PySide6.QtCore import QCoreApplication
import numpy as np
from vipprofiler.acquisition import parse_line, Acquisition, Decimator, DEMO
from vipprofiler.store import Store

for s in ["12.3,0.5", "V:12.3,I:0.5", "V=1 I=2e-3", "V,I", "# hello", "garbage x", "1;2;3", "  -1.5\t2  ", "Vpv: 18.2, Ipv: 0.51"]:
    print(repr(s), "->", parse_line(s))

d = Decimator(1.0, 2)
t = np.array([0.1, 0.5, 0.9, 1.2, 1.7, 2.05]); v = np.array([[1, 10], [2, 20], [3, 30], [4, 40], [5, 50], [6, 60]], float)
out = d.push(t[:2], v[:2]) + d.push(t[2:], v[2:]) + d.flush()
print("decimator", [(o[0], o[1].tolist(), o[2].tolist(), o[3].tolist()) for o in out])
assert out[0][1].tolist() == [2, 20] and out[1][1].tolist() == [4.5, 45]

app = QCoreApplication([])
# real pty serial port with a fake board sending numbers at ~200 S/s
m, sl = pty.openpty(); port = os.ttyname(sl)
def board():
    k = 0
    while k < 1200:
        os.write(m, "".join(f"{12+0.001*(k+j):.3f},{0.5:.3f}\n" for j in range(4)).encode()); k += 4
        time.sleep(0.02)
threading.Thread(target=board, daemon=True).start()
acq = Acquisition()
got = {}
acq.fieldsChanged.connect(lambda l: got.setdefault("fields", l))
acq.health.connect(lambda h: got.__setitem__("rate", h["rate"]))
acq.live.connect(lambda v: got.__setitem__("live", v))
acq.state.connect(lambda s, t: print("state", s, t))
acq.cfg = {"scale": [1, 1], "offset": [0, 0], "power": (0, 1), "time": "pc"}
acq.connect_source(port, 115200)
t0 = time.time()
while time.time() - t0 < 1.0: app.processEvents(); time.sleep(0.01)
st = Store.create(tempfile.mkdtemp(), [{"name":"V"},{"name":"I"},{"name":"P"}], "mmm", 0.1, {})
acq.start_recording(st, 0.1)
while time.time() - t0 < 4.0: app.processEvents(); time.sleep(0.01)
acq.stop_recording(); acq.disconnect_source()
app.processEvents()
print("fields", got.get("fields"), "rate %.0f" % got.get("rate", 0), "live", got.get("live"))
print("stored", st.count, "records (expect ~30 at 10/s)")
r = st.raw.read(0, st.count)
assert np.all(np.diff(r["t"]) >= 0)
assert abs(r["v"][0, 2] - r["v"][0, 0] * 0.5) < 0.01
s = st.stats(st.t_start, st.t_end + 1)
print("P mean %.3f W" % s["channels"][2]["mean"])

# demo
acq2 = Acquisition(); acq2.cfg = {"power": (0, 1), "time": "pc"}
lab = {}
acq2.fieldsChanged.connect(lambda l: lab.setdefault("f", l))
acq2.connect_source(DEMO)
t0 = time.time()
while time.time() - t0 < 1.0: app.processEvents(); time.sleep(0.01)
acq2.disconnect_source(); app.processEvents()
print("demo fields", lab)
print("ACQ OK")
