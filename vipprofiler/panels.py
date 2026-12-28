"""Side panels, statistics bar, right dock panels, log drawer, status bar."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSlider,
                               QSpinBox, QStackedWidget, QTabBar, QTreeWidget, QVBoxLayout,
                               QWidget)

from . import fmt
from . import theme as T
from .acquisition import RATE_STEPS, rate_label
from .widgets import (ColorDot, Section, Segmented, StepSlider, SwitchRow, discard, guard_wheel, icon, muted,
                      primary_button, tool_button)

BAUDS = ["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600", "1000000", "2000000"]
DISK_STEPS = [256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
DUR_UNITS = [("seconds", 1), ("minutes", 60), ("hours", 3600), ("days", 86400), ("until stopped", 0)]


# ==========================================================================
class DeviceHeader(QWidget):
    """'SELECT DEVICE' bar, or the connected device with an eject button."""
    choose = Signal(object)       # global pos for the port menu
    eject = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(56)
        self.stack = QStackedWidget(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack)

        self.sel = QPushButton("  SELECT DEVICE")
        self.sel.setCursor(Qt.PointingHandCursor)
        self.sel.setIcon(icon("ph.caret-down-bold", "#ffffff"))
        self.sel.setLayoutDirection(Qt.RightToLeft)
        self.sel.setStyleSheet(
            f"QPushButton {{ background: {T.ACCENT}; color: white; border: none; border-radius: 0;"
            f" font-size: 10.5pt; font-weight: 600; text-align: center; }}"
            f"QPushButton:hover {{ background: {T.ACCENT_HI}; }}")
        self.sel.clicked.connect(lambda: self.choose.emit(self.mapToGlobal(self.rect().bottomLeft())))
        self.stack.addWidget(self.sel)

        dev = QWidget()
        T.paint_bg(dev, T.BG2)
        h = QHBoxLayout(dev)
        h.setContentsMargins(14, 6, 8, 6)
        self.dicon = QLabel()
        self.dicon.setPixmap(icon("ph.lightning-fill", T.TEXT_HI).pixmap(20, 20))
        h.addWidget(self.dicon)
        h.addSpacing(6)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.name = QLabel()
        self.name.setStyleSheet(f"font-weight: 600; font-size: 10pt; color: {T.TEXT_HI};")
        self.desc = muted("", 7.5)
        tv.addWidget(self.name)
        tv.addWidget(self.desc)
        h.addLayout(tv, 1)
        b = tool_button("ph.eject-fill", "Disconnect", size=18)
        b.clicked.connect(self.eject)
        h.addWidget(b)
        dev.mousePressEvent = lambda e: self.choose.emit(self.mapToGlobal(self.rect().bottomLeft()))
        self.stack.addWidget(dev)

    def set_device(self, name, desc=""):
        if name:
            self.name.setText(name)
            self.desc.setText(self.desc.fontMetrics().elidedText(desc, Qt.ElideRight, 170))
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(0)


class ChannelRow(QWidget):
    """One visible trace: colour, name, unit, settings, remove."""
    removed = Signal(int)
    settings = Signal(int)

    def __init__(self, idx, info):
        super().__init__()
        self.idx = idx
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 1, 0, 1)
        h.setSpacing(6)
        self.dot = ColorDot(info["color"])
        h.addWidget(self.dot)
        self.name = QLabel(info["name"])
        h.addWidget(self.name, 1)
        self.unit = muted(info.get("unit", ""))
        h.addWidget(self.unit)
        g = tool_button("ph.sliders-horizontal", "Name, colour, unit, scale", size=14)
        g.clicked.connect(lambda: self.settings.emit(self.idx))
        h.addWidget(g)
        x = tool_button("ph.x", "Remove this trace from the plot (its data is kept)", size=12)
        x.clicked.connect(lambda: self.removed.emit(self.idx))
        h.addWidget(x)


class LeftPanel(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setMinimumWidth(240)
        self.setMaximumWidth(600)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        T.paint_bg(inner, T.BG2)
        self.setWidget(inner)
        self.setStyleSheet(f"QScrollArea {{ background: {T.BG2}; border: none; border-right: 1px solid {T.BG0}; }}")
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = DeviceHeader()
        outer.addWidget(self.header)
        body = QVBoxLayout()
        body.setContentsMargins(18, 14, 18, 18)
        body.setSpacing(18)
        outer.addLayout(body)

        # ---- device
        s = Section("Device")
        r = QHBoxLayout()
        r.addWidget(QLabel("Baud rate"))
        r.addStretch()
        self.baud = QComboBox()
        self.baud.setEditable(True)
        self.baud.addItems(BAUDS)
        self.baud.setCurrentText("115200")
        self.baud.setFixedWidth(110)
        r.addWidget(self.baud)
        s.add(r)
        self.input_info = muted("")
        self.input_info.setWordWrap(True)
        s.add(self.input_info)
        self.fw = QPushButton("  Board code for this tool")
        self.fw.setIcon(icon("ph.code", T.ACCENT_HI))
        self.fw.setCursor(Qt.PointingHandCursor)
        self.fw.setToolTip("Data format, an AI prompt for your MCU and IDE, and example code")
        self.fw.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {T.ACCENT_HI};"
                              f" text-align: left; padding: 2px 0; }} QPushButton:hover {{ color: white; }}")
        s.add(self.fw)
        body.addWidget(s)

        # ---- sampling
        s = Section("Sampling parameters")
        self.rate = StepSlider([rate_label(p) for p in RATE_STEPS], 3)
        s.add(self.rate)
        r = QHBoxLayout()
        r.addWidget(QLabel("Sample for"))
        self.dur = QSpinBox()
        self.dur.setRange(1, 9999)
        self.dur.setValue(1)
        self.dur.setFixedWidth(58)
        self.dur.setAlignment(Qt.AlignRight)
        r.addWidget(self.dur)
        self.dur_unit = QComboBox()
        for t, _ in DUR_UNITS:
            self.dur_unit.addItem(t)
        self.dur_unit.setCurrentIndex(4)
        self.dur.setEnabled(False)
        self.dur_unit.currentIndexChanged.connect(lambda i: self.dur.setEnabled(DUR_UNITS[i][1] > 0))
        r.addWidget(self.dur_unit, 1)
        s.add(r)
        s.lay.addSpacing(4)
        self.start = primary_button("Start", "ph.play-circle-fill")
        s.add(self.start)
        self.estimate = QLabel()
        self.estimate.setWordWrap(True)
        self.estimate.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt; border: 1px solid {T.BORDER};"
                                    f" border-radius: 3px; padding: 6px 8px;")
        s.add(self.estimate)
        s.lay.addSpacing(4)
        r = QHBoxLayout()
        self.save = QPushButton("Save")
        self.export = QPushButton("Export")
        r.addWidget(self.save)
        r.addWidget(self.export)
        s.add(r)
        self.shot = QPushButton("Screenshot")
        s.add(self.shot)
        body.addWidget(s)

        # ---- channels
        self.chsec = Section("Channels")
        self.chbox = QVBoxLayout()
        self.chbox.setSpacing(2)
        self.chsec.add(self.chbox)
        self.ch_empty = muted("No data yet")
        self.chsec.add(self.ch_empty)
        self.add_trace = QPushButton("  Add trace")
        self.add_trace.setIcon(icon("ph.plus", T.TEXT))
        self.add_trace.setCursor(Qt.PointingHandCursor)
        self.add_trace.setToolTip("Choose the traces shown in the plot")
        self.chsec.add(self.add_trace)
        body.addWidget(self.chsec)
        self.rows = []

        # ---- display
        s = Section("Display options")
        self.opt_time = SwitchRow("Timestamps", False)
        self.opt_hover = SwitchRow("Value at cursor", True)
        self.opt_mini = SwitchRow("Show minimap", True)
        for w in (self.opt_time, self.opt_hover, self.opt_mini):
            s.add(w)
        body.addWidget(s)

        # ---- temp disk
        s = Section("Temp disk")
        s.add(QLabel("Root directory"))
        self.root = QLabel()
        self.root.setStyleSheet(f"color: {T.TEXT};")
        self.root.setWordWrap(True)
        s.add(self.root)
        r = QHBoxLayout()
        self.root_change = QPushButton("Change")
        self.root_reset = QPushButton("Reset")
        r.addWidget(self.root_change)
        r.addWidget(self.root_reset)
        s.add(r)
        r = QHBoxLayout()
        r.addWidget(QLabel("Disk full trigger"))
        r.addStretch()
        self.diskfull = QSpinBox()
        self.diskfull.setRange(64, 1 << 20)
        self.diskfull.setSingleStep(256)
        self.diskfull.setValue(4096)
        self.diskfull.setFixedWidth(76)
        self.diskfull.setAlignment(Qt.AlignRight)
        r.addWidget(self.diskfull)
        r.addWidget(muted("MB"))
        s.add(r)
        self.diskslider = QSlider(Qt.Horizontal)
        self.diskslider.setRange(0, len(DISK_STEPS) - 1)
        self.diskslider.setPageStep(1)
        self.diskslider.valueChanged.connect(lambda v: self.diskfull.setValue(DISK_STEPS[v]))
        self.diskfull.valueChanged.connect(self._disk_sync)
        s.add(self.diskslider)
        body.addWidget(s)

        # ---- advanced
        s = Section("Advanced configuration", collapsed=True)
        s.add(QLabel("Time source"))
        self.timesrc = QComboBox()
        self.timesrc.addItems(["PC clock", "Board time, first field (ms)", "Board time, first field (s)",
                               "Board time, first field (µs)"])
        s.add(self.timesrc)
        s.add(QLabel("Send on connect"))
        self.on_connect = QLineEdit()
        self.on_connect.setPlaceholderText("e.g. RATE 10")
        s.add(self.on_connect)
        s.add(QLabel("Send to device"))
        r = QHBoxLayout()
        self.send_text = QLineEdit()
        self.send_btn = QPushButton("Send")
        r.addWidget(self.send_text, 1)
        r.addWidget(self.send_btn)
        s.add(r)
        self.rawlog = SwitchRow("Show received lines in log", False)
        s.add(self.rawlog)
        body.addWidget(s)
        body.addStretch()
        self._disk_sync(4096)
        guard_wheel(inner)

    def _disk_sync(self, mb):
        k = min(range(len(DISK_STEPS)), key=lambda i: abs(DISK_STEPS[i] - mb))
        self.diskslider.blockSignals(True)
        self.diskslider.setValue(k)
        self.diskslider.blockSignals(False)

    def _fit_min(self):
        """Never narrower than the content (avoids cut-off controls at any Windows scaling)."""
        need = self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width() + 4
        self.setMinimumWidth(max(240, need))

    def showEvent(self, e):
        super().showEvent(e)
        self._fit_min()

    def duration(self):
        u = DUR_UNITS[self.dur_unit.currentIndex()][1]
        return self.dur.value() * u if u else None

    def period(self):
        return RATE_STEPS[self.rate.index()]

    def set_channels(self, chans):
        """Rows for the visible traces; the rest is offered by the Add trace button."""
        for r in self.rows:
            discard(r)
        self.rows = []
        for i, c in enumerate(chans):
            if c.get("visible", True):
                row = ChannelRow(i, c)
                self.chbox.addWidget(row)
                self.rows.append(row)
        hidden = len(chans) - len(self.rows)
        self.ch_empty.setText("All traces are removed" if chans else "No data yet")
        self.ch_empty.setVisible(not self.rows)
        self.add_trace.setText(f"  Add trace  ({hidden} more)" if hidden else "  Add trace")
        self.add_trace.setEnabled(bool(chans))
        self._fit_min()
        return self.rows

    def set_waiting(self, on):
        if on:
            self.start.setText("Waiting for data…  (click to cancel)")
            self.start.setIcon(icon("ph.hourglass-medium", T.TEXT_HI))
            self.start.setStyleSheet(f"QPushButton {{ border-color: {T.ACCENT}; color: {T.ACCENT_HI}; }}")
        else:
            self.set_recording(False)

    def set_recording(self, on):
        self.start.setText("Stop" if on else "Start")
        self.start.setIcon(icon("ph.stop-circle-fill" if on else "ph.play-circle-fill", T.TEXT_HI))
        self.start.setStyleSheet(f"QPushButton {{ background: {T.REC}; border-color: {T.REC}; color: white; }}"
                                 if on else "")
        for w in (self.rate, self.dur, self.dur_unit, self.baud, self.timesrc):
            w.setEnabled(not on)
        if on:
            self.dur.setEnabled(False)
        else:
            self.dur.setEnabled(DUR_UNITS[self.dur_unit.currentIndex()][1] > 0)


# ==========================================================================
class StatsBox(QWidget):
    """One stats group (WINDOW or SELECTION) in Power Profiler style."""

    def __init__(self, title, buttons=None):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        h = QHBoxLayout()
        h.setSpacing(0)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt; font-weight: 600;")
        h.addWidget(self.title)
        self.span = QLabel("")
        self.span.setStyleSheet(f"color: {T.TEXT}; font-size: 7.5pt; padding-left: 8px;")
        h.addWidget(self.span)
        h.addStretch()
        self.btns = {}
        for key, text in (buttons or []):
            b = QPushButton(text)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px solid {T.BORDER};"
                            f" border-radius: 0; padding: 1px 6px; font-size: 7pt; color: {T.MUTED}; }}"
                            f"QPushButton:hover {{ color: {T.TEXT_HI}; background: {T.BG4}; }}"
                            f"QPushButton:disabled {{ color: {T.DIM}; }}")
            h.addWidget(b)
            self.btns[key] = b
        v.addLayout(h)
        self.frame = QFrame()
        self.frame.setStyleSheet(f"QFrame#box {{ border: 1px solid {T.BORDER}; background: {T.BG1}; }}")
        self.frame.setObjectName("box")
        self.grid = QGridLayout(self.frame)
        self.grid.setContentsMargins(10, 6, 10, 6)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(2)
        v.addWidget(self.frame)
        self._cells = []
        self._vals = []
        self._sig = None

    def clear(self, text=""):
        for w in self._cells:
            discard(w)
        self._cells = []
        self._vals = []
        self._sig = None
        self.span.setText("")
        if text:
            l = QLabel(text)
            l.setAlignment(Qt.AlignCenter)
            l.setStyleSheet(f"color: {T.MUTED}; padding: 10px;")
            self.grid.addWidget(l, 0, 0)
            self._cells.append(l)

    def _build(self, vis, has_total):
        self.clear()
        heads = ["", "average", "min", "max", "p-p"] + (["total"] if has_total else [])
        for k, t in enumerate(heads):
            l = QLabel(t)
            l.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt;")
            l.setAlignment(Qt.AlignRight if k else Qt.AlignLeft)
            self.grid.addWidget(l, 0, k)
            self._cells.append(l)
        for row, (i, c) in enumerate(vis, 1):
            name = QLabel(f'<span style="color:{c["color"]}">●</span>&nbsp; {c["name"]}')
            self.grid.addWidget(name, row, 0)
            self._cells.append(name)
            cells = []
            for k in range(len(heads) - 1):
                l = QLabel()
                l.setAlignment(Qt.AlignRight)
                l.setStyleSheet(f"color: {T.TEXT_HI}; font-size: 10pt;")
                self.grid.addWidget(l, row, k + 1)
                self._cells.append(l)
                cells.append(l)
            self._vals.append(cells)

    def show_stats(self, chans, stats, span_text):
        if not stats:
            self.clear("No data")
            self.span.setText(span_text)
            return
        vis = [(i, c) for i, c in enumerate(chans)
               if c.get("visible", True) and i < len(stats["channels"])]
        has_total = any(c.get("unit") in ("A", "W") for _, c in vis)
        sig = (tuple((i, c["name"], c["color"], c.get("unit", "")) for i, c in vis), has_total)
        if sig != self._sig:
            self._build(vis, has_total)
            self._sig = sig
        self.span.setText(span_text)
        for cells, (i, c) in zip(self._vals, vis):
            s = stats["channels"][i]
            u = c.get("unit", "")
            vals = [fmt.si(s["mean"], u), fmt.si(s["min"], u), fmt.si(s["max"], u), fmt.si(s["pp"], u)]
            if has_total:
                vals.append(fmt.si(s["integral"] / 3600.0, "Ah") if u == "A" else
                            fmt.si(s["integral"] / 3600.0, "Wh") if u == "W" else "")
            for l, t in zip(cells, vals):
                l.setText(t)


class StatsBar(QWidget):
    def __init__(self):
        super().__init__()
        T.paint_bg(self, T.BG2, f"border-top: 1px solid {T.BG0};")
        h = QHBoxLayout(self)
        h.setContentsMargins(LABEL_PAD, 8, 12, 10)
        h.setSpacing(14)
        self.window = StatsBox("WINDOW")
        self.selection = StatsBox("SELECTION", [("zoom", "ZOOM TO SELECTION"), ("all", "SELECT ALL"),
                                                ("clear", "CLEAR")])
        h.addWidget(self.window, 1)
        h.addWidget(self.selection, 1)


LABEL_PAD = 12


# ==========================================================================
class Card(QFrame):
    remove = Signal()
    goto = Signal()

    def __init__(self, badge, color, title):
        super().__init__()
        self.setStyleSheet(f"QFrame#card {{ background: {T.BG3}; border-radius: 4px; }}")
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 6, 8)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(6)
        b = QLabel(badge)
        b.setStyleSheet(f"background: {color}; color: {T.BG0}; font-weight: 700; font-size: 7.5pt;"
                        f" padding: 1px 5px; border-radius: 2px;")
        h.addWidget(b)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color: {T.TEXT}; font-size: 8.5pt;")
        h.addWidget(self.title, 1)
        g = tool_button("ph.crosshair-simple", "Show in plot", size=14)
        g.clicked.connect(self.goto)
        h.addWidget(g)
        x = tool_button("ph.x", "Remove", size=13)
        x.clicked.connect(self.remove)
        h.addWidget(x)
        v.addLayout(h)
        self.body = QLabel()
        self.body.setTextFormat(Qt.RichText)
        self.body.setWordWrap(True)
        self.body.setStyleSheet(f"color: {T.TEXT}; font-size: 8.5pt;")
        self.body.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        v.addWidget(self.body)


class PanelBase(QWidget):
    def __init__(self, title, action=None, action_tip=""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 10, 10)
        v.setSpacing(10)
        h = QHBoxLayout()
        t = QLabel(title)
        t.setStyleSheet(f"font-size: 10.5pt; font-weight: 600; color: {T.TEXT_HI};")
        h.addWidget(t)
        h.addStretch()
        self.action = None
        if action:
            self.action = tool_button(action, action_tip, size=16)
            h.addWidget(self.action)
        v.addLayout(h)
        self.v = v


class ListPanel(PanelBase):
    def __init__(self, title, action, tip, empty):
        super().__init__(title, action, tip)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        w = QWidget()
        self.list = QVBoxLayout(w)
        self.list.setContentsMargins(0, 0, 4, 0)
        self.list.setSpacing(8)
        self.empty = muted(empty)
        self.empty.setWordWrap(True)
        self.list.addWidget(self.empty)
        self.list.addStretch()
        sa.setWidget(w)
        self.v.addWidget(sa, 1)
        self.cards = []

    def clear_cards(self):
        for c in self.cards:
            discard(c)
        self.cards = []
        self.empty.show()

    def add_card(self, card):
        self.list.insertWidget(self.list.count() - 1, card)
        self.cards.append(card)
        self.empty.hide()


def link(text, href):
    return f'<a href="{href}" style="color:{T.TEXT_HI}; text-decoration:none;">{text}</a>'


class PeaksPanel(PanelBase):
    find = Signal()
    picked = Signal(float, float)

    def __init__(self):
        super().__init__("Find peaks")
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("Channel"), 0, 0)
        self.channel = QComboBox()
        g.addWidget(self.channel, 0, 1)
        g.addWidget(QLabel("Find"), 1, 0)
        self.kind = Segmented(["Maximum", "Minimum"], 0)
        g.addWidget(self.kind, 1, 1)
        g.addWidget(QLabel("In"), 2, 0)
        self.where = Segmented(["Selection", "Window", "All"], 2)
        g.addWidget(self.where, 2, 1)
        g.addWidget(QLabel("Above"), 3, 0)
        self.thr = QLineEdit()
        self.thr.setPlaceholderText("any value")
        g.addWidget(self.thr, 3, 1)
        g.addWidget(QLabel("Spacing"), 4, 0)
        self.sep = QComboBox()
        self.seps = [("none", 0), ("1 s", 1), ("10 s", 10), ("1 min", 60), ("10 min", 600), ("1 h", 3600),
                     ("1 per day", "day")]
        self.sep.addItems([s for s, _ in self.seps])
        self.sep.setCurrentIndex(3)
        g.addWidget(self.sep, 4, 1)
        g.addWidget(QLabel("Count"), 5, 0)
        self.count = QSpinBox()
        self.count.setRange(1, 500)
        self.count.setValue(10)
        g.addWidget(self.count, 5, 1)
        self.v.addLayout(g)
        b = QPushButton("Find")
        b.setIcon(icon("ph.magnifying-glass", T.TEXT))
        b.clicked.connect(self.find)
        self.v.addWidget(b)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["#", "time", "value"])
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.setStyleSheet(f"QTreeWidget {{ background: {T.BG2}; }} QTreeWidget::item {{ padding: 3px; }}")
        self.tree.itemClicked.connect(lambda it, _: self.picked.emit(it.data(0, Qt.UserRole),
                                                                     it.data(2, Qt.UserRole)))
        self.v.addWidget(self.tree, 1)

    def threshold(self):
        try:
            return float(self.thr.text().replace(",", "."))
        except ValueError:
            return None

    def spacing(self):
        return self.seps[self.sep.currentIndex()][1]


class NotesPanel(PanelBase):
    def __init__(self):
        super().__init__("Notes")
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("Notes saved with this session")
        self.edit.setStyleSheet(f"background: {T.BG1}; border: 1px solid {T.BORDER};")
        self.v.addWidget(self.edit, 1)


class RightDock(QWidget):
    """Logic 2 style: icon strip on the far right, panel opens to its left."""
    opened = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(44)
        self.setMaximumWidth(44)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(260)
        T.paint_bg(self.stack, T.BG2, f"border-left: 1px solid {T.BG0};")
        self.stack.hide()
        h.addWidget(self.stack)
        strip = QWidget()
        strip.setFixedWidth(44)
        T.paint_bg(strip, T.BG2, f"border-left: 1px solid {T.BG0};")
        sv = QVBoxLayout(strip)
        sv.setContentsMargins(4, 10, 4, 10)
        sv.setSpacing(6)
        sv.addStretch(1)
        h.addWidget(strip)
        self.measure = ListPanel("Measurements", "ph.plus", "Add measurement from selection  (M)",
                                 "Select a range with Shift + drag, then press + or M.")
        self.markers = ListPanel("Timing markers", "ph.plus", "Add marker pair  (T)",
                                 "Add a pair of markers to read time and value differences.")
        self.peaks = PeaksPanel()
        self.notes = NotesPanel()
        self.btns = []
        for p, ic, tip in ((self.measure, "ph.ruler", "Measurements"),
                           (self.markers, "ph.flag-banner", "Timing markers"),
                           (self.peaks, "ph.chart-line-up", "Find peaks"),
                           (self.notes, "ph.note-pencil", "Notes")):
            self.stack.addWidget(p)
            b = tool_button(ic, tip, checkable=True, size=20)
            b.setFixedSize(36, 36)
            b.clicked.connect(lambda on, w=p, btn=b: self.show_panel(w if on else None))
            sv.addWidget(b)
            self.btns.append(b)
        sv.addStretch(3)
        self.strip = strip
        guard_wheel(self.stack)

    def show_panel(self, w):
        for b in self.btns:
            b.setChecked(False)
        was = self.stack.isVisible()
        if w is None:
            self.stack.hide()
            self.setMinimumWidth(44)
            self.setMaximumWidth(44)
            if was:
                self.opened.emit(False)
            return
        self.stack.setCurrentWidget(w)
        self.btns[self.stack.indexOf(w)].setChecked(True)
        self.stack.show()
        self.setMinimumWidth(44 + 260)
        self.setMaximumWidth(44 + 900)
        if not was:
            self.opened.emit(True)


# ==========================================================================
class LogDrawer(QWidget):
    def __init__(self):
        super().__init__()
        T.paint_bg(self, T.BG1, f"border-top: 1px solid {T.BG0};")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        h = QHBoxLayout()
        h.setContentsMargins(10, 3, 10, 3)
        t = QLabel("LOG")
        t.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt; font-weight: 600;")
        h.addWidget(t)
        h.addStretch()
        self.auto = SwitchRow("Autoscroll", True, compact=True)
        self.auto.label.setStyleSheet(f"color: {T.MUTED}; font-size: 8pt;")
        h.addWidget(self.auto)
        h.addSpacing(10)
        self.clear_btn = QPushButton("Clear")
        self.open_btn = QPushButton("Open log file")
        for b in (self.clear_btn, self.open_btn):
            b.setStyleSheet("padding: 2px 8px; font-size: 8pt;")
            h.addWidget(b)
        v.addLayout(h)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(3000)
        self.text.setFont(T.mono_font(8.5))
        self.text.setStyleSheet(f"background: {T.BG1}; border: none; border-top: 1px solid {T.BORDER};")
        v.addWidget(self.text)
        self.clear_btn.clicked.connect(self.text.clear)
        self.setFixedHeight(170)

    def add(self, line):
        self.text.appendPlainText(line)
        if self.auto.isChecked():
            self.text.verticalScrollBar().setValue(self.text.verticalScrollBar().maximum())


class BottomBar(QWidget):
    """Logic 2 style status bar: device, session tabs, recording info, toggles."""
    device = Signal(object)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(32)
        T.paint_bg(self, T.BG2, f"border-top: 1px solid {T.BG0};")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 8, 0)
        h.setSpacing(0)
        self.dev = QPushButton()
        self.dev.setCursor(Qt.PointingHandCursor)
        self.dev.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-right: 1px solid {T.BG0};"
                               f" border-radius: 0; padding: 0 14px; color: {T.MUTED}; text-align: left; }}"
                               f"QPushButton:hover {{ background: {T.BG4}; }}")
        self.dev.setFixedHeight(32)
        self.dev.setMinimumWidth(150)
        self.dev.clicked.connect(lambda: self.device.emit(self.dev.mapToGlobal(self.dev.rect().topLeft())))
        h.addWidget(self.dev)
        self.tabs = QTabBar()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setStyleSheet(f"QTabBar::tab {{ height: 32px; padding: 0 10px 0 14px; border-right: 1px solid {T.BG0}; }}")
        h.addWidget(self.tabs)
        self.add = tool_button("ph.plus", "New session  (Ctrl+N)", size=14)
        self.add.setFixedSize(32, 32)
        h.addWidget(self.add)
        h.addStretch()
        self.rec = QLabel("")
        self.rec.setStyleSheet(f"color: {T.TEXT}; padding: 0 12px;")
        h.addWidget(self.rec)
        self.log = self._toggle("LOG")
        self.side = self._toggle("SIDE PANEL", True)
        h.addWidget(self.log)
        h.addWidget(self.side)

    def _toggle(self, text, on=False):
        w = SwitchRow(text, on, compact=True)
        w.label.setStyleSheet(f"color: {T.MUTED}; font-size: 7.5pt; font-weight: 600;")
        w.layout().setContentsMargins(14, 0, 4, 0)
        return w

    def set_device(self, state, text):
        col = {"connected": "#4cbf6a", "connecting": "#efd34a", "retry": "#f29b38"}.get(state, T.DIM)
        self.dev.setText(f"  {text}")
        self.dev.setIcon(icon("ph.circle-fill", col))
        self.dev.setIconSize(QSize(8, 8))
