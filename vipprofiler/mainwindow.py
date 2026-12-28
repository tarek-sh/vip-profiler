"""Main window: connects device, acquisition, storage and all views."""
import json
import os
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QGuiApplication, QIcon,
                           QKeySequence, QPainter, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton,
                               QSplitter, QVBoxLayout, QWidget)

from . import __version__ as VERSION
from . import fmt
from . import theme as T
from .acquisition import DEMO, Acquisition, default_channel, is_measurement, list_ports
from .dialogs import (ChannelDialog, ExportDialog, FirmwareDialog, HelpDialog, LicensesDialog,
                      PowerDialog, RecoverDialog, StartDialog)
from .panels import BottomBar, Card, LeftPanel, LogDrawer, RightDock, StatsBar, link
from .plots import PlotArea
from .store import APP, EXT, Store, node_dtype, open_archive, raw_dtype, recoverable
from .tour import Tour
from .widgets import Switch, icon, tool_button

SPANS = [("1 s", 1), ("10 s", 10), ("1 min", 60), ("10 min", 600), ("1 h", 3600), ("6 h", 21600),
         ("1 day", 86400), ("All", None)]
TIME_MODES = ["pc", "ms", "s", "us"]


def trace_icon(color, on):
    """Check box in the colour of a trace, for the Add trace menu."""
    icon = QIcon()
    for k in (1, 2, 3):                 # sharp on every Windows display scale
        pm = QPixmap(16 * k, 16 * k)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.scale(k, k)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 1.4))
        p.setBrush(QColor(color) if on else Qt.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, 12, 12), 2.5, 2.5)
        if on:
            p.setPen(QPen(QColor(T.BG0), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(5, 8.2), QPointF(7.2, 10.4), QPointF(11, 5.8)])
        p.end()
        pm.setDevicePixelRatio(k)
        icon.addPixmap(pm)
    return icon


def keep_awake(on):
    if sys.platform == "win32":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        f = ctypes.windll.kernel32.SetThreadExecutionState
        f.argtypes = (ctypes.c_uint,)
        f.restype = ctypes.c_uint
        f(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


class Session:
    def __init__(self, num):
        self.num = num
        self.name = f"Session {num}"
        self.store = None
        self.view = None
        self.sel = None
        self.tab_button = None

    @property
    def meta(self):
        return self.store.meta if self.store else None

    def unsaved(self):
        """True for new recordings, and for saved sessions with changed notes, markers or channels."""
        if self.store is None or self.store.count == 0:
            return False
        return self.store.meta.get("status") in ("recording", "unsaved") or bool(self.store.meta.get("edited"))

    def origin(self):
        if not self.store:
            return 0.0
        return self.store.meta.get("origin") or self.store.t_start or 0.0


class MainWindow(QMainWindow):
    def __init__(self, auto=False):
        """auto=True: unattended start (no dialogs, no tour); used with --record."""
        super().__init__()
        self.settings = QSettings("VIPProfiler", "VIPProfiler")
        self.acq = Acquisition()
        self.sessions = []
        self.cur = None
        self.rec = None              # session being recorded
        self.labels = None           # field labels from the device (time field removed)
        self.in_rate = 0.0
        self.pending_start = False
        self._new_data = False
        self._last_disk_check = 0
        self._last_live = None
        self._port = None
        self._port_desc = ""
        self._session_counter = 0
        self._last_data = time.time()
        self._last_health = {}
        self._stalled = False
        self._stalled_since = 0.0
        self._dropped_logged = 0
        self._last_draw = 0.0
        self.saved_ch = json.loads(self.settings.value("channels", "{}") or "{}")
        self.power_cfg = json.loads(self.settings.value("power", "{}") or "{}")
        self.hidden = set()          # traces removed from the plot; a new start shows all traces again
        for c in list(self.saved_ch.values()) + [self.power_cfg]:
            c.pop("visible", None)   # versions before 1.4 kept a hidden trace hidden for ever
        self.power_cfg.pop("enabled", None)
        self.on_start = str(self.settings.value("on_start", "ask"))   # ask, new, same
        self.auto = auto
        self.tour = None
        self.setWindowTitle(APP)
        self.setAcceptDrops(True)
        self.resize(1440, 900)
        self._build()
        self._menus()
        self._shortcuts()
        self._connect()
        self._restore()
        self.new_session()
        self._update_estimate()
        self._log_file = None
        if not auto:
            QTimer.singleShot(400, self._after_start)

    def _after_start(self):
        self.check_recovery()
        if self.settings.value("tour_done", "") == "" and self.isVisible() and not self.rec \
                and not (self.cur and self.cur.store):
            self.start_tour()

    def start_tour(self):
        """Short tour. It comes by itself only once per Windows user; Help > Show tour repeats it."""
        if self.tour:
            return
        self.settings.setValue("tour_done", VERSION)
        self.settings.sync()
        L, p = self.left, self.plot
        if not L.isVisible():
            self.bottom.side.setChecked(True)

        def left(*ws):
            def fn():
                L.ensureWidgetVisible(ws[-1])
                L.ensureWidgetVisible(ws[0])
                return ws
            return fn
        steps = [
            (left(L.header), "Select your board",
             "Choose the COM port of your board here. No board yet? Choose “Demo signal” to try the program."),
            (left(L.rate), "Sampling rate",
             "How many samples are stored. Fewer samples make smaller files, so you can record for days or months. "
             "The size is shown below."),
            (left(L.start), "Start and stop",
             "Start the recording here. The data is written to your disk all the time, so nothing is lost if "
             "the PC stops."),
            (left(L.chsec), "Voltage, current, power",
             "All traces are on. Remove a trace with ×, and bring it back with “Add trace”. "
             "Removed traces are still recorded."),
            (lambda: (p,), "Look at the data",
             "Mouse wheel: zoom. Drag: move in time. Shift + drag: select a part and see its average, "
             "minimum, maximum and energy. “All” shows the whole recording."),
            (lambda: (self.dock.strip,), "Tools",
             "Measurements, time markers, peak search and notes are here."),
            (left(L.fw), "Code for your board",
             "Your board only needs to send lines like “12.34,0.56”. Here you find ready code, "
             "and a prompt for your AI assistant."),
        ]
        self.tour = Tour(self, steps)
        self.tour.finished.connect(self._tour_end)

    def _tour_end(self):
        self.tour = None
        self.left.verticalScrollBar().setValue(0)

    # ======================================================================== UI
    def _build(self):
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        main = QSplitter(Qt.Horizontal)
        main.setChildrenCollapsible(False)
        main.setHandleWidth(4)
        main.setStyleSheet(f"QSplitter::handle {{ background: {T.BG0}; }}"
                           f"QSplitter::handle:hover {{ background: {T.ACCENT}; }}")
        self.hsplit = main
        outer.addWidget(main, 1)

        self.left = LeftPanel()
        main.addWidget(self.left)

        center = QWidget()
        T.paint_bg(center, T.BG1)
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self._toolbar())
        self.plot = PlotArea()
        cv.addWidget(self.plot, 1)
        self.stats = StatsBar()
        cv.addWidget(self.stats)
        self.center = center
        main.addWidget(center)

        self.dock = RightDock()
        main.addWidget(self.dock)
        main.setStretchFactor(0, 0)
        main.setStretchFactor(1, 1)
        main.setStretchFactor(2, 0)
        self._dock_w = 360
        self.dock.opened.connect(self._dock_opened)

        self.logd = LogDrawer()
        self.logd.hide()
        outer.addWidget(self.logd)
        self.bottom = BottomBar()
        outer.addWidget(self.bottom)
        self.bottom.set_device("idle", "Disconnected")
        self.stats.window.clear("")
        self.stats.selection.clear("Hold Shift and drag to make a selection")

    def _toolbar(self):
        bar = QWidget()
        bar.setFixedHeight(44)
        T.paint_bg(bar, T.BG2, f"border-bottom: 1px solid {T.BG0};")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 0, 14, 0)
        h.setSpacing(10)
        self.play = QPushButton()
        self.play.setFixedSize(40, 30)
        self.play.setIconSize(QSize(18, 18))
        self.play.setCursor(Qt.PointingHandCursor)
        self.play.setToolTip("Start  (Ctrl+R)")
        h.addWidget(self.play)
        self._play_style(False)
        h.addSpacing(10)
        lock_l = QLabel("Lock Y-axis")
        self.lock = Switch(False)
        h.addWidget(lock_l)
        h.addWidget(self.lock)
        h.addStretch(1)
        self.spans = QButtonGroup(self)
        self.spans.setExclusive(True)
        for k, (t, s) in enumerate(SPANS):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedSize(62, 24)
            b.setStyleSheet(f"QPushButton {{ background: {T.BG1}; border: 1px solid {T.BORDER}; border-radius: 2px;"
                            f" padding: 0; font-size: 8.5pt; }}"
                            f"QPushButton:checked {{ background: {T.BG1}; border-color: {T.ACCENT}; color: {T.ACCENT_HI}; }}"
                            f"QPushButton:hover {{ background: {T.BG4}; }}")
            self.spans.addButton(b, k)
            h.addWidget(b)
        h.addStretch(1)
        self.live_l = QLabel("LIVE VIEW")
        self.live_l.setStyleSheet(f"color: {T.MUTED}; font-size: 8pt; font-weight: 600;")
        self.live = Switch(False)
        h.addWidget(self.live_l)
        h.addWidget(self.live)
        return bar

    def _play_style(self, rec):
        col = T.REC if rec else T.ACCENT
        self.play.setIcon(icon("ph.stop-fill" if rec else "ph.play-fill", "#ffffff"))
        self.play.setStyleSheet(f"QPushButton {{ background: {col}; border: none; border-radius: 3px; }}"
                                f"QPushButton:hover {{ background: {T.ACCENT_HI if not rec else '#f06a6e'}; }}")
        self.play.setToolTip(("Stop" if rec else "Start") + "  (Ctrl+R)")

    def _menus(self):
        mb = self.menuBar()

        def act(menu, text, fn, key=None, checkable=False):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.setCheckable(checkable)
            a.triggered.connect(fn)
            menu.addAction(a)
            return a

        m = mb.addMenu("File")
        act(m, "New session", lambda: self.new_session(), "Ctrl+N")
        act(m, "Open…", self.open_file, "Ctrl+O")
        self.recent_menu = m.addMenu("Open recent")
        self._fill_recent()
        m.addSeparator()
        act(m, "Save", self.save, "Ctrl+S")
        act(m, "Save as…", lambda: self.save(True), "Ctrl+Shift+S")
        act(m, "Export CSV…", self.export, "Ctrl+E")
        act(m, "Screenshot…", self.screenshot, "F12")
        m.addSeparator()
        act(m, "Recover unsaved sessions…", lambda: self.check_recovery(True))
        act(m, "Close session", lambda: self.close_session(self.bottom.tabs.currentIndex()), "Ctrl+W")
        m.addSeparator()
        act(m, "Exit", self.close)

        m = mb.addMenu("Edit")
        act(m, "Select all", self.select_all, "Ctrl+A")
        act(m, "Clear selection", lambda: self.plot.set_selection(None))
        m.addSeparator()
        act(m, "Add timing markers", self.add_markers)
        act(m, "Remove all timing markers", self.clear_markers)

        m = mb.addMenu("View")
        act(m, "Zoom to all", self.plot.zoom_all)
        act(m, "Zoom to selection", self.zoom_selection)
        act(m, "Zoom in", lambda: self.plot.zoom(0.5))
        act(m, "Zoom out", lambda: self.plot.zoom(2.0))
        m.addSeparator()
        self.a_live = act(m, "Live view", lambda on: self.live.setChecked(on), checkable=True)
        self.a_lock = act(m, "Lock Y-axis", lambda on: self.lock.setChecked(on), checkable=True)
        self.a_time = act(m, "Timestamps", lambda on: self.left.opt_time.setChecked(on), checkable=True)
        self.a_mini = act(m, "Minimap", lambda on: self.left.opt_mini.setChecked(on), checkable=True)
        m.addSeparator()
        self.a_side = act(m, "Side panel", lambda on: self.bottom.side.setChecked(on), checkable=True)
        self.a_log = act(m, "Log", lambda on: self.bottom.log.setChecked(on), checkable=True)
        act(m, "Add or remove traces…", lambda: self.trace_menu(self.plot.add_btn.mapToGlobal(
            self.plot.add_btn.rect().bottomLeft())))
        act(m, "Show all traces", self.show_all_channels)

        m = mb.addMenu("Capture")
        self.a_start = act(m, "Start", self.toggle_record, "Ctrl+R")
        m.addSeparator()
        self.dev_menu = m.addMenu("Device")
        self.dev_menu.aboutToShow.connect(lambda: self._fill_device_menu(self.dev_menu))
        act(m, "Disconnect", self.disconnect_device)
        m.addSeparator()
        sub = m.addMenu("If the session already has data")
        grp = QActionGroup(self)
        self.a_onstart = {}
        for key, text in (("ask", "Ask me"), ("new", "Always start a new session"),
                          ("same", "Always continue in the same session")):
            a = act(sub, text, lambda _=False, k=key: self._set_on_start(k), checkable=True)
            grp.addAction(a)
            a.setChecked(key == self.on_start)
            self.a_onstart[key] = a

        m = mb.addMenu("Measure")
        act(m, "Measure selection", self.add_measurement)
        act(m, "Find peaks…", lambda: self.dock.show_panel(self.dock.peaks))
        act(m, "Jump to maximum", lambda: self.jump_extreme("max"))
        act(m, "Jump to minimum", lambda: self.jump_extreme("min"))

        m = mb.addMenu("Help")
        act(m, "Help", lambda: HelpDialog(self).exec(), "F1")
        act(m, "Show tour", self.start_tour)
        act(m, "Open data folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.root())))
        act(m, "Licences", lambda: LicensesDialog(self).exec())
        act(m, f"About {APP}", lambda: QMessageBox.about(
            self, APP, f"<b>{APP} {VERSION}</b><br>Voltage, current and power logger.<br><br>"
                       f"Python {sys.version.split()[0]} · PySide6 · pyqtgraph · pyserial · QtAwesome (Phosphor icons)"))

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.activated.connect(fn)
        sc("Home", self.plot.zoom_all)
        sc("End", lambda: self.live.setChecked(True))
        sc("+", lambda: self.plot.zoom(0.5))
        sc("=", lambda: self.plot.zoom(0.5))
        sc("-", lambda: self.plot.zoom(2.0))
        sc("Left", lambda: self.plot.pan(-0.2))
        sc("Right", lambda: self.plot.pan(0.2))
        sc("M", self.add_measurement)
        sc("T", self.add_markers)
        sc("Escape", lambda: self.plot.set_selection(None))

    def _connect(self):
        L = self.left
        L.header.choose.connect(self.device_menu)
        L.header.eject.connect(self.disconnect_device)
        self.bottom.device.connect(self.device_menu)
        L.start.clicked.connect(self.toggle_record)
        self.play.clicked.connect(self.toggle_record)
        L.save.clicked.connect(lambda: self.save())
        L.export.clicked.connect(self.export)
        L.shot.clicked.connect(self.screenshot)
        L.rate.changed.connect(lambda _: self._update_estimate())
        L.dur.valueChanged.connect(lambda _: self._update_estimate())
        L.dur_unit.currentIndexChanged.connect(lambda _: self._update_estimate())
        L.add_trace.clicked.connect(lambda: self.trace_menu(L.add_trace.mapToGlobal(
            L.add_trace.rect().bottomLeft())))
        L.opt_time.toggled.connect(self._opt_time)
        L.opt_hover.toggled.connect(lambda on: setattr(self.plot, "hover", on))
        L.opt_mini.toggled.connect(self._opt_mini)
        L.root_change.clicked.connect(self._root_change)
        L.root_reset.clicked.connect(lambda: self._set_root(self._default_root()))
        L.timesrc.currentIndexChanged.connect(self._time_mode)
        L.send_btn.clicked.connect(self._send)
        L.send_text.returnPressed.connect(self._send)
        L.fw.clicked.connect(lambda: FirmwareDialog(self, L.baud.currentText()).exec())
        L.baud.activated.connect(lambda _: self._baud_changed())
        L.baud.lineEdit().editingFinished.connect(self._baud_changed)
        L.rawlog.toggled.connect(lambda on: self.acq.cfg.__setitem__("raw_log", on))
        self.hsplit.splitterMoved.connect(lambda *_: self._remember_dock())

        self.lock.toggled.connect(self._lock)
        self.live.toggled.connect(self._live_toggled)
        self.spans.idClicked.connect(self._span)

        p = self.plot
        p.viewChanged.connect(lambda a, b: self._stats_timer.isActive() or self._stats_timer.start())
        p.selectionChanged.connect(self._selection)
        p.liveChanged.connect(lambda on: (self.live.blockSignals(True), self.live.setChecked(on),
                                          self.live.blockSignals(False), self.a_live.setChecked(on)))
        p.markersChanged.connect(self._markers_moved)
        p.laneContext.connect(self.lane_menu)
        p.laneSettings.connect(self.channel_settings)
        p.laneRemove.connect(lambda c: self.set_channel_visible(c, False))
        p.addTrace.connect(self.trace_menu)
        p.hintAction.connect(self._hint_action)
        p.minimapChanged.connect(self._minimap_changed)

        sb = self.stats.selection.btns
        sb["zoom"].clicked.connect(self.zoom_selection)
        sb["all"].clicked.connect(self.select_all)
        sb["clear"].clicked.connect(lambda: self.plot.set_selection(None))

        d = self.dock
        d.measure.action.clicked.connect(self.add_measurement)
        d.markers.action.clicked.connect(self.add_markers)
        d.peaks.find.connect(self.find_peaks)
        d.peaks.picked.connect(self._peak_picked)
        d.notes.edit.textChanged.connect(self._notes_changed)

        b = self.bottom
        b.tabs.currentChanged.connect(self._tab_changed)
        b.tabs.tabCloseRequested.connect(self.close_session)
        b.tabs.tabMoved.connect(self._tab_moved)
        b.add.clicked.connect(lambda: self.new_session())
        b.log.toggled.connect(lambda on: (self.logd.setVisible(on), self.a_log.setChecked(on)))
        b.side.toggled.connect(lambda on: (self.left.setVisible(on), self.a_side.setChecked(on)))
        self.logd.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._log_path())))

        a = self.acq
        a.state.connect(self._acq_state)
        a.fieldsChanged.connect(self._fields)
        a.live.connect(self._live_values)
        a.health.connect(self._health)
        a.failed.connect(self._rec_failed)
        a.timeBad.connect(self._time_bad)
        a.log.connect(self.log)
        a.recorded.connect(lambda n: setattr(self, "_new_data", True))

        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(200)
        self._stats_timer.timeout.connect(self._update_window_stats)
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(800)
        self._notes_timer.timeout.connect(self._save_meta)
        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()
        self._slow = QTimer(self)
        self._slow.setInterval(1500)
        self._slow.timeout.connect(self._on_slow)
        self._slow.start()

    # ================================================================== settings
    def _default_root(self):
        """Not in %TEMP%: Windows Storage Sense may delete old temp files during a long log."""
        if sys.platform == "win32":
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        else:
            base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        return os.path.join(base, "VIPProfiler", "sessions")

    def root(self):
        r = self.settings.value("root", "") or self._default_root()
        os.makedirs(r, exist_ok=True)
        return r

    def _set_root(self, path):
        if self.rec:
            return
        self.settings.setValue("root", path)
        self.left.root.setText(path)
        self._update_estimate()

    def _root_change(self):
        p = QFileDialog.getExistingDirectory(self, "Root directory", self.root())
        if p:
            self._set_root(p)

    def _restore(self):
        s = self.settings
        if s.value("ver", "") == "" and s.value("rate") is not None:
            # Until 1.3 the mouse wheel could change these settings by accident: back to normal, once.
            for k in ("timesrc", "diskfull", "dur", "dur_unit"):
                s.remove(k)
        s.setValue("ver", VERSION)
        g = s.value("geometry")
        if g:
            self.restoreGeometry(g)
        L = self.left
        L.baud.setCurrentText(s.value("baud", "115200"))
        L.rate.setIndex(int(s.value("rate", 3)))
        L.dur.setValue(int(s.value("dur", 1)))
        L.dur_unit.setCurrentIndex(int(s.value("dur_unit", 4)))
        L.opt_time.setChecked(s.value("opt_time", "false") == "true")
        L.opt_hover.setChecked(s.value("opt_hover", "true") == "true")
        L.opt_mini.setChecked(s.value("opt_mini", "true") == "true")
        L.diskfull.setValue(int(s.value("diskfull", 4096)))
        L.timesrc.setCurrentIndex(int(s.value("timesrc", 0)))
        L.on_connect.setText(s.value("on_connect", ""))
        L.root.setText(self.root())
        k = int(s.value("span", 1))
        self.spans.button(k).setChecked(True)
        self.plot.span = SPANS[k][1]
        self.lock.setChecked(s.value("lock", "false") == "true")
        self._left_w = int(s.value("left_w", 280))
        self._dock_w = int(s.value("dock_w", 360))
        QTimer.singleShot(0, self._apply_widths)
        self.left.rawlog.setChecked(s.value("rawlog", "false") == "true")
        side = s.value("side", "true") == "true"
        self.bottom.side.setChecked(side)
        self.left.setVisible(side)
        self.a_side.setChecked(side)
        self.a_time.setChecked(L.opt_time.isChecked())
        self.a_mini.setChecked(L.opt_mini.isChecked())
        self.plot.set_absolute(L.opt_time.isChecked())
        self.plot.set_minimap_visible(L.opt_mini.isChecked())
        self.plot.hover = L.opt_hover.isChecked()

    def _store_settings(self):
        s = self.settings
        L = self.left
        s.setValue("geometry", self.saveGeometry())
        s.setValue("baud", L.baud.currentText())
        s.setValue("rate", L.rate.index())
        s.setValue("dur", L.dur.value())
        s.setValue("dur_unit", L.dur_unit.currentIndex())
        s.setValue("opt_time", "true" if L.opt_time.isChecked() else "false")
        s.setValue("opt_hover", "true" if L.opt_hover.isChecked() else "false")
        s.setValue("opt_mini", "true" if L.opt_mini.isChecked() else "false")
        s.setValue("diskfull", L.diskfull.value())
        s.setValue("timesrc", L.timesrc.currentIndex())
        s.setValue("on_connect", L.on_connect.text())
        s.setValue("span", max(0, self.spans.checkedId()))
        s.setValue("lock", "true" if self.lock.isChecked() else "false")
        s.setValue("side", "true" if self.bottom.side.isChecked() else "false")
        sz = self.hsplit.sizes()
        if self.left.isVisible():
            s.setValue("left_w", sz[0])
        if self.dock.stack.isVisible():
            s.setValue("dock_w", sz[2])
        s.setValue("rawlog", "true" if self.left.rawlog.isChecked() else "false")
        s.setValue("channels", json.dumps(self.saved_ch))
        s.setValue("power", json.dumps(self.power_cfg))
        if self._port:
            s.setValue("port", self._port)

    def _apply_widths(self):
        sz = self.hsplit.sizes()
        total = sum(sz)
        lw = self._left_w if self.left.isVisible() else 0
        dw = self._dock_w + 44 if self.dock.stack.isVisible() else 44
        self.hsplit.setSizes([lw, max(300, total - lw - dw), dw])

    def _dock_opened(self, on):
        sz = self.hsplit.sizes()
        if on:
            self.hsplit.setSizes([sz[0], max(300, sz[1] + sz[2] - self._dock_w - 44), self._dock_w + 44])
        else:
            self._dock_w = max(260, self._dock_w)

    def _remember_dock(self):
        if self.dock.stack.isVisible():
            self._dock_w = self.hsplit.sizes()[2] - 44

    # ==================================================================== log
    def _log_path(self):
        return os.path.join(self.root(), "vipprofiler.log")

    def log(self, text):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}"
        self.logd.add(line)
        try:
            p = self._log_path()
            if os.path.exists(p) and os.path.getsize(p) > 5 << 20:
                os.replace(p, p + ".1")
            with open(p, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # ================================================================= device
    def device_menu(self, pos):
        m = QMenu(self)
        self._fill_device_menu(m)
        m.exec(pos)

    def _fill_device_menu(self, m):
        m.clear()
        ports = list_ports()
        for dev, desc in ports:
            a = m.addAction(f"{dev}    {desc}" if desc else dev)
            a.setIcon(icon("ph.cpu", T.TEXT))
            a.triggered.connect(lambda _=False, d=dev, ds=desc: self.connect_device(d, ds))
            if dev == self._port:
                a.setCheckable(True)
                a.setChecked(True)
        if not ports:
            a = m.addAction("No serial ports found")
            a.setEnabled(False)
        m.addSeparator()
        a = m.addAction("Demo signal")
        a.setIcon(icon("ph.activity", T.TEXT))
        a.triggered.connect(lambda: self.connect_device(DEMO, "Simulated solar panel"))
        if self._port:
            m.addSeparator()
            a = m.addAction("Disconnect")
            a.triggered.connect(self.disconnect_device)
        m.addSeparator()
        a = m.addAction("Refresh")
        a.setIcon(icon("ph.arrows-clockwise", T.TEXT))
        a.triggered.connect(lambda: QTimer.singleShot(0, lambda: self.device_menu(
            self.left.header.mapToGlobal(self.left.header.rect().bottomLeft()))))

    def connect_device(self, port, desc=""):
        if self.rec:
            QMessageBox.information(self, APP, "Stop the recording before changing the device.")
            return
        try:
            baud = int(self.left.baud.currentText())
        except ValueError:
            baud = 115200
        if port != self._port:
            self.hidden.clear()
        self._port, self._port_desc = port, desc
        self.labels = None
        self.acq.cfg = self._acq_cfg()
        self._conn_baud = baud
        self.acq.connect_source(port, baud, self.left.on_connect.text())
        self.left.header.set_device(port, desc or (f"{baud} baud" if port != DEMO else ""))
        self.settings.setValue("port", port)
        self._refresh_channels()

    def disconnect_device(self):
        if self.rec:
            if QMessageBox.question(self, APP, "Stop the recording and disconnect?") != QMessageBox.Yes:
                return
            self.stop_record()
        self.acq.disconnect_source()
        self._port = None
        self.labels = None
        self.in_rate = 0
        self.left.header.set_device(None)
        self.left.input_info.setText("")
        self.bottom.set_device("idle", "Disconnected")
        self.log("Disconnected")
        self._refresh_channels()

    def _acq_state(self, state, text):
        if state == "idle":
            if not self._port:
                self.bottom.set_device("idle", "Disconnected")
            return
        name = self._port or ""
        if state == "connected":
            rate = f" · {self.in_rate:.4g} S/s" if self.in_rate else ""
            self.bottom.set_device(state, f"{name}{rate}")
        elif state == "connecting":
            self.bottom.set_device(state, f"{name} · connecting")
        else:
            self.bottom.set_device(state, f"{name} · reconnecting")
            self.bottom.dev.setToolTip(text)
            if text:
                self.left.input_info.setText(text)

    def _health(self, h):
        r = h["rate"]
        self.in_rate = r
        self._last_health = h
        if not self._port:
            return
        n = len(self.labels or [])
        if h.get("age") is not None:
            self._last_data = time.time() - h["age"]
        if r > 0:
            rt = f"{r:.4g} samples/s" if r >= 1 else f"1 sample every {fmt.duration(1 / r)}"
            txt = f"Receiving {rt} · {n} channel{'s' if n != 1 else ''}"
            state, bar = "connected", f"{self._port} · " + (f"{r:.4g} S/s" if r >= 1 else rt)
        elif h["bytes"] > 0:
            txt = ("Receiving text, but no data lines. Check the baud rate and the data format "
                   "(Board code for this tool).")
            state, bar = "retry", f"{self._port} · no data lines"
        elif self.acq._src is not None:
            txt = "Connected, waiting for data…"
            state, bar = "connecting", f"{self._port} · no data"
        else:
            return
        if self._stalled and self.rec and r > 0:
            self.log(f"Data resumed after {fmt.duration(time.time() - self._stalled_since)}")
            self._stalled = False
        if self._stalled and self.rec:
            state, bar = "retry", f"{self._port} · no data since {time.strftime('%H:%M:%S', time.localtime(self._stalled_since))}"
        self.left.input_info.setText(txt)
        self.bottom.set_device(state, bar)
        d = h.get("dropped", 0)
        if self.rec and d > self._dropped_logged:
            self.log(f"{d - self._dropped_logged} line(s) ignored: different number of values than the "
                     f"recording ({len(self.rec.store.meta['channels'])} channels)")
            self._dropped_logged = d
        if h.get("clock_step"):
            self.log(f"The PC clock was changed by {h['clock_step']:+.0f} s")
        self._update_estimate()

    def _baud_changed(self):
        if self._port and self._port != DEMO and not self.rec:
            try:
                b = int(self.left.baud.currentText())
            except ValueError:
                return
            if b != getattr(self, "_conn_baud", b):
                self.log(f"Baud rate changed to {b}, reconnecting")
                self.connect_device(self._port, self._port_desc)

    def _rec_failed(self, msg):
        if not self.rec:
            return
        self.stop_record("error")
        QMessageBox.critical(self, APP, f"The recording stopped because of an error:\n\n{msg}\n\n"
                                        "The data recorded until now is kept.")

    def _minimap_changed(self, i):
        if self.cur and self.cur.store:
            self.cur.store.meta["minimap"] = i
            self._save_meta()

    def _send(self):
        t = self.left.send_text.text()
        if t:
            self.acq.send(t + "\n")
            self.log(f"> {t}")
            self.left.send_text.clear()

    def _time_mode(self, i):
        self.acq.cfg = self._acq_cfg()
        if self._port and self.acq.nfields:
            self._fields(list(self.acq.labels or []), raw=True)
            if i and self.left.timesrc.currentIndex() == 0:
                QMessageBox.information(self, APP, self._no_clock + "\n\nThe time comes from the PC clock.")

    def _use_pc_clock(self, why):
        self._no_clock = why
        self.log(why + " The time comes from the PC clock.")
        self.left.timesrc.blockSignals(True)
        self.left.timesrc.setCurrentIndex(0)
        self.left.timesrc.blockSignals(False)

    def _time_bad(self):
        """The first field is set as board time, but it does not run like a clock."""
        why = "The first value of the board does not run like a clock, so it is not used as time."
        rec = self.rec
        if rec and (time.monotonic() - self._rec_t0 > 20 or rec.store.meta.get("continued")):
            self.log(why + " This recording continues with the PC clock.")
            return
        if rec:                                     # just started: begin again, now with all channels
            self.stop_record("wrong time source")
            rec.store.delete()
            rec.store = None
        self._use_pc_clock(why)
        self._fields(list(self.acq.labels or []), raw=True)
        if rec:
            self._activate(rec)
            self.start_record()

    # =============================================================== channels
    def _fields(self, labels, raw=True):
        if raw and self._time_src() != "pc":
            if labels and is_measurement(labels[0]):
                self._use_pc_clock(f"The first value of the board is “{labels[0]}”, not a time.")
            elif len(labels) < 2:
                self._use_pc_clock("The board sends only one value per line, so there is no time field.")
            else:
                labels = labels[1:]
        self.labels = labels
        self._refresh_channels()
        self.log("Channels: " + ", ".join(c["name"] for c in self.device_channels()))
        if self.pending_start:
            self.pending_start = False
            self.start_record()

    def _ch_cfg(self, i):
        lab = self.labels[i] if self.labels and i < len(self.labels) else None
        key = lab or f"#{i}"
        base = {"color": T.channel_color(i), "scale": 1.0, "offset": 0.0}
        base.update(default_channel(i, lab))          # may set unit and scale (e.g. a field named mA)
        base.update(self.saved_ch.get(key, {}))
        base["key"] = key
        base["visible"] = key not in self.hidden
        return base

    def _time_src(self):
        """The demo has no clock field: it always uses the PC clock."""
        return "pc" if self._port == DEMO else TIME_MODES[self.left.timesrc.currentIndex()]

    def _power_sources(self, chans):
        vi = ii = None
        pv, pi = self.power_cfg.get("v"), self.power_cfg.get("i")
        for k, c in enumerate(chans):
            if pv is not None and c["key"] == pv:
                vi = k
            if pi is not None and c["key"] == pi:
                ii = k
        if vi is None:
            vi = next((k for k, c in enumerate(chans) if c.get("unit") == "V"), None)
        if ii is None:
            ii = next((k for k, c in enumerate(chans) if c.get("unit") == "A"), None)
        return vi, ii

    def device_channels(self):
        if not self.labels:
            return []
        chans = [self._ch_cfg(i) for i in range(len(self.labels))]
        vi, ii = self._power_sources(chans)
        has_w = any(c.get("unit") == "W" for c in chans)
        if vi is not None and ii is not None and not has_w:       # always recorded, so it can be added any time
            p = {"key": "power", "name": self.power_cfg.get("name", "Power"), "unit": "W",
                 "color": self.power_cfg.get("color", T.channel_color(len(chans))),
                 "visible": "power" not in self.hidden, "derived": True,
                 "sources": [vi, ii]}
            chans.append(p)
        return chans

    def view_channels(self):
        if self.cur and self.cur.store:
            return self.cur.store.meta["channels"]
        return self.device_channels()

    def _acq_cfg(self):
        chans = self.device_channels()
        dev = [c for c in chans if not c.get("derived")]
        pw = next((c["sources"] for c in chans if c.get("derived")), None)
        return {"scale": [c.get("scale", 1.0) for c in dev], "offset": [c.get("offset", 0.0) for c in dev],
                "power": tuple(pw) if pw else None,
                "time": self._time_src(),
                "raw_log": self.left.rawlog.isChecked()}

    def _refresh_channels(self):
        if not self.rec:
            self.acq.cfg = self._acq_cfg()
        dev = self.device_channels()
        chans = self.view_channels()
        self._fill_rows(chans)
        self.plot.has_device = bool(self._port)
        if not (self.cur and self.cur.store):
            self.plot.set_channels([dict(c) for c in dev], None, 0.0)
        self._update_estimate()
        self._fill_peak_channels()

    def _fill_rows(self, chans):
        for r in self.left.set_channels(chans):
            r.removed.connect(lambda i: QTimer.singleShot(0, lambda: self.set_channel_visible(i, False)))
            r.settings.connect(self.channel_settings)

    def set_channel_visible(self, idx, vis):
        self._set_visible({idx: vis})

    def show_all_channels(self):
        self._set_visible({i: True for i in range(len(self.view_channels()))})

    def _set_visible(self, change):
        """change: {channel index: True/False}. Only the plot changes; all channels are always recorded."""
        chans = self.view_channels()
        change = {i: on for i, on in change.items() if i < len(chans) and chans[i].get("visible", True) != on}
        if not change:
            return
        if self.cur and self.cur.store:
            for i, on in change.items():
                chans[i]["visible"] = on
            self._save_meta()
            v, sel = self.plot.view(), self.plot.sel
            self.plot.set_channels(chans, self.cur.store, self.cur.origin())
            self.plot.set_view(*v)
            self.plot.set_selection(sel)
        else:
            for i, on in change.items():
                (self.hidden.discard if on else self.hidden.add)(chans[i]["key"])
            self.plot.set_channels([dict(x) for x in self.device_channels()], None, 0.0)
        if self._last_live is not None and (self.cur is self.rec or not (self.cur and self.cur.store)):
            self.plot.set_live_values(self._last_live)
        self._fill_rows(self.view_channels())
        self._fill_peak_channels()
        self._rebuild_cards()
        self._update_window_stats()

    def trace_menu(self, pos):
        """Drop-down with all traces: a check mark means it is shown."""
        m = QMenu(self)
        chans = self.view_channels()
        for i, c in enumerate(chans):
            on = c.get("visible", True)
            a = m.addAction(trace_icon(c["color"], on), f"{c['name']}  ({c['unit']})" if c.get("unit") else c["name"])
            a.triggered.connect(lambda _=False, k=i, v=not on: self._set_visible({k: v}))
        if not chans:
            m.addAction("No data from a board yet").setEnabled(False)
        m.addSeparator()
        if self._can_add_power():
            m.addAction("Power = V × I…", self.add_power)
        a = m.addAction("Show all traces", self.show_all_channels)
        a.setEnabled(any(not c.get("visible", True) for c in chans))
        m.exec(pos)

    def _can_add_power(self):
        """Two or more channels, but the program does not know which are voltage and current."""
        if self.cur and self.cur.store:
            return False
        chans = self.device_channels()
        return len(chans) >= 2 and not any(c.get("derived") or c.get("unit") == "W" for c in chans)

    def add_power(self):
        dlg = PowerDialog(self, self.device_channels())
        if dlg.exec():
            v, i = dlg.result_keys()
            if v != i:
                self.power_cfg["v"], self.power_cfg["i"] = v, i
                self._store_settings()
                self._refresh_channels()

    def _hint_action(self, key):
        b = self.plot.hint.btn
        pos = b.mapToGlobal(b.rect().bottomLeft())
        if key == "device":
            self.device_menu(pos)
        elif key == "trace":
            self.trace_menu(pos)
        elif key == "start":
            self.start_record()
        elif key == "all":
            self.plot.zoom_all()

    def channel_settings(self, idx):
        chans = self.view_channels()
        if idx >= len(chans):
            return
        info = dict(chans[idx])
        dev = self.device_channels()
        devc = next((c for c in dev if c["key"] == info.get("key")), None)
        calib = (devc.get("scale", 1.0), devc.get("offset", 0.0)) if devc and not devc.get("derived") else None
        psrc = None
        if info.get("derived"):
            plain = [c for c in dev if not c.get("derived")] or \
                    [c for c in chans if not c.get("derived")]
            vi, ii = self._power_sources(plain)
            psrc = ([(c["key"], c["name"]) for c in plain],
                    plain[vi]["key"] if vi is not None else None, plain[ii]["key"] if ii is not None else None)
            if self.cur and self.cur.store:
                psrc = None   # sources are fixed in a recording
        dlg = ChannelDialog(self, info, calib, psrc)
        if not dlg.exec():
            return
        r = dlg.result_info()
        if self.cur and self.cur.store:
            for k in ("name", "unit", "color"):
                chans[idx][k] = r[k]
            self._save_meta()
            self.plot.update_channel(idx, chans[idx])
        if info.get("derived"):
            self.power_cfg.update({"name": r["name"], "color": r["color"]})
            if "power" in r:
                self.power_cfg["v"], self.power_cfg["i"] = r["power"]
        elif info.get("key"):
            d = self.saved_ch.setdefault(info["key"], {})
            d.update({"name": r["name"], "unit": r["unit"], "color": r["color"]})
            if "scale" in r:
                d.update({"scale": r["scale"], "offset": r["offset"]})
        self._store_settings()
        self._refresh_channels()
        self._update_window_stats()
        self._selection(self.plot.sel)
        self._rebuild_cards()

    def lane_menu(self, ch, pos):
        m = QMenu(self)
        m.addAction("Trace settings…", lambda: self.channel_settings(ch))
        ln = next((l for l in self.plot.lanes if l.ch == ch), None)
        if ln:
            m.addAction("Auto range", lambda: self.plot._auto_y(ln))
            a = m.addAction("Lock range")
            a.setCheckable(True)
            a.setChecked(ln.locked)
            a.triggered.connect(lambda on: setattr(ln, "locked", on))
        m.addSeparator()
        m.addAction("Remove trace", lambda: self.set_channel_visible(ch, False))
        m.addAction("Add trace…", lambda: self.trace_menu(pos))
        if self.cur and self.cur.store:
            m.addSeparator()
            m.addAction("Jump to maximum", lambda: self.jump_extreme("max", ch))
            m.addAction("Jump to minimum", lambda: self.jump_extreme("min", ch))
        m.exec(pos)

    def _live_values(self, vals):
        self._last_live = vals
        if self.cur and (self.cur.store is None or self.cur is self.rec):
            self.plot.set_live_values(vals)

    # ============================================================== recording
    def toggle_record(self):
        if self.rec:
            self.stop_record()
        elif self.pending_start:
            self.pending_start = False
            self.left.set_waiting(False)
            self.log("Start cancelled")
        else:
            self.start_record()

    def start_record(self):
        if self.rec:
            return
        if not self._port:
            self.device_menu(self.left.start.mapToGlobal(self.left.start.rect().bottomLeft())
                             if self.left.isVisible() else self.play.mapToGlobal(self.play.rect().bottomLeft()))
            return
        if not self.labels:
            self.pending_start = True
            self.left.set_waiting(True)
            self.log("Start requested, waiting for the first data line")
            return
        self.pending_start = False
        chans = [dict(c) for c in self.device_channels()]
        period = self.left.period()
        layout = "mmm" if period > 0 else "mean"
        if self.cur and self.cur.store is not None:
            if self.cur.store.count == 0:               # an earlier start without any data
                self.cur.store.delete()
                self.cur.store = None
            else:
                todo = self._ask_session(chans, layout)
                if todo is None:
                    return
                if todo == "same":
                    self._begin(self.cur, self.cur.store, chans, period, resume=True)
                    return
        nominal = 1.0 / self.in_rate if self.in_rate > 0 else 0.1
        if period > 0:
            nominal = max(period, nominal) if self.in_rate > 0 else period
        sess = self.cur if (self.cur and self.cur.store is None) else self.new_session()
        try:
            st = Store.create(self.root(), chans, layout, nominal,
                              {"port": self._port, "baud": self.left.baud.currentText(), "period": period})
        except OSError as e:
            QMessageBox.critical(self, APP, f"Cannot create the session folder:\n{e}")
            return
        st.meta["origin"] = time.time()
        st.save_meta()
        self._begin(sess, st, chans, period)

    def _why_not_same(self, chans, layout):
        """Reason why new data cannot be added to the open session, or an empty text."""
        st = self.cur.store
        def shape(cs):
            return [(c.get("unit", ""), bool(c.get("derived")), list(c.get("sources") or [])) for c in cs]
        if shape(st.meta["channels"]) != shape(chans):
            return "Not possible: the board sends other channels than in this recording."
        if st.layout != layout:
            return "Not possible: the sampling rate was changed to or from “every sample”."
        if st.t_end > time.time() + 5:
            return "Not possible: this recording is newer than the PC clock."
        return ""

    def _ask_session(self, chans, layout):
        """'new', 'same' or None (cancelled)."""
        why = self._why_not_same(chans, layout)
        if self.on_start == "new" or self.auto:
            return "new"
        if self.on_start == "same":
            if not why:
                return "same"
            self.log(why.replace("Not possible", "New session") if why else "")
            return "new"
        st = self.cur.store
        dlg = StartDialog(self, self.cur.name, fmt.duration(st.duration()), why)
        if not dlg.exec():
            return None
        if dlg.always.isChecked():
            self._set_on_start(dlg.choice)
        return dlg.choice

    def _set_on_start(self, key):
        self.on_start = key
        self.settings.setValue("on_start", key)
        self.a_onstart[key].setChecked(True)

    def _begin(self, sess, st, chans, period, resume=False):
        """Record into a new store, or (resume) continue after the data that is already there."""
        after = None
        if resume:
            after = st.t_end
            chans = st.meta["channels"]                 # keep names, colours and removed traces
            try:
                st.resume()
            except OSError as e:
                QMessageBox.critical(self, APP, f"Cannot continue this session:\n{e}")
                return
            st.meta["continued"] = st.meta.get("continued", 0) + 1
        sess.store = st
        self.rec = sess
        self.acq.cfg = self._acq_cfg()
        self.acq.start_recording(st, period, after)
        self._rec_t0 = time.monotonic()
        self._rec_limit = self.left.duration()
        self._last_data = time.time()
        self._stalled = False
        self._dropped_logged = 0
        self.plot.recording = True
        self.plot.set_channels(chans, st, sess.origin())
        self.plot.set_markers(st.meta["markers"])
        self.plot.set_measurements(st.meta["measurements"])
        self.plot.set_live(True)
        self.plot.follow()
        self._set_rec_ui(True)
        keep_awake(True)
        self._rebuild_cards()
        self._refresh_channels()
        self._title()
        self.log(f"Recording {'continued' if resume else 'started'}: {fmt.rate(1 / period) if period else 'every sample'}"
                 f"{', for ' + fmt.duration(self._rec_limit) if self._rec_limit else ''} → {st.folder}")

    def stop_record(self, reason=""):
        if not self.rec:
            if self.pending_start:
                self.pending_start = False
                self.left.set_waiting(False)
            return
        st = self.acq.stop_recording()
        sess = self.rec
        self.rec = None
        self.plot.recording = False
        if sess is self.cur:
            self.plot.set_live(False)
        self._set_rec_ui(False)
        keep_awake(False)
        if st:
            self.log(f"Recording stopped{(' (' + reason + ')') if reason else ''}: "
                     f"{st.count:,} samples, {fmt.duration(st.duration())}, {fmt.nbytes(st.disk_size())}")
        if sess is self.cur:
            self.plot.update_minimap()
            self.plot.schedule()
            self._update_window_stats()
        self.bottom.rec.setText("")
        self._refresh_channels()
        self._title()

    def _set_rec_ui(self, on):
        self.left.set_recording(on)
        self._play_style(on)
        self.a_start.setText("Stop" if on else "Start")

    def _on_tick(self):
        if self.rec:
            st = self.rec.store
            el = time.monotonic() - self._rec_t0
            self.bottom.rec.setText(f'<span style="color:{T.REC}">●</span>&nbsp; REC {self._hms(el)}'
                                    f'&nbsp;&nbsp;<span style="color:{T.MUTED}">{fmt.nbytes(st.disk_size())}</span>')
            if self.rec is self.cur and self._new_data:
                # redraw only when the picture can change by about half a pixel (saves CPU on long windows)
                a, b = self.plot.view()
                need = min(2.0, max(0.1, (b - a) / (2 * max(200, self.plot.width()))))
                now = time.monotonic()
                if now - self._last_draw >= need:
                    self._last_draw = now
                    self._new_data = False
                    if self.plot.live:
                        self.plot.follow()
                    else:
                        self.plot.schedule()
            limit = max(10.0, 5 * self.rec.store.dt)
            if not self._stalled and time.time() - self._last_data > limit:
                self._stalled = True
                self._stalled_since = self._last_data
                self.log(f"No data from {self._port} since "
                         f"{time.strftime('%H:%M:%S', time.localtime(self._last_data))}")
            if self._rec_limit and el >= self._rec_limit:
                self.stop_record("time reached")
            elif time.time() - self._last_disk_check > 5:
                self._last_disk_check = time.time()
                try:
                    free = shutil.disk_usage(self.root()).free
                    if free < self.left.diskfull.value() * (1 << 20):
                        self.stop_record("disk full trigger")
                        QMessageBox.warning(self, APP, f"Recording stopped: only {fmt.nbytes(free)} free on the disk "
                                                       f"(trigger {self.left.diskfull.value()} MB).\n\n"
                                                       "The recorded data is kept.")
                except OSError:
                    pass

    def _on_slow(self):
        if self.rec and not self.left.save.isEnabled() and self.cur and self.cur.store and self.cur.store.count:
            self._title()                      # enables Save / Export once there is data
        if self.rec and self.rec is self.cur:
            self.plot.update_minimap()
            self._update_window_stats()
            if self.plot.sel:
                self._selection(self.plot.sel)
            self._rebuild_cards(values_only=True)

    @staticmethod
    def _hms(s):
        s = int(s)
        d, s = divmod(s, 86400)
        h, s = divmod(s, 3600)
        m, s = divmod(s, 60)
        return (f"{d}d " if d else "") + f"{h:02d}:{m:02d}:{s:02d}"

    def _update_estimate(self):
        chans = self.device_channels()
        n = len(chans) or 3
        period = self.left.period()
        rate = 1.0 / period if period else (self.in_rate or 10.0)
        if period and self.in_rate > 0:
            rate = min(rate, self.in_rate)          # nothing more than the board sends is stored
        layout = "mmm" if period else "mean"
        bpr = raw_dtype(n, layout).itemsize + node_dtype(n).itemsize / 15.0
        dur = self.left.duration()
        try:
            free = fmt.nbytes(shutil.disk_usage(self.root()).free)
        except OSError:
            free = "–"
        if dur:
            est = f"Estimated disk space required {fmt.nbytes(rate * dur * bpr)}."
        else:
            est = f"Estimated disk space {fmt.nbytes(rate * 86400 * bpr)} per day."
        if not period and not self.in_rate:
            est = est.replace("Estimated", "Estimated (at 10 samples/s)")
        self.left.estimate.setText(f"{est}<br>Current available space {free}")

    # =============================================================== sessions
    def new_session(self, store=None, name=None):
        self._session_counter += 1
        s = Session(self._session_counter)
        if name:
            s.name = name
        s.store = store
        self.sessions.append(s)
        tabs = self.bottom.tabs
        tabs.blockSignals(True)
        i = tabs.addTab(s.name)
        x = tool_button("ph.x", "Close session", size=11)
        x.setParent(tabs)
        s.tab_button = x          # keep a reference: some Qt versions do not take ownership
        x.setFixedSize(18, 18)
        x.clicked.connect(lambda _=False, ss=s: self.close_session(self.sessions.index(ss))
                          if ss in self.sessions else None)
        tabs.setTabButton(i, tabs.ButtonPosition.RightSide, x)
        tabs.blockSignals(False)
        tabs.setCurrentIndex(i)
        self._activate(s)
        return s

    def _tab_moved(self, a, b):
        self.sessions.insert(b, self.sessions.pop(a))

    def _tab_changed(self, i):
        if 0 <= i < len(self.sessions):
            self._activate(self.sessions[i])

    def _activate(self, s):
        if self.cur is not None:
            self.cur.view = self.plot.view()
            self.cur.sel = self.plot.sel
        self.cur = s
        if s.store:
            self.plot.recording = s is self.rec
            self.plot.set_channels(s.store.meta["channels"], s.store, s.origin())
            self.plot.set_markers(s.store.meta["markers"])
            self.plot.set_measurements(s.store.meta["measurements"])
            if s.view:
                self.plot.set_view(*s.view)
            elif s is self.rec:
                self.plot.set_live(True)
            else:
                self.plot.zoom_all()
            self.plot.set_selection(s.sel)
            self.plot.set_live(s is self.rec and self.plot.live)
        else:
            self.plot.recording = False
            self.plot.set_markers([])
            self.plot.set_measurements([])
            self.plot.set_channels([dict(c) for c in self.device_channels()], None, 0.0)
            self.plot.set_view(0, self.plot.span or 10)
            self.plot.set_selection(None)
        self.dock.notes.edit.blockSignals(True)
        self.dock.notes.edit.setPlainText(s.meta.get("notes", "") if s.meta else "")
        self.dock.notes.edit.setEnabled(s.store is not None)
        self.dock.notes.edit.blockSignals(False)
        self.dock.peaks.tree.clear()
        self.plot.highlight(None, None, None)
        self.plot.set_live_values(self._last_live if (s.store is None or s is self.rec) else None)
        self._refresh_channels()
        self._rebuild_cards()
        self._update_window_stats()
        self._title()

    def close_session(self, i):
        if not (0 <= i < len(self.sessions)):
            return
        s = self.sessions[i]
        if s is self.rec:
            if QMessageBox.question(self, APP, "This session is recording. Stop and close it?") != QMessageBox.Yes:
                return
            self.stop_record()
        if s.unsaved():
            r = QMessageBox.question(self, APP, f"{s.name} has unsaved data. Save it first?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Save and not self.save(session=s):
                return
        if s.store:
            s.store.delete()
        self.sessions.pop(i)
        tabs = self.bottom.tabs
        tabs.blockSignals(True)
        tabs.removeTab(i)
        tabs.blockSignals(False)
        if s is self.cur:
            self.cur = None
        if not self.sessions:
            self.new_session()
        else:
            self._activate(self.sessions[tabs.currentIndex()])

    def _title(self):
        s = self.cur
        has = bool(s and s.store and s.store.count)
        for b in (self.left.save, self.left.export, self.left.shot):
            b.setEnabled(has if b is not self.left.shot else True)
        star = "*" if s and s.unsaved() else ""
        name = s.name if s else ""
        self.setWindowTitle(f"{APP} — {name}{star}")
        tabs = self.bottom.tabs
        for k, ss in enumerate(self.sessions):
            dot = "● " if ss is self.rec else ""
            tabs.setTabText(k, f"{dot}{ss.name}{'*' if ss.unsaved() else ''}")

    # ======================================================= save / open / export
    def _progress(self, title):
        pd = QProgressDialog(title, "Cancel", 0, 1000, self)
        pd.setWindowModality(Qt.WindowModal)
        pd.setMinimumDuration(300)
        pd.setAutoClose(True)

        def cb(frac):
            pd.setValue(int(frac * 1000))
            QApplication.processEvents()
            return not pd.wasCanceled()
        return pd, cb

    def save(self, ask=False, session=None):
        s = session or self.cur
        if not s or not s.store or s.store.count == 0:
            return False
        path = s.store.meta.get("saved_to")
        if ask or not path:
            last = self.settings.value("last_dir", os.path.expanduser("~"))
            name = time.strftime("vip_%Y%m%d_%H%M%S", time.localtime(s.store.t_start or time.time())) + EXT
            path, _ = QFileDialog.getSaveFileName(self, "Save session", os.path.join(last, name),
                                                  f"{APP} session (*{EXT})")
            if not path:
                return False
            if not path.lower().endswith(EXT):
                path += EXT
            self.settings.setValue("last_dir", os.path.dirname(path))
        s.store.meta["notes"] = self.dock.notes.edit.toPlainText() if s is self.cur else s.store.meta.get("notes", "")
        pd, cb = self._progress("Saving…")
        try:
            ok = s.store.save_archive(path, cb)
        except OSError as e:
            pd.close()
            QMessageBox.critical(self, APP, f"Save failed:\n{e}")
            return False
        pd.close()
        if ok:
            s.name = os.path.splitext(os.path.basename(path))[0]
            self._add_recent(path)
            self.log(f"Saved {path}")
        self._title()
        return ok

    def open_file(self, path=None):
        if not path:
            last = self.settings.value("last_dir", os.path.expanduser("~"))
            path, _ = QFileDialog.getOpenFileName(self, "Open session", last, f"{APP} session (*{EXT})")
            if not path:
                return
        self.settings.setValue("last_dir", os.path.dirname(path))
        pd, cb = self._progress("Opening…")
        try:
            st = open_archive(path, self.root(), cb)
        except Exception as e:
            pd.close()
            QMessageBox.critical(self, APP, f"Cannot open the file:\n{e}")
            return
        pd.close()
        if self.cur and self.cur.store is None and self.cur is not self.rec:
            s = self.cur
            s.store = st
            s.name = os.path.splitext(os.path.basename(path))[0]
            self._activate(s)
        else:
            self.new_session(st, os.path.splitext(os.path.basename(path))[0])
        self._add_recent(path)
        self.log(f"Opened {path}")

    def _add_recent(self, path):
        r = [p for p in json.loads(self.settings.value("recent", "[]") or "[]") if p != path]
        r.insert(0, path)
        self.settings.setValue("recent", json.dumps(r[:10]))
        self._fill_recent()

    def _fill_recent(self):
        m = self.recent_menu
        m.clear()
        r = json.loads(self.settings.value("recent", "[]") or "[]")
        for p in r:
            a = m.addAction(p)
            a.triggered.connect(lambda _=False, pp=p: self.open_file(pp))
            a.setEnabled(os.path.exists(p))
        m.setEnabled(bool(r))

    def export(self):
        s = self.cur
        if not s or not s.store or s.store.count == 0:
            return
        chans = s.store.meta["channels"]
        dlg = ExportDialog(self, chans, self.plot.sel is not None,
                           self.settings.value("last_dir", os.path.expanduser("~")))
        if not dlg.exec():
            return
        v = dlg.values()
        o = s.origin()
        if v["range"] == 1:
            a, b = self.plot.view()
            ta, tb = o + a, o + b
        elif v["range"] == 2 and self.plot.sel:
            ta, tb = o + self.plot.sel[0], o + self.plot.sel[1]
        else:
            ta, tb = s.store.t_start, s.store.t_end + 1
        if not v["chans"]:
            return
        self.settings.setValue("last_dir", os.path.dirname(v["path"]))
        pd, cb = self._progress("Exporting…")
        try:
            n = s.store.export_csv(v["path"], ta, tb, v["chans"], v["avg"], cb, v["sep"], v["dec"])
        except OSError as e:
            pd.close()
            QMessageBox.critical(self, APP, f"Export failed:\n{e}")
            return
        pd.close()
        self.log(f"Exported {n:,} rows to {v['path']}")

    def screenshot(self):
        pix = self.center.grab()
        QGuiApplication.clipboard().setPixmap(pix)
        last = self.settings.value("last_dir", os.path.expanduser("~"))
        path, _ = QFileDialog.getSaveFileName(self, "Screenshot (also copied to clipboard)",
                                              os.path.join(last, time.strftime("vip_%Y%m%d_%H%M%S.png")),
                                              "PNG (*.png)")
        if path:
            pix.save(path, "PNG")
            self.log(f"Screenshot saved {path}")

    # ================================================================ recovery
    def check_recovery(self, manual=False):
        open_f = {s.store.folder for s in self.sessions if s.store}
        items = recoverable(self.root(), open_f)
        legacy = os.path.join(tempfile.gettempdir(), "VIPProfiler")
        if os.path.normcase(legacy) != os.path.normcase(self.root()):
            items += recoverable(legacy, open_f)
        if not items:
            if manual:
                QMessageBox.information(self, APP, "No unsaved sessions found.")
            return
        dlg = RecoverDialog(self, items)
        if not dlg.exec():
            return
        for folder in dlg.checked():
            if dlg.action == "delete":
                shutil.rmtree(folder, ignore_errors=True)
                continue
            try:
                st = Store(folder, writable=True)
                st.meta["pid"] = os.getpid()
                st.meta["status"] = "unsaved"
                st.seal()
                st.save_meta()
            except Exception as e:
                self.log(f"Recovery failed for {folder}: {e}")
                continue
            name = "Recovered " + fmt.clock(st.t_start or 0, with_date=True)[5:16]
            if self.cur and self.cur.store is None and self.cur is not self.rec:
                self.cur.store = st
                self.cur.name = name
                self._activate(self.cur)
            else:
                self.new_session(st, name)
            self.log(f"Recovered {folder}")

    # ============================================================ view helpers
    def _span(self, k):
        self.plot.set_span(SPANS[k][1])

    def _lock(self, on):
        self.plot.set_lock_y(on)
        self.a_lock.setChecked(on)

    def _live_toggled(self, on):
        self.a_live.setChecked(on)
        self.plot.set_live(on)

    def _opt_time(self, on):
        self.plot.set_absolute(on)
        self.a_time.setChecked(on)
        self._rebuild_cards()

    def _opt_mini(self, on):
        self.plot.set_minimap_visible(on)
        self.a_mini.setChecked(on)
        self.plot.update_minimap()

    def zoom_selection(self):
        if self.plot.sel:
            a, b = self.plot.sel
            self.plot._user_nav()
            self.plot.set_view(a, b)

    def select_all(self):
        if self.cur and self.cur.store and self.cur.store.count:
            self.plot.set_selection((self.cur.store.t_start - self.cur.origin(),
                                     self.cur.store.t_end - self.cur.origin()))

    def _span_text(self, a, b):
        return f"{self.plot.time_text(a)} → {self.plot.time_text(b)}  ·  {fmt.duration(b - a)}" \
            if self.plot.absolute else fmt.duration(b - a)

    def _update_window_stats(self):
        s = self.cur
        a, b = self.plot.view()
        if not s or not s.store or not s.store.count:
            self.stats.window.clear("No data")
            self.stats.window.span.setText(fmt.duration(b - a))
            return
        o = s.origin()
        st = s.store.stats(o + a, o + b)
        self.stats.window.show_stats(s.store.meta["channels"], st, fmt.duration(b - a))

    def _selection(self, sel):
        s = self.cur
        for k in ("zoom", "clear"):
            self.stats.selection.btns[k].setEnabled(sel is not None)
        if sel is None or not s or not s.store:
            self.stats.selection.clear("Hold Shift and drag to make a selection")
            return
        o = s.origin()
        st = s.store.stats(o + sel[0], o + sel[1])
        self.stats.selection.show_stats(s.store.meta["channels"], st, self._span_text(*sel))

    def jump_extreme(self, kind, ch=None):
        s = self.cur
        if not s or not s.store or not s.store.count:
            return
        o = s.origin()
        if self.plot.sel:
            ta, tb = o + self.plot.sel[0], o + self.plot.sel[1]
        else:
            ta, tb = s.store.t_start, s.store.t_end + 1
        st = s.store.stats(ta, tb)
        if not st:
            return
        if ch is None:
            ch = self.plot.lanes[0].ch if self.plot.lanes else 0
        c = st["channels"][ch]
        t = c["t_max"] if kind == "max" else c["t_min"]
        if t is not None:
            self._goto_point(ch, t - o, c["max"] if kind == "max" else c["min"])

    def _goto_point(self, ch, x, y):
        a, b = self.plot.view()
        span = b - a
        self.plot.center_on(x, span)
        self.plot.highlight(ch, x, y)

    # ======================================================== measurements
    def _next_id(self, prefix, items):
        k = 1
        ids = {m["id"] for m in items}
        while f"{prefix}{k}" in ids:
            k += 1
        return f"{prefix}{k}"

    def add_measurement(self):
        s = self.cur
        if not s or not s.store or not s.store.count:
            return
        a, b = self.plot.sel or self.plot.view()
        meas = s.store.meta["measurements"]
        meas.append({"id": self._next_id("M", meas), "a": a, "b": b})
        self._save_meta()
        self.plot.set_measurements(meas)
        self.dock.show_panel(self.dock.measure)
        self._rebuild_cards()

    def add_markers(self):
        s = self.cur
        if not s or not s.store:
            return
        a, b = self.plot.view()
        mk = s.store.meta["markers"]
        mid = self._next_id("T", mk)
        mk.append({"id": mid, "a": a + (b - a) / 3, "b": a + 2 * (b - a) / 3,
                   "color": T.MARKER_COLORS[(len(mk)) % len(T.MARKER_COLORS)]})
        self._save_meta()
        self.plot.set_markers(mk)
        self.dock.show_panel(self.dock.markers)
        self._rebuild_cards()

    def clear_markers(self):
        if self.cur and self.cur.store:
            self.cur.store.meta["markers"].clear()
            self._save_meta()
            self.plot.set_markers(self.cur.store.meta["markers"])
            self._rebuild_cards()

    def _markers_moved(self):
        self._notes_timer.start()
        self._rebuild_cards(values_only=True, markers_only=True)

    def _rebuild_cards(self, values_only=False, markers_only=False):
        s = self.cur
        mp, kp = self.dock.measure, self.dock.markers
        if not s or not s.store:
            mp.clear_cards()
            kp.clear_cards()
            return
        meta = s.store.meta
        chans = meta["channels"]
        o = s.origin()
        if not markers_only:
            meas = meta["measurements"]
            if not values_only or len(mp.cards) != len(meas):
                mp.clear_cards()
                for m in meas:
                    c = Card(m["id"], T.TEXT, "")
                    c.remove.connect(lambda mm=m: self._remove_item("measurements", mm))
                    c.goto.connect(lambda mm=m: self._goto_range(mm["a"], mm["b"]))
                    c.body.linkActivated.connect(self._card_link)
                    mp.add_card(c)
            for c, m in zip(mp.cards, meas):
                st = s.store.stats(o + m["a"], o + m["b"])
                c.title.setText(f'{self.plot.time_text(m["a"])}  ·  {fmt.duration(m["b"] - m["a"])}')
                c.body.setText(self._meas_html(chans, st))
        mk = meta["markers"]
        if not values_only or len(kp.cards) != len(mk):
            kp.clear_cards()
            for m in mk:
                c = Card(m["id"], m["color"], "")
                c.remove.connect(lambda mm=m: self._remove_item("markers", mm))
                c.goto.connect(lambda mm=m: self._goto_range(min(mm["a"], mm["b"]), max(mm["a"], mm["b"])))
                kp.add_card(c)
        for c, m in zip(kp.cards, mk):
            a, b = m["a"], m["b"]
            c.title.setText(f"Δt  {fmt.duration(b - a)}")
            va, vb = s.store.value_at(o + a), s.store.value_at(o + b)
            rows = [f'<tr><td style="color:{T.MUTED}">{m["id"]}·1</td><td>{self.plot.time_text(a, True)}</td></tr>',
                    f'<tr><td style="color:{T.MUTED}">{m["id"]}·2</td><td>{self.plot.time_text(b, True)}</td></tr>']
            for i, ch in enumerate(chans):
                if not ch.get("visible", True):
                    continue
                u = ch.get("unit", "")
                x1 = float(va[1][i]) if va else None
                x2 = float(vb[1][i]) if vb else None
                d = fmt.si(x2 - x1, u) if (x1 is not None and x2 is not None) else "–"
                rows.append(f'<tr><td><span style="color:{ch["color"]}">●</span> {ch["name"]}</td>'
                            f'<td>{fmt.si(x1, u)} → {fmt.si(x2, u)}'
                            f'&nbsp;&nbsp;<span style="color:{T.MUTED}">Δ {d}</span></td></tr>')
            c.body.setText(f'<table cellspacing="3">{"".join(rows)}</table>')

    def _meas_html(self, chans, st):
        if not st:
            return f'<span style="color:{T.MUTED}">No data in range</span>'
        k = f'style="color:{T.MUTED}"'
        out = ['<table cellspacing="3">']
        for i, ch in enumerate(chans):
            if not ch.get("visible", True):
                continue
            c = st["channels"][i]
            u = ch.get("unit", "")
            mx = link(fmt.si(c["max"], u), f"max:{i}:{c['t_max']}:{c['max']}")
            mn = link(fmt.si(c["min"], u), f"min:{i}:{c['t_min']}:{c['min']}")
            out.append(f'<tr><td colspan="4"><span style="color:{ch["color"]}">●</span> '
                       f'<b>{ch["name"]}</b></td></tr>'
                       f'<tr><td {k}>max</td><td>{mx}&nbsp;&nbsp;</td><td {k}>min</td><td>{mn}</td></tr>'
                       f'<tr><td {k}>mean</td><td>{fmt.si(c["mean"], u)}&nbsp;&nbsp;</td>'
                       f'<td {k}>rms</td><td>{fmt.si(c["rms"], u)}</td></tr>'
                       f'<tr><td {k}>p-p</td><td>{fmt.si(c["pp"], u)}&nbsp;&nbsp;</td>'
                       f'<td {k}>σ</td><td>{fmt.si(c["std"], u)}</td></tr>')
            if u in ("A", "W"):
                out.append(f'<tr><td {k}>total</td><td colspan="3">'
                           f'{fmt.si(c["integral"] / 3600, "Ah" if u == "A" else "Wh")}</td></tr>')
        out.append("</table>")
        return "".join(out)

    def _card_link(self, href):
        kind, ch, t, v = href.split(":")
        if t == "None":
            return
        self._goto_point(int(ch), float(t) - self.cur.origin(), float(v))

    def _remove_item(self, key, item):
        s = self.cur
        if not s or not s.store:
            return
        lst = s.store.meta[key]
        if item in lst:
            lst.remove(item)
        self._save_meta()
        if key == "markers":
            self.plot.set_markers(lst)
        else:
            self.plot.set_measurements(lst)
        self._rebuild_cards()

    def _goto_range(self, a, b):
        pad = (b - a) * 0.15 or 1.0
        self.plot._user_nav()
        self.plot.set_view(a - pad, b + pad)

    # ================================================================ peaks
    def _fill_peak_channels(self):
        cb = self.dock.peaks.channel
        cur = cb.currentText()
        cb.blockSignals(True)
        cb.clear()
        for i, c in enumerate(self.view_channels()):
            cb.addItem(c["name"], i)
        k = cb.findText(cur)
        cb.setCurrentIndex(k if k >= 0 else 0)
        cb.blockSignals(False)

    def find_peaks(self):
        s = self.cur
        p = self.dock.peaks
        p.tree.clear()
        if not s or not s.store or not s.store.count:
            return
        ch = p.channel.currentData()
        if ch is None:
            return
        o = s.origin()
        where = p.where.index()
        if where == 0 and self.plot.sel:
            ta, tb = o + self.plot.sel[0], o + self.plot.sel[1]
        elif where == 1 or (where == 0 and not self.plot.sel):
            a, b = self.plot.view()
            ta, tb = o + a, o + b
        else:
            ta, tb = s.store.t_start, s.store.t_end + 1
        kind = "max" if p.kind.index() == 0 else "min"
        if p.spacing() == "day":
            res = self._daily_extremes(s.store, ch, ta, tb, kind, p.threshold())[:p.count.value()]
        else:
            res = s.store.peaks(ch, ta, tb, p.threshold(), p.spacing(), p.count.value(), kind)
        u = s.store.meta["channels"][ch].get("unit", "")
        from PySide6.QtWidgets import QTreeWidgetItem
        for k, (t, v) in enumerate(res, 1):
            it = QTreeWidgetItem([str(k), self.plot.time_text(t - o, True), fmt.si(v, u)])
            it.setData(0, Qt.UserRole, t - o)
            it.setData(2, Qt.UserRole, v)
            it.setTextAlignment(2, Qt.AlignRight)
            p.tree.addTopLevelItem(it)
        self._peak_ch = ch
        if not res:
            it = QTreeWidgetItem(["", "No peaks found", ""])
            p.tree.addTopLevelItem(it)

    @staticmethod
    def _daily_extremes(store, ch, ta, tb, kind, thr):
        """Highest (or lowest) value of every calendar day, in time order."""
        import datetime as dt
        out = []
        d = dt.datetime.fromtimestamp(max(ta, store.t_start)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = min(tb, store.t_end + 1)
        while d.timestamp() < end:
            nxt = d + dt.timedelta(days=1)
            st = store.stats(max(ta, d.timestamp()), min(end, nxt.timestamp()))
            if st:
                c = st["channels"][ch]
                v, t = (c["max"], c["t_max"]) if kind == "max" else (c["min"], c["t_min"])
                if t is not None and (thr is None or (v >= thr if kind == "max" else v <= thr)):
                    out.append((t, float(v)))
            d = nxt
        return out

    def _peak_picked(self, x, v):
        if x is None:
            return
        self._goto_point(getattr(self, "_peak_ch", 0), x, v)

    # ================================================================== notes
    def _notes_changed(self):
        if self.cur and self.cur.store:
            self.cur.store.meta["notes"] = self.dock.notes.edit.toPlainText()
            self._notes_timer.start()

    def _save_meta(self):
        """Called after every user edit (notes, markers, measurements, channels)."""
        if self.cur and self.cur.store:
            st = self.cur.store
            if st.meta.get("status") == "saved" and not st.meta.get("edited"):
                st.meta["edited"] = True
                self._title()
            st.save_meta()

    # ============================================================ drag and drop
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(EXT) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(EXT):
                self.open_file(u.toLocalFile())

    # ================================================================== close
    def closeEvent(self, e):
        if self.rec:
            if QMessageBox.question(self, APP, "A recording is running. Stop it and exit?") != QMessageBox.Yes:
                e.ignore()
                return
            self.stop_record("program closed")
        unsaved = [s for s in self.sessions if s.unsaved()]
        if unsaved:
            box = QMessageBox(self)
            box.setWindowTitle(APP)
            box.setText(f"{len(unsaved)} session{'s have' if len(unsaved) > 1 else ' has'} unsaved data.")
            keep = box.addButton("Keep for next start", QMessageBox.AcceptRole)
            disc = box.addButton("Discard", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(keep)
            box.exec()
            if box.clickedButton() is None or box.clickedButton() not in (keep, disc):
                e.ignore()
                return
            if box.clickedButton() is disc:
                for s in unsaved:
                    s.store.delete()
                    s.store = None
        for t in (self._tick, self._slow, self._stats_timer, self._notes_timer, self.plot._refresh_timer):
            t.stop()
        self.plot.store = None
        for s in self.sessions:
            if s.store:
                if s.unsaved():
                    s.store.meta["pid"] = 0
                    s.store.meta["status"] = "unsaved"
                    s.store.save_meta()
                    s.store.close()
                else:
                    s.store.delete()
        self.acq.disconnect_source()
        keep_awake(False)
        self._store_settings()
        e.accept()
