"""
Disk storage for long captures.

A session is a folder:
    meta.json   channels, settings, notes, markers, measurements
    raw.bin     one fixed-size record per stored sample
    lod1.bin..  summary levels; each record summarises F records of the level below
                (min, max, time-weighted sum and sum of squares)

Records are appended and flushed continuously, so a crash or power loss keeps
everything written up to the last second. The summary levels make it possible
to draw, measure and search months of data without loading it into memory.
"""
import json
import math
import os
import shutil
import sys
import threading
import time
import zipfile

import numpy as np

F = 16            # children per summary record
IDX_STEP = 256    # keep the time of every 256th record in memory
CHUNK = 1 << 18   # records per read when scanning
APP = "VIP Profiler"
EXT = ".vip"


# --------------------------------------------------------------------------
def raw_dtype(n, layout):
    f = [("t", "f8"), ("w", "f4"), ("v", "f4", (n,))]
    if layout == "mmm":
        f += [("lo", "f4", (n,)), ("hi", "f4", (n,))]
    return np.dtype(f)


def node_dtype(n):
    return np.dtype([("t0", "f8"), ("t1", "f8"), ("w", "f8"),
                     ("lo", "f4", (n,)), ("hi", "f4", (n,)),
                     ("s1", "f8", (n,)), ("s2", "f8", (n,))])


def pid_alive(pid):
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = wintypes.DWORD()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------
class Series:
    """Append-only file of fixed-size records with a sparse time index.

    Writes are unbuffered and all-or-nothing: if a write fails (disk full, drive removed)
    the file is cut back to the last complete record, so records never get misaligned."""

    def __init__(self, path, dtype, tkey, writable):
        self.path, self.dtype, self.tkey = path, np.dtype(dtype), tkey
        self.rec = self.dtype.itemsize
        self.lock = threading.RLock()
        self.broken = False
        if not os.path.exists(path):
            open(path, "ab").close()
        size = os.path.getsize(path)
        self.count = size // self.rec
        if writable and size != self.count * self.rec:      # torn record after a power loss
            with open(path, "r+b") as f:
                f.truncate(self.count * self.rec)
        self._wf = open(path, "ab", buffering=0) if writable else None
        self._rf = open(path, "rb", buffering=0)
        self._idx = np.empty(1024)
        self._nidx = 0
        if self.count:
            self._build_index()

    # ---- sparse index (time of every IDX_STEP-th record) ----
    def _idx_add(self, vals):
        n = len(vals)
        if self._nidx + n > len(self._idx):
            new = np.empty(max(2 * len(self._idx), self._nidx + n))
            new[:self._nidx] = self._idx[:self._nidx]
            self._idx = new
        self._idx[self._nidx:self._nidx + n] = vals
        self._nidx += n

    def _build_index(self):
        self._nidx = 0
        step = IDX_STEP * 1024
        for i0 in range(0, self.count, step):
            a = self.read(i0, min(i0 + step, self.count))
            self._idx_add(a[self.tkey][::IDX_STEP])

    def index(self):
        return self._idx[:self._nidx]

    # ---- writing ----
    def append(self, arr):
        if len(arr) == 0:
            return
        if self.broken:
            raise OSError("The session file is damaged; recording cannot continue.")
        data = np.ascontiguousarray(arr, dtype=self.dtype).tobytes()
        with self.lock:
            try:
                mv = memoryview(data)
                off = 0
                while off < len(mv):
                    off += self._wf.write(mv[off:]) or 0
            except Exception:
                try:                                   # roll back the partial write
                    self._wf.truncate(self.count * self.rec)
                except Exception:
                    self.broken = True
                raise
            n0 = self.count
            first = (-n0) % IDX_STEP
            if first < len(arr):
                self._idx_add(arr[self.tkey][first::IDX_STEP])
            self.count = n0 + len(arr)

    def truncate(self, n):
        """Drop an inconsistent tail (used on recovery)."""
        with self.lock:
            writable = self._wf is not None
            if self._wf:
                self._wf.close()
            self._rf.close()
            with open(self.path, "r+b") as f:
                f.truncate(n * self.rec)
            self._wf = open(self.path, "ab", buffering=0) if writable else None
            self._rf = open(self.path, "rb", buffering=0)
            self.count = n
            self._build_index()

    def fsync(self):
        if self._wf:
            with self.lock:
                try:
                    os.fsync(self._wf.fileno())
                except OSError:
                    pass

    # ---- reading ----
    def read(self, i0, i1):
        i0 = max(0, i0)
        i1 = min(i1, self.count)
        if i1 <= i0 or self._rf.closed:
            return np.zeros(0, self.dtype)
        buf = bytearray((i1 - i0) * self.rec)
        mv = memoryview(buf)
        got = 0
        with self.lock:
            self._rf.seek(i0 * self.rec)
            while got < len(buf):
                k = self._rf.readinto(mv[got:])
                if not k:
                    break
                got += k
        n = got // self.rec
        return np.frombuffer(buf, self.dtype, count=n)

    def find(self, t):
        """Index of the first record with time >= t."""
        with self.lock:
            if self.count == 0:
                return 0
            b = int(np.searchsorted(self.index(), t, "right")) - 1
            if b < 0:
                return 0
            i0 = b * IDX_STEP
            blk = self.read(i0, min(i0 + IDX_STEP, self.count))[self.tkey]
            return i0 + int(np.searchsorted(blk, t, "left"))

    def close(self):
        with self.lock:
            if self._wf:
                self._wf.close()
                self._wf = None
            self._rf.close()
            self.count = 0          # a closed series reads as empty


# --------------------------------------------------------------------------
class Stats:
    """Accumulates min / max / time-weighted sums over node arrays."""

    def __init__(self, n):
        self.n = n
        self.lo = np.full(n, np.inf)
        self.hi = np.full(n, -np.inf)
        self.lo_at = [None] * n   # (level, index)
        self.hi_at = [None] * n
        self.s1 = np.zeros(n)
        self.s2 = np.zeros(n)
        self.w = 0.0
        self.t_first = math.inf
        self.t_last = -math.inf
        self.samples = 0

    def add(self, nodes, level, base, raw_count):
        if len(nodes) == 0:
            return
        lo, hi = nodes["lo"], nodes["hi"]
        ilo = np.argmin(lo, axis=0)
        ihi = np.argmax(hi, axis=0)
        for c in range(self.n):
            v = float(lo[ilo[c], c])
            if v < self.lo[c]:
                self.lo[c], self.lo_at[c] = v, (level, base + int(ilo[c]))
            v = float(hi[ihi[c], c])
            if v > self.hi[c]:
                self.hi[c], self.hi_at[c] = v, (level, base + int(ihi[c]))
        self.s1 += nodes["s1"].sum(axis=0)
        self.s2 += nodes["s2"].sum(axis=0)
        self.w += float(nodes["w"].sum())
        self.t_first = min(self.t_first, float(nodes["t0"][0]))
        self.t_last = max(self.t_last, float(nodes["t1"][-1]))
        self.samples += raw_count


def group(nodes, k=F):
    """Reduce node array in groups of k (len must be a multiple of k)."""
    m = len(nodes) // k
    g = nodes[: m * k].reshape(m, k)
    out = np.zeros(m, nodes.dtype)
    out["t0"] = g["t0"][:, 0]
    out["t1"] = g["t1"][:, -1]
    out["w"] = g["w"].sum(axis=1)
    out["lo"] = g["lo"].min(axis=1)
    out["hi"] = g["hi"].max(axis=1)
    out["s1"] = g["s1"].sum(axis=1)
    out["s2"] = g["s2"].sum(axis=1)
    return out


# --------------------------------------------------------------------------
class Store:
    def __init__(self, folder, meta=None, writable=False):
        self.folder = folder
        self.lock = threading.RLock()
        mp = os.path.join(folder, "meta.json")
        if meta is None:
            with open(mp, "r", encoding="utf-8") as f:
                meta = json.load(f)
        self.meta = meta
        self.n = len(meta["channels"])
        self.layout = meta.get("layout", "mean")
        self.rdt = raw_dtype(self.n, self.layout)
        self.ndt = node_dtype(self.n)
        self.writable = writable
        self.raw = Series(os.path.join(folder, "raw.bin"), self.rdt, "t", writable)
        self.levels = [self.raw]
        L = 1
        while os.path.exists(self._lod_path(L)):
            self.levels.append(Series(self._lod_path(L), self.ndt, "t0", writable))
            L += 1
        self._pending = {}
        self._meta_lock = threading.Lock()
        self._last_fsync = time.time()
        self._last_t = None
        self._repair()
        if self.raw.count:
            # the files are the truth (meta.json may be older after a crash)
            first = self.raw.read(0, 1)
            last = self.raw.read(self.raw.count - 1, self.raw.count)
            self.meta["t_start"] = float(first["t"][0])
            self.meta["t_end"] = float(last["t"][0])
            self._last_t = self.meta["t_end"]
        self.dt = self.meta.get("dt")
        if not self.dt:
            self.dt = self._measure_dt() or float(self.meta.get("period") or 0.1)
        if writable and not self.save_meta():
            raise OSError(f"Cannot write to {folder}")

    # ---- creation / opening -------------------------------------------------
    @classmethod
    def create(cls, root, channels, layout, period, source):
        os.makedirs(root, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        folder = os.path.join(root, f"session_{stamp}_{os.getpid() % 10000:04d}")
        k = 1
        while os.path.exists(folder):
            folder = os.path.join(root, f"session_{stamp}_{k}")
            k += 1
        os.makedirs(folder)
        meta = {
            "app": APP, "version": 1, "created": time.time(),
            "channels": channels, "layout": layout, "period": period,
            "source": source, "status": "recording", "pid": os.getpid(),
            "t_start": None, "t_end": None, "saved_to": None,
            "notes": "", "markers": [], "measurements": [], "view": None,
        }
        return cls(folder, meta, writable=True)

    def _lod_path(self, L):
        return os.path.join(self.folder, f"lod{L}.bin")

    def _repair(self):
        """Make summary levels consistent with the level below (after a crash)."""
        for L in range(1, len(self.levels)):
            child = self.levels[L - 1].count
            if self.levels[L].count > child // F:
                if self.writable:
                    self.levels[L].truncate(child // F)
        if not self.writable:
            return
        # rebuild missing summary records and the in-memory pending tails
        L = 1
        while L - 1 < len(self.levels):
            child = self.levels[L - 1]
            have = self.levels[L].count if L < len(self.levels) else 0
            start = have * F
            full_end = start + ((child.count - start) // F) * F
            if full_end > start:
                ser = self._level(L)
                for i0 in range(start, full_end, CHUNK):
                    i1 = min(i0 + CHUNK, full_end)
                    ser.append(group(self._as_nodes(child.read(i0, i1), L - 1)))
            if child.count > full_end:
                self._pending[L] = self._as_nodes(child.read(full_end, child.count), L - 1)
            L += 1

    def seal(self):
        """Close write handles (session becomes read-only data)."""
        with self.lock:
            for s in self.levels:
                if s._wf:
                    s._wf.close()
                    s._wf = None
            self.writable = False

    def resume(self):
        """Make a finished (or opened) session writable again, to add data after the old data."""
        with self.lock:
            for s in self.levels:
                if s._wf is None:
                    s._wf = open(s.path, "ab", buffering=0)
            self.writable = True
            self._last_t = None                 # the break must not count as a sample period
            self.meta["status"] = "recording"
            self.meta["pid"] = os.getpid()
            self.save_meta()

    def _level(self, L):
        while len(self.levels) <= L:
            ser = Series(self._lod_path(len(self.levels)), self.ndt, "t0", True)
            if ser.count:            # a left-over file from before a crash: start it again
                ser.truncate(0)
            self.levels.append(ser)
        return self.levels[L]

    def _as_nodes(self, a, level):
        if level > 0:
            return a.copy()
        out = np.zeros(len(a), self.ndt)
        t = a["t"]
        w = a["w"].astype("f8")
        v = a["v"].astype("f8")
        out["t0"] = t
        out["t1"] = t
        out["w"] = w
        if self.layout == "mmm":
            out["lo"] = a["lo"]
            out["hi"] = a["hi"]
        else:
            out["lo"] = a["v"]
            out["hi"] = a["v"]
        out["s1"] = v * w[:, None]
        out["s2"] = v * v * w[:, None]
        return out

    # ---- writing ---------------------------------------------------------------
    def append(self, rec):
        """rec: structured array with raw dtype."""
        if len(rec) == 0:
            return
        with self.lock:
            first = self.meta["t_start"] is None
            if first:                               # times are set before the data becomes visible
                self.meta["t_start"] = float(rec["t"][0])
            self.meta["t_end"] = float(rec["t"][-1])
            self.raw.append(rec)
            nodes = self._as_nodes(rec, 0)
            L = 1
            while True:
                p = self._pending.get(L)
                buf = nodes if p is None or len(p) == 0 else np.concatenate([p, nodes])
                k = (len(buf) // F) * F
                self._pending[L] = buf[k:].copy()
                if k == 0:
                    break
                parent = group(buf[:k])
                self._level(L).append(parent)
                nodes = parent
                L += 1
            self._track_dt(rec["t"])
            if first:
                self.save_meta()
            if time.time() - self._last_fsync > 10:
                self.fsync()

    def fsync(self):
        for s in self.levels:
            s.fsync()
        self.save_meta()
        self._last_fsync = time.time()

    def save_meta(self):
        """Write meta.json. Safe from any thread; never raises (returns False on failure)."""
        with self._meta_lock:
            data = None
            for _ in range(5):
                try:
                    data = json.dumps(self.meta, indent=1)
                    break
                except RuntimeError:        # changed by another thread while writing
                    time.sleep(0.005)
            if data is None:
                return False
            mp = os.path.join(self.folder, "meta.json")
            tmp = mp + ".tmp"
            for attempt in range(6):
                try:
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.write(data)
                    os.replace(tmp, mp)
                    return True
                except OSError:             # e.g. antivirus holding the file for a moment
                    time.sleep(0.03 * (attempt + 1))
            return False

    # ---- sample period estimate (from the data, not from the settings) ----
    def _measure_dt(self):
        a = self.raw.read(0, min(self.raw.count, 4097))["t"]
        d = np.diff(a)
        d = d[d > 0]
        return float(np.median(d)) if len(d) else None

    def _track_dt(self, t):
        d = np.diff(t, prepend=self._last_t) if self._last_t is not None else np.diff(t)
        self._last_t = float(t[-1])
        d = d[d > 0]
        if len(d) == 0:
            return
        m = float(np.median(d))
        if self.count <= len(t) + 1:                    # first data: take it as it is
            self.dt = m
        else:                                           # follow slowly, ignore single long gaps
            self.dt += 0.2 * (min(m, 3 * self.dt) - self.dt)
        self.meta["dt"] = self.dt

    def finish(self):
        """Stop writing. Data stays in the temp folder until saved/discarded."""
        with self.lock:
            self.fsync()
            if self.meta.get("status") == "recording":
                self.meta["status"] = "unsaved"
            self.save_meta()

    def close(self):
        with self.lock:
            for s in self.levels:
                s.close()

    def delete(self):
        self.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    # ---- basic info --------------------------------------------------------------
    @property
    def count(self):
        return self.raw.count

    @property
    def t_start(self):
        return self.meta.get("t_start")

    @property
    def t_end(self):
        return self.meta.get("t_end") or self.meta.get("t_start")

    def duration(self):
        if self.t_start is None:
            return 0.0
        return (self.t_end or self.t_start) - self.t_start

    def gap(self):
        """Longest time between two samples that still counts as continuous data."""
        return max(4 * self.dt, 0.05)

    def disk_size(self):
        tot = 0
        for s in self.levels:
            try:
                tot += os.path.getsize(s.path)
            except OSError:
                pass
        return tot

    def _cnt(self, L):
        if L == 0:
            return self.raw.count
        if L >= len(self.levels):
            return 0
        return min(self.levels[L].count, self._cnt(L - 1) // F)

    def nodes(self, L, i0, i1):
        return self._as_nodes(self.levels[L].read(i0, min(i1, self._cnt(L))), L)

    # ---- drawing -----------------------------------------------------------------
    def _cover(self, L, r0, r1, out):
        """Collect node arrays covering raw range [r0, r1) using levels <= L."""
        if r1 <= r0:
            return
        if L == 0:
            for a in range(r0, r1, CHUNK):
                out.append((0, a, self.nodes(0, a, min(a + CHUNK, r1))))
            return
        s = F ** L
        j0 = r0 // s
        j1 = min(-(-r1 // s), self._cnt(L))
        if j1 > j0:
            out.append((L, j0, self.nodes(L, j0, j1)))
            end = j1 * s
        else:
            end = r0
        if end < r1:
            self._cover(L - 1, max(end, r0), r1, out)

    def view(self, ta, tb, px):
        """Data to draw the range [ta, tb] on px pixels.

        Dense data is reduced to one point per pixel column (min, max and mean of everything
        inside the column). Columns sit on a fixed time grid with a width that is a power of
        two, so the picture does not change while the view scrolls or the log grows.
        Returns None or a dict: x, lo, hi, mean, conn, binned, bw."""
        with self.lock:
            if self.count == 0:
                return None
            i0 = max(0, self.raw.find(ta) - 1)
            i1 = min(self.count, self.raw.find(tb) + 1)
            if i1 <= i0:
                return None
            n = i1 - i0
            px = max(int(px), 50)
            bw = 2.0 ** math.ceil(math.log2(max(tb - ta, 1e-9) / px))
            dt = self.dt
            gap = self.gap()
            if dt > bw / 2 and n <= 8 * px:              # fewer than 2 samples per column: draw them all
                nd = self.nodes(0, i0, i1)
                x = nd["t0"]
                conn = np.ones(len(nd), bool)
                conn[:-1] = np.diff(x) <= gap
                w = nd["w"][:, None]
                with np.errstate(invalid="ignore", divide="ignore"):
                    mean = np.where(w > 0, nd["s1"] / w, (nd["lo"].astype(float) + nd["hi"]) / 2)
                return {"x": x, "lo": nd["lo"], "hi": nd["hi"], "mean": mean, "conn": conn,
                        "binned": False, "bw": bw}
            L = 0
            while L + 1 < len(self.levels) and (F ** (L + 1)) * dt <= bw / 2:
                L += 1
            while L + 1 < len(self.levels) and n / F ** L > 64 * px:
                L += 1
            parts = []
            self._cover(L, i0, i1, parts)
        if not parts:
            return None
        nd = np.concatenate([p[2] for p in parts])
        bid = np.floor((nd["t0"] + nd["t1"]) * (0.5 / bw)).astype(np.int64)
        start = np.flatnonzero(np.diff(bid, prepend=bid[0] - 1))
        end = np.append(start[1:], len(nd)) - 1
        lo = np.minimum.reduceat(nd["lo"], start, axis=0)
        hi = np.maximum.reduceat(nd["hi"], start, axis=0)
        s1 = np.add.reduceat(nd["s1"], start, axis=0)
        w = np.add.reduceat(nd["w"], start)[:, None]
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(w > 0, s1 / w, (lo.astype(float) + hi) / 2)
        t0g, t1g = nd["t0"][start], nd["t1"][end]
        x = np.clip((bid[start] + 0.5) * bw, t0g, t1g)
        conn = np.ones(len(x), bool)
        conn[:-1] = (t0g[1:] - t1g[:-1]) <= max(gap, bw)
        return {"x": x, "lo": lo, "hi": hi, "mean": mean, "conn": conn, "binned": True, "bw": bw}

    def value_at(self, t):
        """(time, values) of the stored sample closest to t, or None."""
        with self.lock:
            if self.count == 0:
                return None
            i = self.raw.find(t)
            a = self.raw.read(max(0, i - 1), min(self.count, i + 1))
        if len(a) == 0:
            return None
        k = int(np.argmin(np.abs(a["t"] - t)))
        if abs(a["t"][k] - t) > self.gap():
            return None
        return float(a["t"][k]), a["v"][k].astype(float)

    # ---- statistics ----------------------------------------------------------------
    def _agg(self, L, i0, i1, acc):
        if i1 <= i0:
            return
        top = len(self.levels) - 1
        if L < top and i1 - i0 > 2 * F:
            p0 = -(-i0 // F)
            p1 = min(i1 // F, self._cnt(L + 1))
            if p1 > p0:
                self._agg(L, i0, p0 * F, acc)
                self._agg(L + 1, p0, p1, acc)
                self._agg(L, p1 * F, i1, acc)
                return
        for a in range(i0, i1, CHUNK):
            b = min(a + CHUNK, i1)
            acc.add(self.nodes(L, a, b), L, a, (b - a) * F ** L)

    def _locate(self, at, c, kind):
        """Descend from a summary record to the raw sample holding the extreme."""
        L, i = at
        key = "hi" if kind == "max" else "lo"
        while L > 0:
            ch = self.nodes(L - 1, i * F, i * F + F)
            if len(ch) == 0:
                break
            k = int(np.argmax(ch[key][:, c]) if kind == "max" else np.argmin(ch[key][:, c]))
            i, L = i * F + k, L - 1
        r = self.raw.read(i, i + 1)
        return float(r["t"][0]) if len(r) else None

    def stats(self, ta, tb):
        """Per-channel statistics over [ta, tb). Returns list of dicts or None."""
        with self.lock:
            if self.count == 0:
                return None
            i0 = self.raw.find(ta)
            i1 = self.raw.find(tb)
            if i1 <= i0:
                return None
            acc = Stats(self.n)
            self._agg(0, i0, i1, acc)
            out = []
            w = acc.w if acc.w > 0 else 1.0
            for c in range(self.n):
                mean = acc.s1[c] / w
                msq = acc.s2[c] / w
                out.append({
                    "min": acc.lo[c], "max": acc.hi[c],
                    "t_min": self._locate(acc.lo_at[c], c, "min") if acc.lo_at[c] else None,
                    "t_max": self._locate(acc.hi_at[c], c, "max") if acc.hi_at[c] else None,
                    "mean": mean, "rms": math.sqrt(max(msq, 0.0)),
                    "std": math.sqrt(max(msq - mean * mean, 0.0)),
                    "pp": acc.hi[c] - acc.lo[c], "integral": acc.s1[c],
                })
            return {"channels": out, "t0": acc.t_first, "t1": acc.t_last,
                    "span": max(0.0, tb - ta), "active": acc.w, "samples": i1 - i0}

    def peaks(self, c, ta, tb, threshold=None, min_sep=0.0, count=20, kind="max"):
        """Find local maxima (or minima) of channel c. Returns [(t, value)]."""
        with self.lock:
            i0 = self.raw.find(ta)
            i1 = self.raw.find(tb)
            if i1 <= i0:
                return []
            L = 0
            while L + 1 < len(self.levels) and (i1 - i0) / F ** L > 200_000:
                L += 1
            parts = []
            self._cover(L, i0, i1, parts)
        if not parts:
            return []
        lv = np.concatenate([np.full(len(p[2]), p[0]) for p in parts])
        ix = np.concatenate([p[1] + np.arange(len(p[2])) for p in parts])
        nd = np.concatenate([p[2] for p in parts])
        y = (nd["hi"][:, c] if kind == "max" else -nd["lo"][:, c]).astype(float)
        t = (nd["t0"] + nd["t1"]) * 0.5
        pad = np.concatenate([[-np.inf], y, [-np.inf]])
        cand = np.where((pad[1:-1] >= pad[:-2]) & (pad[1:-1] >= pad[2:]))[0]
        if threshold is not None:
            thr = threshold if kind == "max" else -threshold
            cand = cand[y[cand] >= thr]
        cand = cand[np.argsort(-y[cand], kind="stable")]
        chosen = []
        for k in cand:
            if all(abs(t[k] - t[j]) >= min_sep for j in chosen):
                chosen.append(k)
                if len(chosen) >= count:
                    break
        out = []
        for k in chosen:
            tt = self._locate((int(lv[k]), int(ix[k])), c, kind)
            val = y[k] if kind == "max" else -y[k]
            out.append((tt if tt is not None else float(t[k]), float(val)))
        out.sort(key=lambda p: -p[1] if kind == "max" else p[1])
        return out

    # ---- export ---------------------------------------------------------------------
    def export_csv(self, path, ta, tb, chans, avg=0.0, progress=None, sep=",", dec="."):
        """Write CSV. chans = channel indexes. avg = averaging window (s).
        sep/dec = column separator and decimal sign (';' and ',' for European Excel)."""
        import datetime as dt
        names = [self.meta["channels"][c] for c in chans]
        head = ["time", "elapsed_s"] + [
            f'{ch["name"]} ({ch["unit"]})' if ch.get("unit") else ch["name"] for ch in names]
        i0 = self.raw.find(ta)
        i1 = self.raw.find(tb)
        t0 = self.t_start or 0.0
        total = max(1, i1 - i0)
        rows = 0

        def block(f, t, vals):
            if len(t) == 0:
                return
            off = dt.datetime.fromtimestamp(float(t[0])).astimezone().utcoffset().total_seconds()
            ms = np.round((t + off) * 1000.0).astype("int64").astype("datetime64[ms]")
            ts = np.char.replace(np.datetime_as_string(ms, unit="ms"), "T", " ")
            cols = [np.char.mod("%.6f", t - t0)] + [np.char.mod("%.7g", vals[:, k]) for k in range(vals.shape[1])]
            if dec != ".":
                cols = [np.char.replace(c, ".", dec) for c in cols]
            line = ts
            for c in cols:
                line = np.char.add(np.char.add(line, sep), c)
            f.write("\n".join(line.tolist()))
            f.write("\n")

        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(sep.join(head) + "\n")
            carry = None   # open averaging bucket: (id, sum v*w, sum w)
            for a in range(i0, i1, CHUNK):
                b = min(a + CHUNK, i1)
                r = self.raw.read(a, b)
                v = r["v"][:, chans].astype(float)
                if avg <= 0:
                    block(f, r["t"], v)
                    rows += len(r)
                else:
                    w = np.maximum(r["w"].astype(float), 1e-12)
                    bk = np.floor((r["t"] - ta) / avg).astype(np.int64)
                    ids, start = np.unique(bk, return_index=True)
                    sv = np.add.reduceat(v * w[:, None], start, axis=0)
                    sw = np.add.reduceat(w, start)
                    if carry is not None and len(ids) and ids[0] == carry[0]:
                        sv[0] += carry[1]
                        sw[0] += carry[2]
                    elif carry is not None:
                        block(f, np.array([ta + (carry[0] + 0.5) * avg]), (carry[1] / carry[2])[None, :])
                        rows += 1
                    if len(ids) > 1:
                        block(f, ta + (ids[:-1] + 0.5) * avg, sv[:-1] / sw[:-1, None])
                        rows += len(ids) - 1
                    carry = (ids[-1], sv[-1], sw[-1])
                if progress and not progress((b - i0) / total):
                    return rows
            if carry is not None:
                block(f, np.array([ta + (carry[0] + 0.5) * avg]), (carry[1] / carry[2])[None, :])
                rows += 1
        return rows

    # ---- archive ------------------------------------------------------------------
    def save_archive(self, path, progress=None):
        """Write a .vip file. Works while recording: it copies a consistent snapshot
        without blocking the recorder."""
        with self.lock:
            self.fsync()
            meta = json.loads(json.dumps(self.meta))
            meta["status"] = "closed"
            meta["edited"] = False
            files = [(os.path.basename(s.path), s.path, self._cnt(L) * s.rec)
                     for L, s in enumerate(self.levels)]
        total = max(1, sum(f[2] for f in files))
        done = 0
        tmp = path + ".part"
        ok = True
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
                z.writestr("meta.json", json.dumps(meta, indent=1))
                for name, src_path, size in files:
                    with open(src_path, "rb") as src, z.open(name, "w", force_zip64=True) as dst:
                        left = size
                        while left > 0 and ok:
                            b = src.read(min(8 << 20, left))
                            if not b:
                                break
                            dst.write(b)
                            left -= len(b)
                            done += len(b)
                            if progress and not progress(done / total):
                                ok = False
                    if not ok:
                        break
            if ok:
                os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if not ok:
            return False
        with self.lock:
            self.meta["saved_to"] = path
            self.meta["edited"] = False
            self.meta["saved_count"] = files[0][2] // self.raw.rec
            if self.meta.get("status") != "recording":
                self.meta["status"] = "saved"
            self.save_meta()
        return True


def open_archive(path, root, progress=None):
    os.makedirs(root, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(root, f"open_{stamp}_{abs(hash(path)) % 10000:04d}")
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        total = max(1, sum(i.file_size for i in infos))
        done = 0
        for info in infos:
            name = os.path.basename(info.filename)
            if not name or name != info.filename:
                continue  # ignore folders / unexpected paths
            with z.open(info) as src, open(os.path.join(folder, name), "wb") as dst:
                while True:
                    b = src.read(8 << 20)
                    if not b:
                        break
                    dst.write(b)
                    done += len(b)
                    if progress:
                        progress(done / total)
    with open(os.path.join(folder, "meta.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)
    meta["status"] = "saved"
    meta["saved_to"] = path
    meta["pid"] = os.getpid()
    with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    st = Store(folder, meta, writable=True)
    st.seal()
    return st


def _last_time(folder, meta):
    """Time of the last stored sample. meta.json is only written every 10 s, the data file is newer."""
    try:
        dt = raw_dtype(len(meta["channels"]), meta.get("layout", "mean"))
        path = os.path.join(folder, "raw.bin")
        n = os.path.getsize(path) // dt.itemsize
        if n == 0:
            return None
        with open(path, "rb") as f:
            f.seek((n - 1) * dt.itemsize)
            return float(np.frombuffer(f.read(dt.itemsize), dt)["t"][0])
    except (OSError, ValueError, KeyError):
        return None


def recoverable(root, open_folders=()):
    """Session folders left behind by a crash (status recording/unsaved, owner gone)."""
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        mp = os.path.join(folder, "meta.json")
        if folder in open_folders or not os.path.isfile(mp):
            continue
        try:
            with open(mp, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        if meta.get("app") != APP:
            continue
        if pid_alive(meta.get("pid")) and meta.get("pid") != os.getpid():
            continue
        if meta.get("status") in ("recording", "unsaved") and meta.get("t_start"):
            meta["t_end"] = _last_time(folder, meta) or meta.get("t_end")
            out.append((folder, meta))
        elif meta.get("status") in ("saved", "closed") or not meta.get("t_start"):
            shutil.rmtree(folder, ignore_errors=True)  # nothing to keep
    return out
