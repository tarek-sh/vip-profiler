"""Number and time formatting (SI prefixes, durations, clock times)."""
import datetime as _dt
import math

_PREFIXES = [(1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")]


def si(value, unit="", digits=4):
    """12.3456e-6, 'A' -> '12.35 µA'. digits = significant digits."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    if value == 0:
        return f"0 {unit}".strip() if unit else "0"
    a = abs(value)
    if not unit:
        # plain number, no prefix
        return _sig(value, digits)
    for f, p in _PREFIXES:
        if a >= f * 0.9995:
            return f"{_sig(value / f, digits)} {p}{unit}"
    f, p = _PREFIXES[-1]
    return f"{_sig(value / f, digits)} {p}{unit}"


def _sig(v, digits):
    if v == 0:
        return "0"
    mag = int(math.floor(math.log10(abs(v))))
    dec = max(0, digits - 1 - mag)
    return f"{v:.{dec}f}"


def si_scale(span, unit):
    """Pick a prefix for an axis span. Returns (factor, prefix_unit)."""
    a = abs(span) if span else 1.0
    if not unit:
        return 1.0, ""
    for f, p in _PREFIXES:
        if a >= f:
            return f, p + unit
    return _PREFIXES[-1][0], _PREFIXES[-1][1] + unit


def duration(sec, short=False):
    """Human duration: 0.000012 -> '12 µs', 75 -> '1 min 15 s', 90061 -> '1 d 1 h 1 min'."""
    if sec is None or (isinstance(sec, float) and math.isnan(sec)):
        return "–"
    s = abs(sec)
    sign = "-" if sec < 0 else ""
    if s < 1e-3:
        return f"{sign}{_sig(s * 1e6, 3)} µs"
    if s < 1:
        return f"{sign}{_sig(s * 1e3, 3)} ms"
    if s < 60:
        return f"{sign}{_sig(s, 4)} s"
    d, r = divmod(int(round(s)), 86400)
    h, r = divmod(r, 3600)
    m, ss = divmod(r, 60)
    parts = []
    if d:
        parts.append(f"{d} d")
    if h:
        parts.append(f"{h} h")
    if m:
        parts.append(f"{m} min")
    if ss and not d:
        parts.append(f"{ss} s")
    if short:
        parts = parts[:2]
    return sign + " ".join(parts) if parts else "0 s"


def clock(epoch, with_date=False, ms=False):
    t = _dt.datetime.fromtimestamp(epoch)
    s = t.strftime("%H:%M:%S")
    if ms:
        s += f".{int(t.microsecond / 1000):03d}"
    if with_date:
        s = t.strftime("%Y-%m-%d ") + s
    return s


def nbytes(n):
    for f, u in ((1 << 40, "TB"), (1 << 30, "GB"), (1 << 20, "MB"), (1 << 10, "kB")):
        if n >= f:
            return f"{n / f:.1f} {u}"
    return f"{int(n)} B"


def rate(r):
    """Sampling rate in samples per second -> short text."""
    if r is None or r <= 0:
        return "–"
    if r >= 1:
        return f"{r:,.0f} samples per second" if r >= 10 else f"{r:g} samples per second"
    p = 1 / r
    return f"1 sample every {duration(p)}"
