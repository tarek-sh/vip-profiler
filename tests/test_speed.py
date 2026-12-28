import os, sys, time, pty, threading, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
from PySide6.QtCore import QCoreApplication
from vipprofiler.acquisition import parse_line, Acquisition
from vipprofiler.store import Store
lines = [f"{18+i*1e-4:.4f},{0.5+i*1e-5:.5f}" for i in range(200000)]
t = time.perf_counter(); [parse_line(l) for l in lines]; d = time.perf_counter() - t
print(f"parse numbers: {len(lines)/d/1000:.0f}k lines/s")
lab = [f"V:{18+i*1e-4:.4f},I:{0.5:.5f}" for i in range(100000)]
t = time.perf_counter(); [parse_line(l) for l in lab]; d = time.perf_counter() - t
print(f"parse name:value: {len(lab)/d/1000:.0f}k lines/s")
app = QCoreApplication([])
m, sl = pty.openpty(); port = os.ttyname(sl); stop = threading.Event()
def board():
    k = 0
    while not stop.is_set():
        os.write(m, "".join(f"V:{18+(k+j)%100*0.01:.3f},I:{0.5:.4f}\n" for j in range(50)).encode()); k += 50
        time.sleep(0.01)        # ~5000 lines/s
threading.Thread(target=board, daemon=True).start()
acq = Acquisition(); acq.cfg = {"power": (0, 1), "time": "pc"}
rates = []
acq.health.connect(lambda h: rates.append(h["rate"]))
acq.connect_source(port, 921600)
e = time.time() + 1
while time.time() < e: app.processEvents(); time.sleep(0.01)
st = Store.create(tempfile.mkdtemp(), [{"name": "V"}, {"name": "I"}, {"name": "P"}], "mean", 0.0002, {})
acq.start_recording(st, 0)
c0 = time.process_time(); e = time.time() + 5
while time.time() < e: app.processEvents(); time.sleep(0.01)
cpu = (time.process_time() - c0) / 5
acq.stop_recording(); stop.set(); acq.disconnect_source()
print(f"input {max(rates):.0f} lines/s, stored {st.count} in 5 s, CPU {cpu*100:.0f}% of one core")
print("SPEED OK")
