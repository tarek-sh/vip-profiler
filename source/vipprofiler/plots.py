"""Plot area: time ruler, stacked channel lanes, cursor, selection, markers, minimap."""
import datetime as dt
import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout,
                               QWidget)

from . import fmt
from . import theme as T
from .widgets import author_logo, discard, guard_wheel

LABEL_W = 150     # lane label column
AXIS_W = 62       # value axis column

pg.setConfigOptions(antialias=False, background=T.BG1, foreground=T.MUTED)

_NICE = []
for e in range(-6, 1):
    for m in (1, 2, 5):
        _NICE.append(m * 10.0 ** e)
_NICE = [s for s in _NICE if s < 10] + [10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200,
                                        10800, 21600, 43200, 86400, 172800, 604800, 1209600, 2592000]


def _nice_at_least(x):
    for s in _NICE:
        if s >= x * 0.999:
            return s
    return _NICE[-1] * math.ceil(x / _NICE[-1])


def _offset_text(v, minor):
    """Short '+x unit' text for a minor tick offset."""
    if minor < 1e-3:
        return f"+{v * 1e6:g} µs"
    if minor < 1:
        return f"+{v * 1e3:g} ms" if v < 0.9999 else f"+{v:g} s"
    if minor < 60:
        return f"+{v:g} s"
    if minor < 3600:
        return f"+{v / 60:g} min"
    if minor < 86400:
        return f"+{v / 3600:g} h"
    return f"+{v / 86400:g} d"


def _major_text(v, major):
    if abs(v) < 1e-12:
        return "0 s"
    if major < 1e-3:
        return f"{v * 1e6:g} µs" if abs(v) < 1e-3 else fmt.duration(v)
    if major < 1:
        return f"{v * 1e3:g} ms" if abs(v) < 1 else f"{v:.6g} s"
    if abs(v) < 60:
        return f"{v:g} s"
    return fmt.duration(v)


class TimeAxis(pg.AxisItem):
    """Time ruler with major labels and '+offset' minor labels (Logic 2 style)."""

    def __init__(self, orientation="top", labels=True):
        super().__init__(orientation)
        self.labels = labels
        self.origin = 0.0
        self.absolute = False
        self._major = 1.0
        self._minor = 0.1
        self.setPen(pg.mkPen(T.BORDER))
        self.setTextPen(pg.mkPen(T.TEXT))
        self.setTickPen(pg.mkPen(QColor(T.GRID), width=1, style=Qt.DashLine))
        f = QFont(T.ui_font(7.5))
        f.setBold(True)
        self.setTickFont(f)
        self.setStyle(tickLength=-4 if labels else 0, showValues=labels, autoExpandTextSpace=False,
                      tickTextOffset=3, hideOverlappingLabels=True)

    def tickValues(self, minVal, maxVal, size):
        span = maxVal - minVal
        if span <= 0 or size <= 0:
            return []
        px = 110 if self.absolute else 95
        minor = _nice_at_least(span / max(1.0, size / px))
        major = None
        for s in _NICE:
            r = s / minor
            if s >= minor * 4.5 and abs(r - round(r)) < 1e-6:
                major = s
                break
        if major is None:
            major = minor * 5
        self._major, self._minor = major, minor
        base = 0.0
        if self.absolute:
            # align ticks to the local clock (midnight, full hours, ...)
            tz = dt.datetime.fromtimestamp(self.origin).astimezone().utcoffset().total_seconds()
            base = self.origin + tz
        m0 = math.floor((minVal + base) / major) * major - base
        majors = m0 + np.arange(0, int((maxVal - m0) / major) + 2) * major
        majors = majors[(majors >= minVal) & (majors <= maxVal)]
        n0 = math.ceil((minVal - m0) / minor)
        minors = m0 + np.arange(n0, int((maxVal - m0) / minor) + 1) * minor
        keep = np.abs(((minors - m0) / major) - np.round((minors - m0) / major)) > 1e-6
        return [(major, list(majors)), (minor, list(minors[keep]))]

    def _clock(self, v, step):
        t = dt.datetime.fromtimestamp(self.origin + v)
        if step >= 86400:
            return t.strftime("%d %b")
        if step >= 60:
            return t.strftime("%d %b") if (t.hour == 0 and t.minute == 0) else t.strftime("%H:%M")
        if step >= 1:
            return t.strftime("%H:%M:%S")
        return t.strftime("%H:%M:%S.") + f"{t.microsecond // 1000:03d}"

    def drawPicture(self, p, axisSpec, tickSpecs, textSpecs):
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        pen, p1, p2 = axisSpec
        p.setPen(pen)
        p.drawLine(p1, p2)
        for pen, p1, p2 in tickSpecs:
            p.setPen(pen)
            p.drawLine(p1, p2)
        if self.style["tickFont"] is not None:
            p.setFont(self.style["tickFont"])
        p.setClipRect(self.boundingRect().toAlignedRect())
        hi, lo = QColor(T.TEXT_HI), QColor(T.MUTED)
        minors = getattr(self, "_minor_texts", set())
        for rect, flags, text in textSpecs:
            p.setPen(lo if (text.startswith("+") or text in minors) else hi)
            p.drawText(rect, int(flags), text)

    def tickStrings(self, values, scale, spacing):
        if not self.labels:
            return [""] * len(values)
        major = self._major
        is_major = abs(spacing - major) < 1e-9 * max(1.0, major)
        if self.absolute:
            out = [self._clock(v, self._minor) for v in values]
            if not is_major:
                self._minor_texts = set(out)
            return out
        if is_major:
            return [_major_text(v, major) if v > -1e-9 else "" for v in values]
        out = []
        for v in values:
            if v < 0:                    # before the start of the recording
                out.append("")
                continue
            rel = v - math.floor(v / major + 1e-9) * major
            out.append(_offset_text(round(rel / spacing) * spacing, spacing))
        return out


class ValueAxis(pg.AxisItem):
    def __init__(self):
        super().__init__("left")
        self.unit = ""
        self.setWidth(AXIS_W)
        self.setPen(pg.mkPen(T.BG1))
        self.setTextPen(pg.mkPen(T.MUTED))
        self.setTickPen(pg.mkPen(QColor(T.GRID), width=1, style=Qt.DashLine))
        f = QFont(T.ui_font(7.5))
        f.setBold(True)
        self.setTickFont(f)
        self.setStyle(tickLength=0, tickTextOffset=6, autoExpandTextSpace=False)

    def tickStrings(self, values, scale, spacing):
        if not values:
            return []
        big = max(abs(v) for v in values) or spacing
        f, pu = fmt.si_scale(big, self.unit)
        dec = max(0, -int(math.floor(math.log10(spacing / f) + 1e-9))) if spacing > 0 else 0
        dec = min(dec, 6)
        return [f"{v / f:.{dec}f} {pu}".strip() for v in values]


# --------------------------------------------------------------------------
class Band(pg.GraphicsObject):
    """Area between the minimum and the maximum.

    Dense data: one rectangle per pixel column (very fast to paint).
    Few points: a polygon through the points (smooth edges)."""
    POLY_MAX = 300

    def __init__(self, color, alpha=70):
        super().__init__()
        self.path = None
        self.rects = None
        self.bounds = QRectF()
        self.set_color(color, alpha)

    def set_color(self, color, alpha=70):
        c = QColor(color)
        c.setAlpha(alpha)
        self.brush = pg.mkBrush(c)
        self.update()

    def set_data(self, x=None, lo=None, hi=None, conn=None, bw=0.0):
        self.prepareGeometryChange()
        self.path = self.rects = None
        self.bounds = QRectF()
        if x is None or len(x) == 0:
            self.update()
            return
        n = len(x)
        if n <= self.POLY_MAX:
            brk = np.flatnonzero(~conn[:-1]) + 1                 # a new piece starts here
            starts = np.concatenate([[0], brk])
            ends = np.concatenate([brk, [n]])
            xs, ys, cs = [], [], []
            for a, b in zip(starts, ends):
                if b - a < 2:
                    continue
                xs += [x[a:b], x[a:b][::-1]]
                ys += [hi[a:b], lo[a:b][::-1]]
                c = np.ones(2 * (b - a), bool)
                c[-1] = False                                    # do not join to the next piece
                cs.append(c)
            if xs:
                self.path = pg.arrayToQPath(np.concatenate(xs), np.concatenate(ys).astype(float),
                                            connect=np.concatenate(cs))
                self.bounds = self.path.boundingRect()
        else:
            half = bw / 2 if bw > 0 else (x[-1] - x[0]) / max(1, n - 1) / 2
            mid = (x[1:] + x[:-1]) / 2
            left = np.concatenate([[x[0] - half], np.where(conn[:-1], mid, x[1:] - half)])
            right = np.concatenate([np.where(conn[:-1], mid, x[:-1] + half), [x[-1] + half]])
            keep = hi > lo
            self.rects = [QRectF(l, y, r - l, h) for l, y, r, h in
                          zip(left[keep].tolist(), lo[keep].tolist(), right[keep].tolist(),
                              (hi - lo)[keep].tolist())]
            self.bounds = QRectF(float(left[0]), float(lo.min()), float(right[-1] - left[0]),
                                 float(hi.max() - lo.min()))
        self.update()

    def boundingRect(self):
        return self.bounds

    def paint(self, p, *args):
        if self.rects:
            p.setRenderHint(QPainter.Antialiasing, False)
            p.setPen(Qt.NoPen)
            p.setBrush(self.brush)
            p.drawRects(self.rects)
        elif self.path is not None:
            p.setRenderHint(QPainter.Antialiasing, True)
            p.fillPath(self.path, self.brush)


def draw_series(curve, band, dots, res, c, origin, px):
    """Draw channel c of a Store.view() result. Returns (ymin, ymax) of what is shown."""
    x = res["x"] - origin
    lo = res["lo"][:, c].astype(float)
    hi = res["hi"][:, c].astype(float)
    curve.setData(x, res["mean"][:, c], connect=res["conn"])
    if np.any(hi > lo):
        band.set_data(x, lo, hi, res["conn"], res["bw"] if res["binned"] else 0.0)
    else:
        band.set_data()
    if dots is not None:
        if not res["binned"] and len(x) <= px / 6:           # zoomed in: show the real samples
            dots.setData(x, res["mean"][:, c])
        else:
            dots.setData([], [])
    if len(x) == 0:
        return None
    return float(np.nanmin(lo)), float(np.nanmax(hi))


# --------------------------------------------------------------------------
class NavViewBox(pg.ViewBox):
    """X-only navigation: wheel zoom, drag pan, Shift+drag select, Ctrl+wheel Y zoom."""
    sigNav = Signal()
    sigSelect = Signal(float, float, bool)
    sigContext = Signal(object)
    sigDouble = Signal()
    sigClick = Signal(float)

    def __init__(self, area, lane=None):
        super().__init__(enableMenu=False)
        self.area, self.lane = area, lane
        self.setMouseEnabled(x=True, y=False)

    def wheelEvent(self, ev, axis=None):
        d = ev.delta()
        center = self.mapToView(ev.pos())
        if ev.modifiers() & Qt.ControlModifier and self.lane is not None:
            self.lane.manual_y = True
            self.scaleBy(y=1.0015 ** -d, center=center)
        else:
            self.scaleBy(x=1.0015 ** -d, center=center)
            self.sigNav.emit()
        ev.accept()

    def mouseDragEvent(self, ev, axis=None):
        if ev.button() == Qt.LeftButton and (ev.modifiers() & Qt.ShiftModifier):
            a = self.mapToView(ev.buttonDownPos()).x()
            b = self.mapToView(ev.pos()).x()
            self.sigSelect.emit(min(a, b), max(a, b), ev.isFinish())
            ev.accept()
        elif ev.button() in (Qt.LeftButton, Qt.MiddleButton):
            p0 = self.mapToView(ev.lastPos())
            p1 = self.mapToView(ev.pos())
            self.translateBy(x=p0.x() - p1.x())
            self.sigNav.emit()
            ev.accept()
        else:
            ev.ignore()

    def mouseClickEvent(self, ev):
        if ev.button() == Qt.RightButton:
            self.sigContext.emit(ev.screenPos().toPoint())
            ev.accept()
        elif ev.button() == Qt.LeftButton:
            if ev.double():
                self.sigDouble.emit()
            else:
                self.sigClick.emit(self.mapToView(ev.pos()).x())
            ev.accept()


# --------------------------------------------------------------------------
class PlotHint(QFrame):
    """Small message in the middle of an empty plot, with the button that solves it."""
    action = Signal(str)

    def __init__(self, parent, area):
        super().__init__(parent)             # not a child of the QSplitter: it would become a pane
        self.area = area
        T.paint_bg(self, T.BG3, f"border: 1px solid {T.BORDER}; border-radius: 6px;")
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 12, 14, 12)
        h.setSpacing(16)
        self.label = QLabel()
        self.label.setStyleSheet(f"color: {T.TEXT}; font-size: 10pt;")
        h.addWidget(self.label)
        self.btn = QPushButton()
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet(f"QPushButton {{ background: {T.ACCENT}; border: none; border-radius: 3px;"
                               f" color: white; padding: 6px 14px; }} QPushButton:hover {{ background: {T.ACCENT_HI}; }}")
        self.btn.clicked.connect(lambda: self.action.emit(self.key))
        h.addWidget(self.btn)
        self.key = ""
        self.hide()

    def show_hint(self, key, text, button=""):
        if key == self.key and text == self.label.text() and not self.isHidden():
            return
        self.key = key
        self.label.setText(text)
        self.btn.setText(button)
        self.btn.setVisible(bool(button))
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()

    def clear(self):
        self.key = ""
        self.hide()

    def place(self):
        c = self.area.mapTo(self.parentWidget(), self.area.rect().center())
        self.move(c.x() + (LABEL_W + AXIS_W - self.width()) // 2, c.y() - self.height() // 2)


class LaneLabel(QWidget):
    remove = Signal()
    clicked = Signal()
    double = Signal()
    context = Signal(object)

    def __init__(self, index, name, unit, color):
        super().__init__()
        self.setFixedWidth(LABEL_W)
        self.index, self.name, self.unit, self.color = index, name, unit, QColor(color)
        self.value = ""
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Double-click: name, colour, unit.  Right-click: more options.")
        self._over = False

    def _x_rect(self):
        return QRectF(LABEL_W - 26, 13, 20, 20)

    def enterEvent(self, e):
        self._over = True
        self.update()

    def leaveEvent(self, e):
        self._over = False
        self.update()

    def set(self, name=None, unit=None, color=None, value=None):
        if name is not None:
            self.name = name
        if unit is not None:
            self.unit = unit
        if color is not None:
            self.color = QColor(color)
        if value is not None:
            self.value = value
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG1))
        p.fillRect(QRectF(0, 0, 3, self.height()), self.color)
        p.setPen(QColor(T.BORDER))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.setPen(self.color)
        p.setFont(T.ui_font(7.5, True))
        p.drawText(QRectF(14, 14, 28, 18), Qt.AlignLeft | Qt.AlignVCenter, str(self.index))
        p.setPen(QColor(T.TEXT_HI))
        p.setFont(T.ui_font(9.5))
        p.drawText(QRectF(40, 14, LABEL_W - 46, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.name, Qt.ElideRight, LABEL_W - 46))
        if self.value and self.height() > 44:
            p.setPen(QColor(T.MUTED))
            p.setFont(T.ui_font(8.5))
            p.drawText(QRectF(40, 34, LABEL_W - 46, 16), Qt.AlignLeft | Qt.AlignVCenter, self.value)
        if self._over:                       # x to remove the trace
            r = self._x_rect()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.BG4))
            p.drawRoundedRect(r, 3, 3)
            p.setPen(pg.mkPen(QColor(T.TEXT_HI), width=1.4))
            c, d = r.center(), 3.5
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._x_rect().contains(e.position()):
            self.remove.emit()
        elif e.button() == Qt.RightButton:
            self.context.emit(e.globalPosition().toPoint())
        else:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, e):
        self.double.emit()


class Lane(QWidget):
    def __init__(self, area, ch, num, info):
        super().__init__()
        self.area, self.ch = area, ch
        self.color = info["color"]
        self.unit = info.get("unit", "")
        self.manual_y = False
        self.locked = False
        self.setMinimumHeight(56)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.label = LaneLabel(num, info["name"], self.unit, self.color)
        h.addWidget(self.label)
        self.vb = NavViewBox(area, self)
        self.yaxis = ValueAxis()
        self.yaxis.unit = self.unit
        self.xaxis = TimeAxis("bottom", labels=False)
        self.pw = pg.PlotWidget(viewBox=self.vb, axisItems={"left": self.yaxis, "bottom": self.xaxis})
        self.pw.setBackground(T.BG1)
        self.pw.setFrameShape(pg.QtWidgets.QFrame.NoFrame)
        pi = self.pw.getPlotItem()
        pi.hideButtons()
        pi.setMenuEnabled(False)
        pi.layout.setContentsMargins(0, 6, 10, 2)
        self.xaxis.setHeight(0)
        pi.showGrid(x=True, y=True, alpha=1.0)
        self.xaxis.setGrid(200)
        self.yaxis.setGrid(160)
        self.band = Band(self.color)
        self.band.setZValue(1)
        pi.addItem(self.band, ignoreBounds=True)
        self.curve = pg.PlotCurveItem(pen=pg.mkPen(self.color, width=1), antialias=True)
        self.curve.setZValue(2)
        pi.addItem(self.curve)
        self.samples = pg.ScatterPlotItem(size=4.5, pen=None, brush=pg.mkBrush(self.color))
        self.samples.setZValue(3)
        pi.addItem(self.samples, ignoreBounds=True)
        self.has_range = False
        self.zero = pg.InfiniteLine(angle=0, pen=pg.mkPen(QColor(T.BORDER), width=1))
        pi.addItem(self.zero, ignoreBounds=True)
        self.vline = pg.InfiniteLine(angle=90, pen=pg.mkPen(QColor(255, 255, 255, 90), width=1))
        self.vline.setZValue(50)
        self.vline.hide()
        pi.addItem(self.vline, ignoreBounds=True)
        self.bubble = pg.TextItem("", color=T.TEXT_HI, anchor=(-0.06, 1.15),
                                  fill=pg.mkBrush(QColor(20, 20, 20, 230)), border=pg.mkPen(self.color))
        self.bubble.setFont(T.ui_font(8.5))
        self.bubble.setZValue(60)
        self.bubble.hide()
        pi.addItem(self.bubble, ignoreBounds=True)
        self.dot = pg.ScatterPlotItem(size=9, pen=pg.mkPen(T.TEXT_HI, width=1.5), brush=pg.mkBrush(self.color))
        self.dot.setZValue(55)
        pi.addItem(self.dot, ignoreBounds=True)
        self.sel = pg.LinearRegionItem(brush=pg.mkBrush(*T.SEL), pen=pg.mkPen(QColor(*T.SEL_EDGE), width=1),
                                       hoverBrush=pg.mkBrush(*T.SEL), movable=True)
        self.sel.setZValue(-5)
        self.sel.hide()
        pi.addItem(self.sel, ignoreBounds=True)
        h.addWidget(self.pw, 1)
        self.vb.setYRange(0, 1)

    def apply_info(self, info):
        self.color = info["color"]
        self.unit = info.get("unit", "")
        self.yaxis.unit = self.unit
        self.yaxis.picture = None
        self.yaxis.update()
        self.curve.setPen(pg.mkPen(self.color, width=1))
        self.band.set_color(self.color)
        self.samples.setBrush(pg.mkBrush(self.color))
        self.bubble.border = pg.mkPen(self.color)
        self.dot.setBrush(pg.mkBrush(self.color))
        self.label.set(info["name"], self.unit, self.color)


# --------------------------------------------------------------------------
class MiniViewBox(pg.ViewBox):
    """Minimap: click anywhere to move the view there."""
    sigClicked = Signal(float)

    def __init__(self):
        super().__init__(enableMenu=False)
        self.setMouseEnabled(x=False, y=False)

    def mouseClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.sigClicked.emit(self.mapToView(ev.pos()).x())
            ev.accept()

    def wheelEvent(self, ev, axis=None):
        ev.ignore()


class PlotArea(QWidget):
    minimapChanged = Signal(int)
    viewChanged = Signal(float, float)
    selectionChanged = Signal(object)        # (a, b) or None
    liveChanged = Signal(bool)
    markersChanged = Signal()
    laneContext = Signal(int, object)        # channel, global pos
    laneSettings = Signal(int)
    laneRemove = Signal(int)
    addTrace = Signal(object)                # global position for the menu
    hintAction = Signal(str)

    def __init__(self):
        super().__init__()
        self.has_device = False
        self.store = None
        self.channels = []           # list of dicts (name, unit, color, visible)
        self.origin = 0.0
        self.lanes = []
        self.live = False
        self.recording = False
        self.span = 10.0             # live window, None = everything
        self.lock_y = False
        self.absolute = False
        self.hover = True
        self.sel = None
        self.markers = []            # {id, a, b, color}
        self.meas = []               # {id, a, b}
        self._mitems = {}            # marker id -> list of items
        self._meas_items = {}
        self._view = (0.0, 10.0)
        self._busy = False
        self._minimap_ch = 0

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # ruler
        rr = QHBoxLayout()
        rr.setContentsMargins(0, 0, 0, 0)
        rr.setSpacing(0)
        corner = QWidget()
        corner.setFixedWidth(LABEL_W)
        T.paint_bg(corner, T.BG1, f"border-right: 1px solid {T.BORDER};")
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(8, 0, 8, 0)
        self.add_btn = QPushButton("+  Add trace")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setToolTip("Choose the traces shown in the plot")
        self.add_btn.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {T.MUTED};"
                                   f" text-align: left; padding: 4px 6px; }}"
                                   f"QPushButton:hover {{ color: {T.TEXT_HI}; background: {T.BG4}; }}"
                                   f"QPushButton:disabled {{ color: {T.DIM}; background: transparent; }}")
        self.add_btn.clicked.connect(lambda: self.addTrace.emit(
            self.add_btn.mapToGlobal(self.add_btn.rect().bottomLeft())))
        ch.addWidget(self.add_btn)
        rr.addWidget(corner)
        self.rvb = NavViewBox(self)
        self.raxis = TimeAxis("top", labels=True)
        ra_left = pg.AxisItem("left")
        ra_left.setWidth(AXIS_W)
        ra_left.setStyle(showValues=False, tickLength=0)
        ra_left.setPen(pg.mkPen(T.BG1))
        self.ruler = pg.PlotWidget(viewBox=self.rvb, axisItems={"top": self.raxis, "left": ra_left})
        self.ruler.setBackground(T.BG1)
        self.ruler.setFrameShape(pg.QtWidgets.QFrame.NoFrame)
        rpi = self.ruler.getPlotItem()
        rpi.hideButtons()
        rpi.setMenuEnabled(False)
        rpi.showAxis("top")
        rpi.hideAxis("bottom")
        rpi.layout.setContentsMargins(0, 2, 10, 0)
        self.raxis.setHeight(24)
        self.ruler.setFixedHeight(46)
        self.rvb.setYRange(0, 1, padding=0)
        self.rtime = pg.TextItem("", color=T.TEXT_HI, anchor=(0.5, 0.2),
                                 fill=pg.mkBrush(QColor(T.ACCENT)))
        self.rtime.setFont(T.ui_font(7.5, True))
        self.rtime.setZValue(80)
        self.rtime.hide()
        rpi.addItem(self.rtime, ignoreBounds=True)
        rr.addWidget(self.ruler, 1)
        rw = QWidget()
        rw.setLayout(rr)
        v.addWidget(rw)

        # lanes
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        self.split.setStyleSheet(f"QSplitter::handle {{ background: {T.BORDER}; }}")
        v.addWidget(self.split, 1)
        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet(f"color: {T.DIM}; background: {T.BG1};")

        # minimap
        mr = QHBoxLayout()
        mr.setContentsMargins(0, 0, 0, 0)
        mr.setSpacing(0)
        mcorner = QWidget()
        mcorner.setFixedWidth(LABEL_W + AXIS_W)
        T.paint_bg(mcorner, T.BG2)
        mh = QHBoxLayout(mcorner)
        mh.setContentsMargins(12, 0, 10, 0)
        self.mcombo = QComboBox()
        self.mcombo.setToolTip("Channel shown in the minimap")
        self.mcombo.setStyleSheet("font-size: 8pt; padding: 1px 6px;")
        self.mcombo.activated.connect(self._mini_pick)
        mh.addWidget(self.mcombo)
        mr.addWidget(mcorner)
        self.mvb = MiniViewBox()
        self.mvb.sigClicked.connect(self._mini_click)
        self.mini = pg.PlotWidget(viewBox=self.mvb)
        self.mini.setBackground(T.BG2)
        self.mini.setFrameShape(pg.QtWidgets.QFrame.NoFrame)
        mpi = self.mini.getPlotItem()
        mpi.hideButtons()
        mpi.hideAxis("left")
        mpi.hideAxis("bottom")
        mpi.layout.setContentsMargins(0, 4, 10, 4)
        self.mband = Band(T.ACCENT, 90)
        mpi.addItem(self.mband, ignoreBounds=True)
        self.mcurve = pg.PlotCurveItem(pen=pg.mkPen(QColor(T.ACCENT), width=1), antialias=True)
        mpi.addItem(self.mcurve)
        self.mregion = pg.LinearRegionItem(brush=pg.mkBrush(255, 255, 255, 22),
                                           pen=pg.mkPen(QColor(255, 255, 255, 90)),
                                           hoverBrush=pg.mkBrush(255, 255, 255, 34))
        self.mregion.sigRegionChanged.connect(self._mini_drag)
        mpi.addItem(self.mregion, ignoreBounds=True)
        self.mini.setFixedHeight(48)
        mr.addWidget(self.mini, 1)
        self.miniw = QWidget()
        self.miniw.setLayout(mr)
        v.addWidget(self.miniw)

        self.rvb.sigXRangeChanged.connect(self._range_changed)
        self.rvb.sigNav.connect(self._user_nav)
        self.rvb.sigSelect.connect(self._select)
        self.ruler.scene().sigMouseMoved.connect(lambda p: self._hover(self.rvb, p))

        self.credit = QWidget(self)              # who made it: only on the empty start screen
        cl = QVBoxLayout(self.credit)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        by = QLabel("Created by")
        by.setStyleSheet(f"color: {T.MUTED};")
        cl.addWidget(by, 0, Qt.AlignHCenter)
        cl.addWidget(author_logo(170), 0, Qt.AlignHCenter)
        self.credit.hide()
        self.hint = PlotHint(self, self.split)
        self.hint.action.connect(self.hintAction)
        guard_wheel(self)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(15)
        self._refresh_timer.timeout.connect(self.refresh)
        self.set_view(0, 10)

    # ---- channels / session --------------------------------------------------
    def set_channels(self, channels, store=None, origin=None):
        """Rebuild lanes. channels: list of dicts with name, unit, color, visible."""
        self.store = store
        self.channels = channels
        if origin is not None:
            self.origin = origin
        self.raxis.origin = self.origin
        for ln in self.lanes:
            discard(ln)
        self.lanes = []
        self._mitems.clear()
        self._meas_items.clear()
        vis = [i for i, c in enumerate(channels) if c.get("visible", True)]
        for num, ch in enumerate(vis):
            ln = Lane(self, ch, ch, channels[ch])
            ln.pw.setXLink(self.ruler)
            ln.xaxis.origin = self.origin
            ln.vb.sigNav.connect(self._user_nav)
            ln.vb.sigSelect.connect(self._select)
            ln.vb.sigDouble.connect(lambda l=ln: self._auto_y(l))
            ln.vb.sigContext.connect(lambda pos, c=ch: self.laneContext.emit(c, pos))
            ln.label.context.connect(lambda pos, c=ch: self.laneContext.emit(c, pos))
            ln.label.double.connect(lambda c=ch: self.laneSettings.emit(c))
            ln.label.remove.connect(lambda c=ch: QTimer.singleShot(0, lambda: self.laneRemove.emit(c)))
            ln.sel.sigRegionChanged.connect(lambda r, l=ln: self._sel_dragged(l))
            ln.pw.scene().sigMouseMoved.connect(lambda p, l=ln: self._hover(l.vb, p))
            ln.pw.viewport().installEventFilter(self)
            self.split.addWidget(ln)
            self.lanes.append(ln)
        if self.lanes:
            n = len(self.lanes)
            QTimer.singleShot(0, lambda: self.split.setSizes([max(60, self.split.height() // n)] * n))
            discard(self.empty, delete=False)
        else:
            self.empty.setText("")
            self.split.addWidget(self.empty)
            self.empty.show()
        self.add_btn.setEnabled(bool(channels))
        self.mregion.setVisible(store is not None)
        self._minimap_ch = vis[0] if vis else 0
        for i, c in enumerate(channels):
            if c.get("unit") == "W" and c.get("visible", True):
                self._minimap_ch = i
        if store is not None and isinstance(store.meta.get("minimap"), int) \
                and store.meta["minimap"] < len(channels):
            self._minimap_ch = store.meta["minimap"]
        self.mcombo.blockSignals(True)
        self.mcombo.clear()
        for c in channels:
            self.mcombo.addItem(c["name"])
        if channels:
            self.mcombo.setCurrentIndex(self._minimap_ch)
        self.mcombo.setEnabled(store is not None)
        self.mcombo.blockSignals(False)
        self._sync_sel()
        self._rebuild_markers()
        self._rebuild_meas()
        self.set_absolute(self.absolute)
        self.schedule()
        self.update_minimap()

    def update_channel(self, ch, info):
        self.channels[ch] = info
        for ln in self.lanes:
            if ln.ch == ch:
                ln.apply_info(info)
        self.schedule()

    def set_live_values(self, vals):
        for ln in self.lanes:
            if vals is not None and ln.ch < len(vals):
                ln.label.set(value=fmt.si(float(vals[ln.ch]), ln.unit))
            else:
                ln.label.set(value="")

    def set_absolute(self, on):
        self.absolute = on
        self.raxis.absolute = on
        self.raxis.origin = self.origin
        self.raxis.picture = None
        self.raxis.update()
        for ln in self.lanes:
            ln.xaxis.absolute = on
            ln.xaxis.origin = self.origin
            ln.xaxis.picture = None
            ln.xaxis.update()

    def set_minimap_visible(self, on):
        self.miniw.setVisible(on)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.hint.place)
        QTimer.singleShot(0, lambda: self._show_credit(not self.channels and not self.has_device))

    def _show_credit(self, on):
        c = self.credit
        if on:
            c.adjustSize()
            m = self.split.mapTo(self, self.split.rect().center())
            c.move(m.x() + (LABEL_W + AXIS_W - c.width()) // 2,
                   self.split.mapTo(self, self.split.rect().bottomLeft()).y() - c.height() - 28)
        c.setVisible(on and self.split.height() > 260)

    def _update_hint(self, empty_view=False):
        """Say why the plot is empty, and offer the button that helps."""
        self._show_credit(not self.channels and not self.has_device)
        st = self.store
        if not self.channels:
            if self.has_device:
                self.hint.show_hint("wait", "Waiting for data from the board…")
            else:
                self.hint.show_hint("device", "No board selected", "Select device")
        elif not self.lanes:
            self.hint.show_hint("trace", "All traces are removed", "Add trace")
        elif st is None:
            self.hint.show_hint("start", "Ready to record", "Start")
        elif st.count == 0:
            self.hint.show_hint("wait", "Waiting for data from the board…")
        elif empty_view:
            self.hint.show_hint("all", "No data in this time range", "Show the recording")
        else:
            self.hint.clear()

    # ---- view ------------------------------------------------------------------
    def view(self):
        return self._view

    def set_view(self, a, b):
        if b <= a:
            b = a + 1e-6
        self._busy = True
        self.rvb.setXRange(a, b, padding=0)
        self._range_changed()
        self._busy = False

    def _range_changed(self, *_):
        r = self.rvb.viewRange()[0]
        if not self._busy:                  # moved with the mouse: keep the data on the screen
            a, b = self._limit(r[0], r[1])
            if abs(a - r[0]) + abs(b - r[1]) > 1e-9 * max(1.0, abs(b - a)):
                self.set_view(a, b)
                return
        self._view = (r[0], r[1])
        self._update_mregion()
        self.schedule()
        self.viewChanged.emit(r[0], r[1])

    def _data_range(self):
        st = self.store
        if st is None or st.count == 0 or st.t_start is None:
            return None
        return st.t_start - self.origin, max(self._end(), st.t_start - self.origin + 1e-6)

    def _limit(self, a, b, max_width=True):
        """Nearest view that still shows data: you can never scroll or zoom away from the recording."""
        r = self._data_range()
        if r is None:
            return a, b
        s, e = r
        c, w = (a + b) / 2, b - a
        w = max(w, 1e-5, 2 * self.store.dt)
        if max_width:
            w = min(w, max(4 * (e - s), 20.0))
        a, b = c - w / 2, c + w / 2
        if w >= e - s:                      # everything fits: from the left edge to the centre
            lo, hi = s - (w - (e - s)) / 2, s
        else:                               # at least half of the window stays filled
            lo, hi = s - w / 2, e - w / 2
        if a < lo:
            a = lo
        elif a > hi:
            a = hi
        return a, a + w

    def _user_nav(self):
        if self.live:
            self.set_live(False)

    def set_live(self, on):
        if on != self.live:
            self.live = on
            self.liveChanged.emit(on)
        if on:
            self.follow()

    def set_span(self, span):
        self.span = span
        if self.store is None:
            self.set_view(0, span or 10)
            return
        if self.live or self.recording:
            self.set_live(True)
        else:
            if span is None:
                self.zoom_all()
            else:
                c = sum(self._view) / 2
                a, b = self._limit(c - span / 2, c + span / 2, max_width=False)
                if a < 0 and b - a >= self._end():
                    a, b = 0.0, span
                self.set_view(a, b)

    def _end(self):
        if self.store is None or self.store.t_start is None:
            return 0.0
        return self.store.t_end - self.origin

    def follow(self):
        """Move the view to the newest data (live view)."""
        if not self.live:
            return
        end = self._end()
        r = self._data_range()
        first = min(0.0, r[0]) if r else 0.0        # the first sample can be some ms before "0 s"
        if self.span is None:
            self.set_view(first, max(end, first + 1.0))
        else:                               # the trace grows from the left, then the window moves with it
            a = max(first, end - self.span)
            self.set_view(a, a + self.span)

    def zoom_all(self):
        end = self._end()
        if end <= 0:
            self.set_view(0, self.span or 10)
        else:
            pad = end * 0.01
            self.set_view(-pad, end + pad)

    def zoom(self, factor):
        a, b = self._view
        c = (a + b) / 2
        h = (b - a) / 2 * factor
        self._user_nav()
        self.set_view(*self._limit(c - h, c + h))

    def pan(self, frac):
        a, b = self._view
        d = (b - a) * frac
        self._user_nav()
        self.set_view(*self._limit(a + d, b + d))

    def center_on(self, x, span=None):
        a, b = self._view
        w = span or (b - a)
        self._user_nav()
        self.set_view(x - w / 2, x + w / 2)

    # ---- drawing ---------------------------------------------------------------
    def schedule(self):
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _clear_lanes(self):
        for ln in self.lanes:
            ln.curve.setData([], [])
            ln.band.set_data()
            ln.samples.setData([], [])

    def refresh(self):
        st = self.store
        a, b = self._view
        if st is None or st.count == 0 or not self.lanes:
            self._clear_lanes()
            self._update_hint()
            return
        s, e = self._data_range()
        self._update_hint(empty_view=b < s or a > e)
        px = max(100, self.lanes[0].vb.width())
        w = b - a
        # always ask for the same span as the view (stable column width); the store adds one
        # sample on each side so the line reaches the edges
        res = st.view(self.origin + a, self.origin + b, px)
        if res is None:
            self._clear_lanes()
            return
        nch = res["lo"].shape[1]
        for ln in self.lanes:
            if ln.ch >= nch:
                continue
            r = draw_series(ln.curve, ln.band, ln.samples, res, ln.ch, self.origin, px)
            if r is None or not (np.isfinite(r[0]) and np.isfinite(r[1])):
                continue
            if ln.manual_y or ln.locked or (self.lock_y and ln.has_range):
                continue
            ylo, yhi = r
            span = yhi - ylo
            pad = span * 0.12 if span > 0 else max(abs(yhi) * 0.05, 1e-9)
            nl, nh = ylo - pad, yhi + pad
            cl, ch = ln.vb.viewRange()[1]
            # keep the range while the data fits well in it: no jumping in live view
            if ln.has_range and cl <= ylo and yhi <= ch and (nh - nl) > 0.5 * (ch - cl):
                continue
            ln.vb.setYRange(nl, nh, padding=0)
            ln.has_range = True
        self._last_draw = (a, b, w)

    def update_minimap(self):
        st = self.store
        if st is None or st.count == 0 or not self.miniw.isVisible():
            self.mcurve.setData([], [])
            self.mband.set_data()
            self._update_mregion()
            return
        res = st.view(st.t_start, st.t_end, max(200, self.mini.width()))
        if res is None:
            return
        c = min(self._minimap_ch, res["lo"].shape[1] - 1)
        info = self.channels[c] if c < len(self.channels) else {}
        col = info.get("color", T.ACCENT)
        self.mcurve.setPen(pg.mkPen(col, width=1))
        self.mband.set_color(col, 90)
        r = draw_series(self.mcurve, self.mband, None, res, c, self.origin, 10 ** 9)
        end = max(self._end(), 1e-6)
        self.mvb.setXRange(0, end, padding=0.01)
        if r and np.isfinite(r[0]) and np.isfinite(r[1]):
            pad = (r[1] - r[0]) * 0.1 or max(abs(r[1]) * 0.05, 1e-9)
            self.mvb.setYRange(r[0] - pad, r[1] + pad, padding=0)
        self._update_mregion()

    def _mini_pick(self, i):
        self._minimap_ch = i
        self.minimapChanged.emit(i)
        self.update_minimap()

    def _mini_click(self, x):
        a, b = self._view
        self._user_nav()
        self.set_view(*self._limit(x - (b - a) / 2, x + (b - a) / 2))

    def _update_mregion(self):
        a, b = self._view
        self.mregion.blockSignals(True)
        self.mregion.setRegion((a, b))
        self.mregion.blockSignals(False)

    def _mini_drag(self):
        a, b = self.mregion.getRegion()
        self._user_nav()
        self.set_view(a, b)

    # ---- hover cursor -----------------------------------------------------------
    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Leave:
            self.hide_cursor()
        return False

    def hide_cursor(self):
        for ln in self.lanes:
            ln.vline.hide()
            ln.bubble.hide()
        self.rtime.hide()

    def _hover(self, vb, pos):
        if not vb.sceneBoundingRect().contains(pos):
            self.hide_cursor()
            return
        x = vb.mapSceneToView(pos).x()
        self.show_cursor(x)

    def show_cursor(self, x):
        self.rtime.setText(self.time_text(x, precise=True))
        self.rtime.setPos(x, 1.0)
        self.rtime.show()
        vals = None
        if self.hover and self.store is not None and self.store.count:
            vals = self.store.value_at(self.origin + x)
        for ln in self.lanes:
            ln.vline.setPos(x)
            ln.vline.show()
            if vals is not None and ln.ch < len(vals[1]):
                y = float(vals[1][ln.ch])
                ln.bubble.setText(fmt.si(y, ln.unit))
                ln.bubble.setPos(vals[0] - self.origin, y)
                ln.bubble.show()
            else:
                ln.bubble.hide()

    def time_text(self, x, precise=False):
        if self.absolute and self.store is not None:
            t = dt.datetime.fromtimestamp(self.origin + x)
            s = t.strftime("%d %b  %H:%M:%S") if self.store.duration() > 80000 else t.strftime("%H:%M:%S")
            if precise and float(self.store.meta.get("period") or 0) < 1:
                s += f".{t.microsecond // 1000:03d}"
            return s
        return fmt.duration(x)

    # ---- Y axis -------------------------------------------------------------------
    def _auto_y(self, ln):
        ln.manual_y = False
        ln.locked = False
        ln.has_range = False
        self.refresh()

    def set_lock_y(self, on):
        self.lock_y = on
        if not on:
            for ln in self.lanes:
                ln.manual_y = False
                ln.has_range = False
            self.refresh()

    # ---- selection ----------------------------------------------------------------
    def _select(self, a, b, finished):
        if b - a <= 0:
            return
        self.sel = (a, b)
        self._sync_sel()
        if finished:
            self.selectionChanged.emit(self.sel)

    def set_selection(self, sel):
        self.sel = sel
        self._sync_sel()
        self.selectionChanged.emit(sel)

    def _sync_sel(self):
        for ln in self.lanes:
            ln.sel.blockSignals(True)
            if self.sel:
                ln.sel.setRegion(self.sel)
                ln.sel.show()
            else:
                ln.sel.hide()
            ln.sel.blockSignals(False)

    def _sel_dragged(self, src):
        a, b = src.sel.getRegion()
        self.sel = (a, b)
        for ln in self.lanes:
            if ln is not src:
                ln.sel.blockSignals(True)
                ln.sel.setRegion(self.sel)
                ln.sel.blockSignals(False)
        self.selectionChanged.emit(self.sel)

    # ---- highlight point ----------------------------------------------------------
    def highlight(self, ch, x, y):
        for ln in self.lanes:
            if ln.ch == ch and x is not None:
                ln.dot.setData([x], [y])
            else:
                ln.dot.setData([], [])

    # ---- markers ------------------------------------------------------------------
    def set_markers(self, markers):
        self.markers = markers
        self._rebuild_markers()

    def _rebuild_markers(self):
        for items in self._mitems.values():
            for it, parent in items:
                parent.removeItem(it)
        self._mitems.clear()
        for m in self.markers:
            items = []
            col = QColor(m["color"])
            for key in ("a", "b"):
                lines = []
                for ln in self.lanes:
                    il = pg.InfiniteLine(m[key], angle=90, movable=True,
                                         pen=pg.mkPen(col, width=1, style=Qt.DashLine),
                                         hoverPen=pg.mkPen(col, width=2))
                    il.setZValue(40)
                    ln.pw.getPlotItem().addItem(il, ignoreBounds=True)
                    items.append((il, ln.pw.getPlotItem()))
                    lines.append(il)
                rl = pg.InfiniteLine(m[key], angle=90, movable=True,
                                     pen=pg.mkPen(col, width=1), hoverPen=pg.mkPen(col, width=2),
                                     label=f'{m["id"]}{"·1" if key == "a" else "·2"}',
                                     labelOpts={"position": 0.5, "color": T.BG0,
                                                "fill": pg.mkBrush(col), "movable": False})
                rl.label.setFont(T.ui_font(7.5, True))
                self.ruler.getPlotItem().addItem(rl, ignoreBounds=True)
                items.append((rl, self.ruler.getPlotItem()))
                lines.append(rl)
                for il in lines:
                    il.sigPositionChanged.connect(
                        lambda line, mm=m, k=key, group=lines: self._marker_moved(mm, k, line, group))
            self._mitems[m["id"]] = items

    def _marker_moved(self, m, key, line, group):
        x = line.value()
        m[key] = x
        for il in group:
            if il is not line:
                il.blockSignals(True)
                il.setValue(x)
                il.blockSignals(False)
        self.markersChanged.emit()

    # ---- measurement ranges -------------------------------------------------------
    def set_measurements(self, meas):
        self.meas = meas
        self._rebuild_meas()

    def _rebuild_meas(self):
        for items in self._meas_items.values():
            for it, parent in items:
                parent.removeItem(it)
        self._meas_items.clear()
        for m in self.meas:
            items = []
            for ln in self.lanes:
                r = pg.LinearRegionItem((m["a"], m["b"]), movable=False, brush=pg.mkBrush(*T.MEAS),
                                        pen=pg.mkPen(QColor(255, 255, 255, 50), width=1, style=Qt.DotLine))
                r.setZValue(-8)
                ln.pw.getPlotItem().addItem(r, ignoreBounds=True)
                items.append((r, ln.pw.getPlotItem()))
            t = pg.TextItem(m["id"], color=T.TEXT, anchor=(0, 0), fill=pg.mkBrush(QColor(T.BG4)))
            t.setFont(T.ui_font(7, True))
            t.setPos(m["a"], 0.0)
            self.ruler.getPlotItem().addItem(t, ignoreBounds=True)
            items.append((t, self.ruler.getPlotItem()))
            self._meas_items[m["id"]] = items

    # ---- export picture -----------------------------------------------------------
    def grab_image(self):
        return self.grab()
