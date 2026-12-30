"""Small reusable widgets: switch, section header, stepped slider, icon helpers."""
import os

import qtawesome as qta
from PySide6.QtCore import QEvent, QObject, QPropertyAnimation, QRectF, QSize, Qt, Signal, Property
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QFrame,
                               QHBoxLayout, QLabel, QPushButton, QScrollBar, QSizePolicy, QSlider,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme as T

# Only the Phosphor icon font is used: load it alone (faster start, smaller program)
_ph = tuple(f for f in getattr(qta, "_BUNDLED_FONTS", ()) if f[0] == "ph")
if _ph:
    qta._BUNDLED_FONTS = _ph


class _WheelGuard(QObject):
    """The mouse wheel must only scroll a panel, never change the setting under the pointer."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel:
            ev.ignore()             # not used here: Qt gives it to the panel behind
            return True
        return False


_guard = _WheelGuard()


def author_logo(width=180):
    """The logo of the author, for dark backgrounds (its smallest allowed width is 160 px)."""
    lab = QLabel()
    lab.setAttribute(Qt.WA_TranslucentBackground)
    pm = QPixmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "author_logo.png"))
    if not pm.isNull():
        k = lab.devicePixelRatioF() if lab.devicePixelRatioF() > 1 else 2.0
        pm = pm.scaledToWidth(int(width * k), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(k)
        lab.setPixmap(pm)
    return lab


def discard(w, delete=True):
    """Take a widget out of the window. Never use setParent(None) for this: the widget then becomes a
    small window of its own, which can flash on the Windows desktop before it is deleted."""
    win = w.window()
    w.hide()
    if win is not w:
        bin_ = getattr(win, "_bin", None)
        if bin_ is None:
            bin_ = win._bin = QWidget(win)      # never shown
            bin_.hide()
        w.setParent(bin_)
    if delete:
        w.deleteLater()


def guard_wheel(root):
    for w in root.findChildren(QWidget):
        if isinstance(w, (QComboBox, QAbstractSpinBox)) or \
                (isinstance(w, QAbstractSlider) and not isinstance(w, QScrollBar)):
            w.installEventFilter(_guard)


def icon(name, color=T.TEXT, active=None):
    kw = {"color": color}
    if active:
        kw["color_active"] = active
    return qta.icon(name, **kw)


def tool_button(name, tip="", checkable=False, size=16, color=T.MUTED):
    b = QToolButton()
    b.setIcon(icon(name, color, T.TEXT_HI))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    return b


def muted(text="", size=8.5):
    l = QLabel(text)
    l.setStyleSheet(f"color: {T.MUTED}; font-size: {size}pt;")
    return l


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {T.BORDER};")
    return f


class Switch(QAbstractButton):
    """Pill toggle switch (as in Power Profiler)."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 16)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(120)
        self.toggled.connect(self._go)

    def _go(self, on):
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def getKnob(self):
        return self._pos

    def setKnob(self, v):
        self._pos = v
        self.update()

    knob = Property(float, getKnob, setKnob)

    def paintEvent(self, e):
        if self._anim.state() != QPropertyAnimation.Running:
            self._pos = 1.0 if self.isChecked() else 0.0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = QColor(T.ACCENT)
        off = QColor("#4a4a4a")
        if not self.isEnabled():
            on, off = QColor("#3a5a72"), QColor("#363636")
        c = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.left() + 2 + (r.width() - d - 4) * self._pos
        p.setBrush(QColor("#f2f2f2") if self.isEnabled() else QColor("#777"))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))

    def sizeHint(self):
        return QSize(30, 16)


class SwitchRow(QWidget):
    """'Label ........ [switch]' row."""
    toggled = Signal(bool)

    def __init__(self, text, checked=False, compact=False):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(8)
        self.label = QLabel(text)
        self.sw = Switch(checked)
        h.addWidget(self.label)
        if not compact:
            h.addStretch()
        h.addWidget(self.sw)
        self.sw.toggled.connect(self.toggled)

    def isChecked(self):
        return self.sw.isChecked()

    def setChecked(self, v):
        self.sw.setChecked(v)


class Section(QWidget):
    """Collapsible panel section with a spaced uppercase title."""

    def __init__(self, title, collapsible=True, collapsed=False):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel(" ".join(title.upper()))
        self.title.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt; font-weight: 600;")
        head.addWidget(self.title)
        head.addStretch()
        self.btn = None
        if collapsible:
            self.btn = tool_button("ph.caret-up", size=12)
            self.btn.clicked.connect(self.toggle)
            head.addWidget(self.btn)
            self.title.mousePressEvent = lambda e: self.toggle()
            self.title.setCursor(Qt.PointingHandCursor)
        v.addLayout(head)
        self.body = QWidget()
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        v.addWidget(self.body)
        if collapsed:
            self.toggle()

    def toggle(self):
        vis = self.body.isHidden()
        self.body.setVisible(vis)
        if self.btn:
            self.btn.setIcon(icon("ph.caret-up" if vis else "ph.caret-down", T.MUTED, T.TEXT_HI))

    def add(self, w):
        if isinstance(w, QWidget):
            self.lay.addWidget(w)
        else:
            self.lay.addLayout(w)
        return w


class StepSlider(QWidget):
    """Slider with fixed stops and a text label above (PPK2 'samples per second')."""
    changed = Signal(int)

    def __init__(self, labels, index=0):
        super().__init__()
        self.labels = labels
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.text = QLabel()
        v.addWidget(self.text)
        self.s = _DotSlider(len(labels))
        self.s.setValue(index)
        self.s.valueChanged.connect(self._ch)
        v.addWidget(self.s)
        self._ch(index)

    def _ch(self, i):
        self.text.setText(self.labels[i])
        self.changed.emit(i)

    def index(self):
        return self.s.value()

    def setIndex(self, i):
        self.s.setValue(i)


class _DotSlider(QSlider):
    def __init__(self, n):
        super().__init__(Qt.Horizontal)
        self.setRange(0, n - 1)
        self.setPageStep(1)
        self.setFixedHeight(18)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 12
        y = self.height() / 2
        n = self.maximum()
        x0 = 6
        cur = x0 + w * self.value() / max(1, n)
        en = self.isEnabled()
        p.setPen(QPen(QColor("#4a4a4a"), 2))
        p.drawLine(int(x0), int(y), int(x0 + w), int(y))
        p.setPen(QPen(QColor(T.ACCENT if en else T.DIM), 2))
        p.drawLine(int(x0), int(y), int(cur), int(y))
        p.setPen(Qt.NoPen)
        for i in range(n + 1):
            x = x0 + w * i / max(1, n)
            p.setBrush(QColor(T.ACCENT if (i <= self.value() and en) else "#5a5a5a"))
            p.drawEllipse(QRectF(x - 2.5, y - 2.5, 5, 5))
        p.setBrush(QColor(T.TEXT_HI if en else T.DIM))
        p.drawEllipse(QRectF(cur - 6, y - 6, 12, 12))

    def mousePressEvent(self, e):
        self._jump(e.position().x())

    def mouseMoveEvent(self, e):
        self._jump(e.position().x())

    def _jump(self, x):
        w = self.width() - 12
        self.setValue(round((x - 6) / max(1, w) * self.maximum()))


class Segmented(QWidget):
    """Two or more joined buttons (PPK2 'Source meter | Ampere meter' style)."""
    changed = Signal(int)

    def __init__(self, items, index=0):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.btns = []
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            r = "border-radius: 0;"
            if i == 0:
                r = "border-top-right-radius: 0; border-bottom-right-radius: 0;"
            elif i == len(items) - 1:
                r = "border-top-left-radius: 0; border-bottom-left-radius: 0;"
            b.setStyleSheet(f"QPushButton {{ {r} padding: 4px 8px; }}")
            b.clicked.connect(lambda _=False, k=i: self.setIndex(k, True))
            h.addWidget(b)
            self.btns.append(b)
        self.setIndex(index)

    def setIndex(self, i, emit=False):
        for k, b in enumerate(self.btns):
            b.setChecked(k == i)
        self._i = i
        if emit:
            self.changed.emit(i)

    def index(self):
        return self._i


class ColorDot(QWidget):
    def __init__(self, color, d=8):
        super().__init__()
        self.c = QColor(color)
        self.d = d
        self.setFixedSize(d + 2, d + 2)

    def setColor(self, c):
        self.c = QColor(c)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.c)
        p.drawEllipse(QRectF(1, 1, self.d, self.d))


def primary_button(text, icon_name=None):
    b = QPushButton(text)
    if icon_name:
        b.setIcon(icon(icon_name, T.TEXT_HI))
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(30)
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return b
