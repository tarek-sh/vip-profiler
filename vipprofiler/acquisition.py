"""
Reading samples from any serial port (or the built-in demo signal).

Accepted line formats (one sample per line, '\\n' terminated):
    12.31,0.502            numbers separated by , ; space or tab
    V:12.31,I:0.502        name:value pairs (Arduino Serial Plotter style), also name=value
    V,I                    a header line with names only
    # any text             comment, shown in the log
"""
import math
import re
import threading
import time
from collections import deque

import numpy as np
from PySide6.QtCore import QObject, Signal

from .store import raw_dtype

DEMO = "Demo"

NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_LAB = re.compile(r"([A-Za-z_][\w.\[\]-]*)\s*[:=]\s*(" + NUM + r")")
_SPLIT = re.compile(r"[,;\s]+")
_IDENT = re.compile(r"^[A-Za-z_][\w.\[\]()/ -]*$")

# Stored sample period options in seconds (0 = keep every sample)
RATE_STEPS = [0, 0.001, 0.01, 0.1, 1, 10, 60, 600]


def rate_label(p):
    if p == 0:
        return "Every sample"
    if p < 1:
        return f"{1 / p:,.0f} samples per second"
    if p == 1:
        return "1 sample per second"
    if p < 60:
        return f"1 sample every {p:g} s"
    return f"1 sample every {p / 60:g} min"


MAX_FIELDS = 16


def _finite(vals):
    for v in vals:
        if not (-1e30 < v < 1e30):      # also false for nan and inf
            return False
    return 0 < len(vals) <= MAX_FIELDS


def parse_line(s):
    s = s.strip()
    if not s:
        return None
    c = s[0]
    if c in "#/;!":
        return ("text", s)
    if c.isdigit() or c in "-+.":          # fast path: plain numbers (most boards)
        try:
            if ";" in s and "," in s:      # 18,43;0,51  (comma used as decimal sign)
                s2 = s.replace(",", ".")
                vals = [float(p) for p in _SPLIT.split(s2) if p]
            else:
                vals = [float(p) for p in _SPLIT.split(s) if p]
            return ("data", None, vals) if _finite(vals) else ("text", s)
        except ValueError:
            pass
    labs = _LAB.findall(s)
    if labs:
        vals = [float(v) for _, v in labs]
        return ("data", [n for n, _ in labs], vals) if _finite(vals) else ("text", s)
    sep = next((c for c in ",;\t" if c in s), None)
    names = [p.strip() for p in s.split(sep)] if sep else []
    if len(names) >= 2 and all(_IDENT.match(p) for p in names) and len(names) <= MAX_FIELDS:
        return ("names", names)
    return ("text", s)


def explain_error(e, port):
    """Turn a pyserial error into a short hint for the user."""
    t = str(e)
    low = t.lower()
    if "access is denied" in low or "permissionerror" in low or "permission denied" in low or "busy" in low:
        return f"{port} is used by another program. Close the serial monitor, Power Profiler, nRF Connect, PuTTY or any other tool that has it open."
    if "filenotfound" in low or "cannot find" in low or "no such file" in low:
        return f"{port} was not found. Is the board plugged in?"
    if "semaphore" in low or "timeout" in low:
        return f"{port} does not respond. Unplug and plug in the board."
    if "invalid" in low and "baud" in low:
        return f"The baud rate is not supported by {port}."
    return t


class SteadyClock:
    """Wall-clock time that never jumps: follows the PC clock slowly (max 1 ms per second),
    so Windows time synchronisation cannot create steps or backward time in a long log."""
    SLEW = 0.001
    STEP = 60.0

    def __init__(self):
        self.off = time.time() - time.monotonic()
        self.last = time.monotonic()
        self.stepped = 0.0

    def now(self):
        m = time.monotonic()
        dm = m - self.last
        if dm > 0.5:
            target = time.time() - m
            d = target - self.off
            if abs(d) > self.STEP:          # the user changed the clock: follow at once
                self.off = target
                self.stepped = d
            else:
                lim = self.SLEW * dm
                self.off += max(-lim, min(lim, d))
            self.last = m
        return self.off + m


_SUB_UNITS = {"mV": ("V", 1e-3), "uV": ("V", 1e-6), "µV": ("V", 1e-6),
              "mA": ("A", 1e-3), "uA": ("A", 1e-6), "µA": ("A", 1e-6), "nA": ("A", 1e-9),
              "mW": ("W", 1e-3), "uW": ("W", 1e-6), "µW": ("W", 1e-6)}
_BASE_NAMES = {"V": "Voltage", "A": "Current", "W": "Power"}


def guess_unit(name, index=0):
    n = name.lower()
    if n in ("v", "u") or n.startswith(("volt", "v_", "vin", "vout", "vbat", "vpv", "vbus")):
        return "V"
    if n in ("i", "a") or n.startswith(("curr", "amp", "i_", "iin", "iout", "ipv")):
        return "A"
    if n in ("p", "w") or n.startswith(("pow", "watt", "p_", "ppv")):
        return "W"
    if n.startswith(("temp", "t_")) and n not in ("t_ms", "t_us", "t_s"):
        return "°C"
    return ""


def default_channel(index, label):
    """Name, unit and scale for a field. Names like mV, I_mA or V[mV] are converted to base units."""
    if label:
        for sub, (unit, scale) in _SUB_UNITS.items():
            if label == sub:
                return {"key": label, "name": _BASE_NAMES[unit], "unit": unit, "scale": scale}
            for tail in ("_" + sub, "[" + sub + "]", "(" + sub + ")"):
                if label.endswith(tail) and len(label) > len(tail):
                    return {"key": label, "name": label[:-len(tail)], "unit": unit, "scale": scale}
        return {"key": label, "name": label, "unit": guess_unit(label, index)}
    if index == 0:
        return {"key": "#0", "name": "Voltage", "unit": "V"}
    if index == 1:
        return {"key": "#1", "name": "Current", "unit": "A"}
    return {"key": f"#{index}", "name": f"CH{index}", "unit": ""}


def is_measurement(label):
    """True if a field name is clearly a voltage, current or power (so it cannot be a clock)."""
    return bool(label) and (label in _SUB_UNITS or guess_unit(label) in ("V", "A", "W"))


def list_ports():
    try:
        from serial.tools import list_ports as lp
        ports = sorted(lp.comports(), key=lambda p: (len(p.device), p.device))
        return [(p.device, p.description if p.description and p.description != "n/a" else "") for p in ports]
    except Exception:
        return []


# --------------------------------------------------------------------------
class SerialSource:
    def __init__(self, port, baud, on_connect=""):
        self.port, self.baud, self.on_connect = port, baud, on_connect
        self.ser = None

    def open(self):
        import serial
        self.ser = serial.Serial(self.port, self.baud, timeout=0.05, write_timeout=1.0)
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass
        if self.on_connect:
            cmd = self.on_connect.replace("\\n", "\n").replace("\\r", "\r")
            if not cmd.endswith("\n"):
                cmd += "\n"
            try:
                self.ser.write(cmd.encode("utf-8", "ignore"))
            except Exception:
                pass                      # a board that does not read must not block logging

    def read(self):
        n = self.ser.in_waiting
        return self.ser.read(n if n else 1)

    def write(self, text):
        if self.ser:
            self.ser.write(text.encode("utf-8", "ignore"))

    def close(self):
        try:
            if self.ser:
                self.ser.close()
        finally:
            self.ser = None


class DemoSource:
    """Simulated solar panel: voltage and current with slow sun and passing clouds."""

    def __init__(self, rate=100.0):
        self.rate = rate
        self.k = 0
        self.t0 = None
        self.rng = np.random.default_rng()
        self.cloud = 1.0

    def open(self):
        self.t0 = time.time()
        self.k = 0

    def read(self):
        time.sleep(0.02)
        due = int((time.time() - self.t0) * self.rate)
        out = []
        while self.k < due:
            t = self.k / self.rate
            sun = 0.75 + 0.25 * math.sin(t / 40.0)
            if self.rng.random() < 0.0015:
                self.cloud = 0.35 + 0.4 * self.rng.random()
            self.cloud += (1.0 - self.cloud) * 0.004
            irr = max(0.02, sun * self.cloud)
            i = 0.62 * irr + self.rng.normal(0, 0.004)
            v = 17.2 + 1.6 * math.log1p(9 * irr) / math.log(10) + self.rng.normal(0, 0.03)
            out.append(f"V:{v:.3f},I:{i:.4f}\n")
            self.k += 1
        return "".join(out).encode()

    def write(self, text):
        pass

    def close(self):
        pass


# --------------------------------------------------------------------------
class Decimator:
    """Averages samples into fixed time buckets, keeping min and max.
    The stored time is the mean time of the samples in the bucket, so a slow or
    irregular input is not shifted onto a time grid."""

    def __init__(self, period, n):
        self.P, self.n = period, n
        self.cur = None      # [bucket id, sum, count, min, max, sum of (t - bucket start)]

    def push(self, t, v):
        if len(t) == 0:
            return []
        ids = np.floor(t / self.P).astype(np.int64)
        edges = np.flatnonzero(np.diff(ids)) + 1
        starts = np.concatenate([[0], edges])
        ends = np.concatenate([edges, [len(ids)]])
        out = []
        for s, e in zip(starts, ends):
            bid = int(ids[s])
            blk = v[s:e]
            part = [bid, blk.sum(0), e - s, blk.min(0), blk.max(0), float((t[s:e] - bid * self.P).sum())]
            c = self.cur
            if c is not None and c[0] == bid:
                part = [bid, c[1] + part[1], c[2] + part[2], np.minimum(c[3], part[3]),
                        np.maximum(c[4], part[4]), c[5] + part[5]]
            elif c is not None:
                out.append(self._emit(c))
            self.cur = part
        return out

    def _emit(self, c):
        return (c[0] * self.P + c[5] / c[2], c[1] / c[2], c[3], c[4])

    def flush(self):
        if self.cur is None:
            return []
        r = [self._emit(self.cur)]
        self.cur = None
        return r


# --------------------------------------------------------------------------
class Acquisition(QObject):
    """Owns the reader thread. Thread-safe API for the GUI."""
    state = Signal(str, str)          # idle / connecting / connected / retry, text
    fieldsChanged = Signal(list)      # list of labels (None for unlabelled)
    live = Signal(object)             # np.array of latest channel values (pipeline output)
    health = Signal(dict)             # once per second: rate, bytes, text, dropped
    log = Signal(str)
    recorded = Signal(int)            # records written in the last batch
    failed = Signal(str)              # recording failed (disk error etc.)
    timeBad = Signal()                # "board time" is set, but the first field is not a clock

    def __init__(self):
        super().__init__()
        self.lock = threading.RLock()
        self._thread = None
        self._src = None
        self._name = ""
        self.labels = None            # current field labels (None entries for unlabelled)
        self.nfields = 0
        self.cfg = {"scale": [], "offset": [], "power": None, "time": "pc", "raw_log": False}
        self.store = None
        self.dec = None
        self.period = 0.0
        self._t_prev = None
        self._t_floor = None
        self._time_bad = False
        self._board_ref = None
        self._measured_dt = None      # time between data lines (running estimate)
        self._halt = False            # set after a write error: no more writes to this store
        self._stop = None
        self.rec_count = 0
        self.dropped = 0
        self.clock = SteadyClock()

    # ---- connection ------------------------------------------------------------
    def connect_source(self, port, baud=115200, on_connect=""):
        self.disconnect_source()
        src = DemoSource() if port == DEMO else SerialSource(port, baud, on_connect)
        self._name = port
        self.labels, self.nfields = None, 0
        self._board_ref = None
        self._time_bad = False
        self._measured_dt = None
        self._stop = threading.Event()        # one per thread: an old thread can never come back
        self._thread = threading.Thread(target=self._loop, args=(src, self._stop), daemon=True, name="reader")
        self._thread.start()

    def disconnect_source(self):
        if self._stop:
            self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None
        self.state.emit("idle", "")

    def is_connected(self):
        return self._thread is not None and self._thread.is_alive()

    def send(self, text):
        src = self._src
        if src:
            try:
                src.write(text)
            except Exception as e:
                self.log.emit(f"Send failed: {e}")

    # ---- recording ------------------------------------------------------------
    def start_recording(self, store, period, after=None):
        """after: time of the last stored sample when a session is continued."""
        with self.lock:
            self._t_floor = after
            self.store = store
            self.period = period
            self.dec = Decimator(period, store.n) if period > 0 else None
            self._t_prev = None
            self._halt = False
            self.rec_count = 0
            self.dropped = 0

    def stop_recording(self):
        with self.lock:
            st = self.store
            if st is None:
                return None
            try:
                if self.dec:
                    out = self.dec.flush()
                    if out:
                        self._write_buckets(out)
            except Exception as e:
                self.log.emit(f"Error while stopping: {e}")
            self.store = None
            self.dec = None
            try:
                st.finish()
            except Exception as e:
                self.log.emit(f"Error while closing the session: {e}")
            return st

    # ---- thread ----------------------------------------------------------------
    def _loop(self, src, stop):
        buf = b""
        names_hdr = None
        batch_t, batch_v = [], []
        last_proc = time.monotonic()
        n_data = n_text = n_bytes = 0
        rate_t = time.monotonic()
        log_budget, log_t = 30, time.monotonic()
        connected = False
        last_err = None
        last_t = 0.0
        last_line = None              # monotonic time of the last data line
        hist, total = deque(), 0      # (time, lines received until then)
        clock = self.clock
        while not stop.is_set():
            if not connected:
                self.state.emit("connecting", self._name)
                try:
                    src.open()
                    self._src = src
                    connected = True
                    last_err = None
                    buf = b""
                    self.state.emit("connected", self._name)
                    self.log.emit(f"Connected to {self._name}")
                except Exception as e:
                    msg = explain_error(e, self._name)
                    self.state.emit("retry", msg)
                    if msg != last_err:
                        self.log.emit(msg)
                        last_err = msg
                    stop.wait(2.0)
                    continue
            try:
                chunk = src.read()
            except Exception as e:
                self.log.emit(f"Connection lost: {explain_error(e, self._name)}")
                self._src = None
                try:
                    src.close()
                except Exception:
                    pass
                connected = False
                self.state.emit("retry", "Connection lost")
                continue
            now = clock.now()
            mono = time.monotonic()
            raw_log = self.cfg.get("raw_log")
            if chunk:
                n_bytes += len(chunk)
                buf += chunk
                if len(buf) > 1 << 20:
                    buf = buf[-4096:]
                if b"\n" in buf:
                    *lines, buf = buf.split(b"\n")
                    n = len(lines)
                    step = self._measured_dt or 0.0
                    got = 0
                    for k, raw in enumerate(lines):
                        # lines that arrived in one USB packet get spread-out times
                        t = now - (n - 1 - k) * step
                        if t < last_t:
                            t = last_t
                        last_t = t
                        text = raw.decode("utf-8", "ignore")
                        p = parse_line(text)
                        if p is None:
                            continue
                        if raw_log or p[0] != "data":
                            if mono - log_t > 1:
                                log_budget, log_t = 30, mono
                            if log_budget > 0:
                                log_budget -= 1
                                self.log.emit(("< " if raw_log else "") + text.strip())
                        if p[0] == "data":
                            labels, vals = p[1], p[2]
                            if labels is None and names_hdr and len(names_hdr) == len(vals):
                                labels = names_hdr
                            if self._fields_changed(labels, len(vals)):
                                if self.store is not None:
                                    self.dropped += 1
                                    continue
                                if batch_t:               # finish the old format first
                                    self._safe_process(batch_t, batch_v)
                                    batch_t, batch_v = [], []
                                self.labels = labels or [None] * len(vals)
                                self.nfields = len(vals)
                                self.fieldsChanged.emit(list(self.labels))
                            batch_t.append(t)
                            batch_v.append(vals)
                            n_data += 1
                            got += 1
                        elif p[0] == "names":
                            names_hdr = p[1]
                        else:
                            n_text += 1
                    if got:
                        # line rate = lines counted over the last seconds (exact, also for bursts)
                        d = self._measured_dt
                        if d and mono - last_line > max(2.0, 5 * d):
                            hist.clear()                  # a pause, or a new rate: start again
                            self._measured_dt = None
                        total += got
                        hist.append((mono, total))
                        while len(hist) > 4 and mono - hist[1][0] > 3.0:
                            hist.popleft()
                        if len(hist) > 1 and mono > hist[0][0]:
                            self._measured_dt = (mono - hist[0][0]) / (total - hist[0][1])
                        last_line = mono
            if batch_t and mono - last_proc >= 0.05:
                self._safe_process(batch_t, batch_v)
                batch_t, batch_v = [], []
                last_proc = mono
            if mono - rate_t >= 1.0:
                dt_ = mono - rate_t
                d = self._measured_dt
                age = (mono - last_line) if last_line is not None else None
                if d and age is not None and age < max(3 * d, 2.0):
                    r = 1.0 / d                   # steady value, also for boards slower than 1 line/s
                elif n_data:
                    r = n_data / dt_
                elif d is None and age is not None and age < 10:
                    r = 1.0 / max(age, 1.0)       # only one line so far: rough value until the second
                else:
                    r = 0.0
                self.health.emit({"rate": r, "bytes": n_bytes / dt_, "text": n_text, "dropped": self.dropped,
                                  "age": age, "clock_step": clock.stepped})
                clock.stepped = 0.0
                n_data = n_text = n_bytes = 0
                rate_t = mono
        if batch_t:
            self._safe_process(batch_t, batch_v)
        if self._src is src:
            self._src = None
        try:
            src.close()
        except Exception:
            pass

    def _safe_process(self, batch_t, batch_v):
        """The reader thread must never die: any error is reported instead."""
        try:
            self._process(np.array(batch_t), np.array(batch_v, dtype=float))
        except Exception as e:
            self._fail(e)

    def _fail(self, e):
        import traceback
        self.log.emit("Recording error: " + "".join(traceback.format_exception_only(type(e), e)).strip())
        if self.store is not None and not self._halt:
            self._halt = True            # stop writing; the GUI closes the session
            self.failed.emit(str(e))

    def _fields_changed(self, labels, n):
        if n != self.nfields:
            return True
        if labels is not None and self.labels is not None and list(labels) != list(self.labels):
            return True
        return False

    def _process(self, t, v):
        with self.lock:
            cfg = self.cfg
            if v.ndim != 2:
                return
            if cfg.get("time") in ("ms", "s", "us"):
                k = {"ms": 1e-3, "s": 1.0, "us": 1e-6}[cfg["time"]]
                bt = v[:, 0] * k
                v = v[:, 1:]
                if self._board_ref is None or bt[0] < self._board_ref[1] - 1:
                    self._board_ref = (t[0], bt[0])     # first sample or board reset
                pc = t[-1] - self._board_ref[0]
                if not self._time_bad and pc > 5.0 and bt[-1] - self._board_ref[1] < 0.2 * pc:
                    self._time_bad = True               # not a clock (e.g. the voltage): use the PC clock
                    self.timeBad.emit()
                if not self._time_bad:
                    t = self._board_ref[0] + (bt - self._board_ref[1])
            n = v.shape[1]
            sc = list(cfg.get("scale") or [])[:n]
            of = list(cfg.get("offset") or [])[:n]
            sc += [1.0] * (n - len(sc))
            of += [0.0] * (n - len(of))
            v = v * np.array(sc) + np.array(of)
            pw = cfg.get("power")
            if pw and pw[0] < n and pw[1] < n:
                v = np.column_stack([v, v[:, pw[0]] * v[:, pw[1]]])
            self.live.emit(v[-1].copy())
            st = self.store
            if st is None or self._halt or v.shape[1] != st.n:
                return
            if self.dec:
                out = self.dec.push(t, v)
                if out:
                    self._write_buckets(out)
            else:
                self._write(t, v)

    def _write_buckets(self, out):
        t = np.array([o[0] for o in out])
        v = np.array([o[1] for o in out])
        lo = np.array([o[2] for o in out])
        hi = np.array([o[3] for o in out])
        self._write(t, v, lo, hi)

    def _write(self, t, v, lo=None, hi=None):
        st = self.store
        if st is None or len(t) == 0:
            return
        rec = np.zeros(len(t), raw_dtype(st.n, st.layout))
        # real time between stored samples: the larger of the setting and what the board sends
        period = max(self.period, st.dt, self._measured_dt or 0.0)
        if self._t_prev is None and self._t_floor is not None:
            t = np.maximum(t, self._t_floor)                # a continued session never goes back in time
        prev = self._t_prev if self._t_prev is not None else t[0] - period
        t = np.maximum.accumulate(np.maximum(t, prev))      # never go back in time
        rec["t"] = t
        rec["v"] = v
        if st.layout == "mmm":
            rec["lo"] = v if lo is None else lo
            rec["hi"] = v if hi is None else hi
        rec["w"] = np.clip(np.diff(t, prepend=prev), 0, 5 * period)
        self._t_prev = float(t[-1])
        st.append(rec)
        self.rec_count += len(rec)
        self.recorded.emit(len(rec))
