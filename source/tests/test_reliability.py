import os, sys, time, tempfile, threading, pty, math, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
import numpy as np
from PySide6.QtCore import QCoreApplication
from vipprofiler.acquisition import Acquisition, parse_line, default_channel
from vipprofiler.store import Store, raw_dtype, open_archive
app = QCoreApplication([])
def ok(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else "")); assert cond, name

# ---- 1 parser
ok("nan rejected", parse_line("1.5,nan")[0] == "text" and parse_line("V:1,I:inf")[0] != "data" or parse_line("V:1,I:inf")[1] == ["V"])
ok("inf rejected", parse_line("1e400,2")[0] == "text")
ok("decimal comma", parse_line("18,43;0,51") == ("data", None, [18.43, 0.51]))
ok("too many fields", parse_line(",".join(["1"] * 40))[0] == "text")
ok("crlf + spaces", parse_line(" V: 18.4 , I: -0.5e-1 \r") == ("data", ["V", "I"], [18.4, -0.05]))
c = default_channel(1, "I_mA"); ok("I_mA -> A x0.001", c["unit"] == "A" and c["scale"] == 1e-3 and c["name"] == "I")
c = default_channel(0, "mV"); ok("mV -> Voltage", c["unit"] == "V" and c["name"] == "Voltage" and c["scale"] == 1e-3)

# ---- 2 energy is right for every sampling setting (2 W for 100 s = 55.56 mWh)
for period, in_dt in ((0, 0.1), (0.001, 0.1), (0.1, 0.1), (1.0, 0.1), (10.0, 0.1), (0.001, 2.0), (0, 0.004)):
    acq = Acquisition(); acq.cfg = {"power": (0, 1), "time": "pc"}
    st = Store.create(tempfile.mkdtemp(), [{"name": "V", "unit": "V"}, {"name": "I", "unit": "A"}, {"name": "P", "unit": "W"}],
                      "mmm" if period else "mean", period or in_dt, {})
    acq.start_recording(st, period)
    T = 100.0
    t = 1.79e9 + np.arange(0, T, in_dt) + 0.0123
    v = np.column_stack([np.full(len(t), 4.0), np.full(len(t), 0.5)])
    step = max(1, int(0.05 / in_dt))
    for a in range(0, len(t), step):
        acq._process(t[a:a + step], v[a:a + step])
    acq.stop_recording()
    s = st.stats(st.t_start - 1, st.t_end + 1)
    wh = s["channels"][2]["integral"] / 3600
    ok(f"energy stored-period {period:g} s, board every {in_dt:g} s", abs(wh - 2 * T / 3600) / (2 * T / 3600) < 0.12,
       f"{wh*1000:.2f} mWh (true 55.56), dt estimate {st.dt:.4g}")
    res = st.view(st.t_start, st.t_end, 1000)
    ok("  line is continuous", res["conn"][:-1].all())

# ---- 3 failed write (disk full) never misaligns the file
st = Store.create(tempfile.mkdtemp(), [{"name": "V"}], "mean", 0.1, {})
r = np.zeros(100, raw_dtype(1, "mean")); r["t"] = 1.79e9 + np.arange(100) * 0.1; r["v"] = np.arange(100)[:, None]; r["w"] = 0.1
st.append(r[:40])
real = st.raw._wf
class Half:
    def write(self, b):
        real.write(bytes(b[:7])); raise OSError(28, "No space left on device")
    def truncate(self, n): return real.truncate(n)
    def fileno(self): return real.fileno()
    def close(self): real.close()
st.raw._wf = Half()
try:
    st.append(r[40:60]); failed = False
except OSError:
    failed = True
st.raw._wf = real
ok("write error raised", failed)
ok("file rolled back", os.path.getsize(st.raw.path) == 40 * st.rdt.itemsize and st.count == 40)
st.append(r[40:100])
ok("later data aligned", np.array_equal(st.raw.read(0, 100)["v"][:, 0], np.arange(100)))

# ---- 4 stale meta after a crash: the files win
folder = st.folder; st.fsync()
m = json.load(open(os.path.join(folder, "meta.json"))); m["t_end"] = m["t_start"] + 1; m["pid"] = 999999
st.close(); json.dump(m, open(os.path.join(folder, "meta.json"), "w"))
st2 = Store(folder, writable=True)
ok("t_end from data", st2.t_end == r["t"][-1])

# ---- 5 threads: recorder + two meta writers + reader + save, no errors
st = Store.create(tempfile.mkdtemp(), [{"name": "V"}, {"name": "I"}], "mean", 0.001, {})
errors, stop = [], threading.Event()
def writer():
    k = 0
    try:
        while not stop.is_set():
            b = np.zeros(200, raw_dtype(2, "mean")); b["t"] = 1.79e9 + (k + np.arange(200)) * 0.001; b["w"] = 0.001
            b["v"] = np.sin((k + np.arange(200)) / 500.0)[:, None]; st.append(b); k += 200
            if k % 20000 == 0: st.fsync()
    except Exception as e: errors.append(("writer", e))
def meta(i):
    try:
        while not stop.is_set():
            st.meta[f"k{i}_{int(time.time()*1e4) % 50}"] = i; st.meta["markers"].append({"id": i})
            if len(st.meta["markers"]) > 50: del st.meta["markers"][:25]
            st.save_meta()
    except Exception as e: errors.append(("meta", e))
def reader():
    try:
        while not stop.is_set():
            if st.count:
                st.view(st.t_start, st.t_end, 900); st.stats(st.t_start, st.t_end); st.value_at(st.t_end)
                st.view(st.t_end - 2, st.t_end, 900); st.peaks(0, st.t_start, st.t_end, count=5)
    except Exception as e: errors.append(("reader", e))
ths = [threading.Thread(target=f, args=a) for f, a in ((writer, ()), (meta, (1,)), (meta, (2,)), (reader, ()), (reader, ()))]
[t.start() for t in ths]
time.sleep(1.0)
arc = os.path.join(tempfile.mkdtemp(), "live.vip")
saved = st.save_archive(arc)                      # save while recording
time.sleep(1.5); stop.set(); [t.join() for t in ths]
ok("no thread errors", not errors, str(errors[:2]))
ok("meta.json valid", json.load(open(os.path.join(st.folder, "meta.json")))["app"] == "VIP Profiler")
ok(f"recorded {st.count:,} samples while reading", st.count > 100_000)
st.finish()
a = open_archive(arc, tempfile.mkdtemp())
ok("snapshot saved while recording opens", saved and 0 < a.count <= st.count and
   abs(a.stats(a.t_start, a.t_end)["channels"][0]["mean"] - st.stats(a.t_start, a.t_end)["channels"][0]["mean"]) < 1e-9,
   f"{a.count:,} of {st.count:,}")
whole = st.stats(st.t_start, st.t_end + 1)
raw = st.raw.read(0, st.count)
ok("summary levels match raw data", abs(whole["channels"][0]["max"] - raw["v"][:, 0].max()) < 1e-7 and whole["samples"] == st.count)

# ---- 6 slow board (1 line every 2 s): steady rate, and reconnect never leaves two threads
m_, sl = pty.openpty(); port = os.ttyname(sl); halt = threading.Event()
def board():
    while not halt.is_set():
        os.write(m_, b"V:18.4,I:0.51\n"); halt.wait(2.0)
threading.Thread(target=board, daemon=True).start()
acq = Acquisition(); rates = []
acq.health.connect(lambda h: rates.append(h["rate"]))
acq.connect_source(port, 115200); acq.disconnect_source(); acq.connect_source(port, 115200)
e = time.time() + 9.5
while time.time() < e: app.processEvents(); time.sleep(0.01)
ok("one reader thread", sum(t.name == "reader" and t.is_alive() for t in threading.enumerate()) == 1)
tail = rates[-4:]
ok("slow board rate steady", all(abs(x - 0.5) < 0.1 for x in tail), str([round(x, 2) for x in rates]))
halt.set(); acq.disconnect_source()
print("RELIABILITY OK")
