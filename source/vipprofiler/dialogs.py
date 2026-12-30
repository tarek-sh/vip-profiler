"""Dialogs: channel settings, export, recovery, help."""
import os
import sys
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import AUTHOR, AUTHOR_URL, SOURCE, WEBSITE, __version__ as VERSION
from . import fmt
from . import theme as T
from .store import APP
from .widgets import Segmented, author_logo, icon, muted

UNITS = ["V", "A", "W", "°C", "Ω", "%", "lx", "W/m²", ""]


def _buttons(dlg, ok="OK"):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(ok)
    bb.button(QDialogButtonBox.Ok).setDefault(True)
    bb.button(QDialogButtonBox.Ok).setStyleSheet(f"background: {T.ACCENT}; border-color: {T.ACCENT}; color: white;")
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


class Swatches(QWidget):
    def __init__(self, color):
        super().__init__()
        self.color = color
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.btns = []
        for c in T.CHANNEL_COLORS + ["custom"]:
            b = QPushButton("…" if c == "custom" else "")
            b.setFixedSize(20, 20)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, cc=c: self.pick(cc))
            h.addWidget(b)
            self.btns.append((c, b))
        h.addStretch()
        self._paint()

    def pick(self, c):
        if c == "custom":
            q = QColorDialog.getColor(QColor(self.color), self, "Channel colour")
            if not q.isValid():
                return
            c = q.name()
        self.color = c
        self._paint()

    def _paint(self):
        for c, b in self.btns:
            if c == "custom":
                b.setStyleSheet(f"background: {self.color if self.color not in T.CHANNEL_COLORS else T.BG3};"
                                f" border: 1px solid {T.BORDER}; border-radius: 10px; padding: 0;")
                continue
            sel = c.lower() == self.color.lower()
            b.setStyleSheet(f"background: {c}; border-radius: 10px; padding: 0;"
                            f" border: 2px solid {'#ffffff' if sel else c};")


class ChannelDialog(QDialog):
    def __init__(self, parent, info, calib=None, power_sources=None):
        """info: name/unit/color. calib: (scale, offset) or None. power_sources: (choices, v, i) or None."""
        super().__init__(parent)
        self.setWindowTitle("Channel")
        self.setMinimumWidth(360)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(12)
        f = QFormLayout()
        f.setHorizontalSpacing(14)
        f.setVerticalSpacing(10)
        self.name = QLineEdit(info["name"])
        f.addRow("Name", self.name)
        self.unit = QComboBox()
        self.unit.setEditable(True)
        self.unit.addItems(UNITS)
        self.unit.setCurrentText(info.get("unit", ""))
        f.addRow("Unit", self.unit)
        self.sw = Swatches(info["color"])
        f.addRow("Colour", self.sw)
        self.scale = self.offset = None
        if calib is not None:
            self.scale = QDoubleSpinBox()
            self.scale.setDecimals(6)
            self.scale.setRange(-1e9, 1e9)
            self.scale.setValue(calib[0])
            self.offset = QDoubleSpinBox()
            self.offset.setDecimals(6)
            self.offset.setRange(-1e9, 1e9)
            self.offset.setValue(calib[1])
            f.addRow("Scale", self.scale)
            f.addRow("Offset", self.offset)
            f.addRow("", muted("value = received × scale + offset  (new recordings)"))
        self.vsrc = self.isrc = None
        if power_sources:
            choices, vi, ii = power_sources
            self.vsrc = QComboBox()
            self.isrc = QComboBox()
            for k, n in choices:
                self.vsrc.addItem(n, k)
                self.isrc.addItem(n, k)
            self.vsrc.setCurrentIndex(max(0, self.vsrc.findData(vi)))
            self.isrc.setCurrentIndex(max(0, self.isrc.findData(ii)))
            f.addRow("Voltage", self.vsrc)
            f.addRow("Current", self.isrc)
        v.addLayout(f)
        v.addWidget(_buttons(self))

    def result_info(self):
        out = {"name": self.name.text().strip() or "CH", "unit": self.unit.currentText().strip(),
               "color": self.sw.color}
        if self.scale is not None:
            out["scale"] = self.scale.value()
            out["offset"] = self.offset.value()
        if self.vsrc is not None:
            out["power"] = (self.vsrc.currentData(), self.isrc.currentData())
        return out


class StartDialog(QDialog):
    """Start was pressed and the open session already has a recording."""

    def __init__(self, parent, name, length, why_not=""):
        super().__init__(parent)
        self.setWindowTitle("Start recording")
        self.setMinimumWidth(440)
        self.choice = None
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        t = QLabel(f"“{name}” already has a recording ({length}).")
        t.setStyleSheet(f"font-size: 10.5pt; color: {T.TEXT_HI};")
        t.setWordWrap(True)
        v.addWidget(t)
        v.addSpacing(2)
        self.btns = {}
        for key, head, sub in (
                ("new", "New session", "The old recording stays in its own tab."),
                ("same", "Same session", why_not or "The new data is added after the old data.")):
            b = QPushButton()
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(58)
            b.setStyleSheet(f"QPushButton {{ background: {T.BG3}; border: 1px solid {T.BORDER}; border-radius: 4px; }}"
                            f"QPushButton:hover, QPushButton:focus {{ border-color: {T.ACCENT}; background: {T.BG4}; }}"
                            f"QPushButton:disabled {{ background: {T.BG2}; }}")
            bl = QVBoxLayout(b)
            bl.setContentsMargins(14, 8, 14, 8)
            bl.setSpacing(1)
            off = key == "same" and bool(why_not)
            l1, l2 = QLabel(head), QLabel(sub)
            l1.setStyleSheet(f"font-size: 10.5pt; font-weight: 600; color: {T.DIM if off else T.TEXT_HI};"
                             " background: transparent;")
            l2.setStyleSheet(f"color: {T.MUTED}; font-size: 8.5pt; background: transparent;")
            for l in (l1, l2):
                l.setAttribute(Qt.WA_TransparentForMouseEvents)
                bl.addWidget(l)
            b.setEnabled(not off)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            v.addWidget(b)
            self.btns[key] = b
        self.btns["new"].setDefault(True)
        h = QHBoxLayout()
        self.always = QCheckBox("Always do this, do not ask again")
        self.always.setToolTip("You can change it later in the menu Capture")
        h.addWidget(self.always)
        h.addStretch()
        c = QPushButton("Cancel")
        c.setAutoDefault(False)
        c.clicked.connect(self.reject)
        h.addWidget(c)
        v.addSpacing(4)
        v.addLayout(h)

    def _pick(self, key):
        self.choice = key
        self.accept()


class PowerDialog(QDialog):
    """Which traces are multiplied to get the power."""

    def __init__(self, parent, chans):
        super().__init__(parent)
        self.setWindowTitle("Power trace")
        self.setMinimumWidth(340)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(12)
        v.addWidget(QLabel("Power = voltage × current. Which traces are they?"))
        f = QFormLayout()
        f.setHorizontalSpacing(14)
        self.v, self.i = QComboBox(), QComboBox()
        for c in chans:
            self.v.addItem(c["name"], c["key"])
            self.i.addItem(c["name"], c["key"])
        self.i.setCurrentIndex(min(1, len(chans) - 1))
        f.addRow("Voltage", self.v)
        f.addRow("Current", self.i)
        v.addLayout(f)
        v.addWidget(_buttons(self, "Add"))

    def result_keys(self):
        return self.v.currentData(), self.i.currentData()


class ExportDialog(QDialog):
    AVG = [("No averaging", 0), ("1 s", 1), ("10 s", 10), ("1 min", 60), ("10 min", 600), ("1 h", 3600),
           ("1 day", 86400)]

    def __init__(self, parent, chans, has_sel, default_dir):
        super().__init__(parent)
        self.setWindowTitle("Export CSV")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(12)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        g.addWidget(QLabel("Range"), 0, 0)
        self.range = Segmented(["All", "Window", "Selection"], 2 if has_sel else 0)
        self.range.btns[2].setEnabled(has_sel)
        g.addWidget(self.range, 0, 1)
        g.addWidget(QLabel("Average"), 1, 0)
        self.avg = QComboBox()
        self.avg.addItems([a for a, _ in self.AVG])
        g.addWidget(self.avg, 1, 1)
        g.addWidget(QLabel("Format"), 4, 0)
        self.fmt = QComboBox()
        self.fmt.addItems(["Standard CSV  ( , separator, . decimal )",
                           "Excel, comma decimal  ( ; separator, , decimal )"])
        g.addWidget(self.fmt, 4, 1)
        g.addWidget(QLabel("Channels"), 2, 0, Qt.AlignTop)
        cw = QWidget()
        cv = QVBoxLayout(cw)
        cv.setContentsMargins(0, 0, 0, 0)
        self.checks = []
        for i, c in enumerate(chans):
            cb = QCheckBox(f'{c["name"]}' + (f'  ({c["unit"]})' if c.get("unit") else ""))
            cb.setChecked(True)
            cv.addWidget(cb)
            self.checks.append((i, cb))
        g.addWidget(cw, 2, 1)
        g.addWidget(QLabel("File"), 3, 0)
        h = QHBoxLayout()
        self.path = QLineEdit(os.path.join(default_dir, time.strftime("vip_%Y%m%d_%H%M%S.csv")))
        b = QPushButton("…")
        b.setFixedWidth(30)
        b.setStyleSheet("padding: 0;")
        b.clicked.connect(self._browse)
        h.addWidget(self.path, 1)
        h.addWidget(b)
        g.addLayout(h, 3, 1)
        v.addLayout(g)
        v.addWidget(_buttons(self, "Export"))

    def _browse(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export CSV", self.path.text(), "CSV (*.csv)")
        if p:
            self.path.setText(p)

    def values(self):
        sep, dec = (",", ".") if self.fmt.currentIndex() == 0 else (";", ",")
        return {"range": self.range.index(), "avg": self.AVG[self.avg.currentIndex()][1],
                "chans": [i for i, cb in self.checks if cb.isChecked()], "path": self.path.text(),
                "sep": sep, "dec": dec}


class RecoverDialog(QDialog):
    def __init__(self, parent, items):
        super().__init__(parent)
        self.setWindowTitle("Recover sessions")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        v.addWidget(QLabel("These recordings were not saved when the program closed."))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Started", "Length", "Channels", "Size"])
        self.tree.setRootIsDecorated(False)
        for folder, meta in items:
            ts, te = meta.get("t_start") or 0, meta.get("t_end") or meta.get("t_start") or 0
            size = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)
                       if os.path.isfile(os.path.join(folder, f)))
            it = QTreeWidgetItem([fmt.clock(ts, with_date=True), fmt.duration(te - ts, short=True),
                                  ", ".join(c["name"] for c in meta["channels"]), fmt.nbytes(size)])
            it.setCheckState(0, Qt.Checked)
            it.setData(0, Qt.UserRole, folder)
            self.tree.addTopLevelItem(it)
        for k in range(4):
            self.tree.resizeColumnToContents(k)
        v.addWidget(self.tree)
        h = QHBoxLayout()
        self.delete = QPushButton("Delete checked")
        h.addWidget(self.delete)
        h.addStretch()
        ok = QPushButton("Open checked")
        ok.setStyleSheet(f"background: {T.ACCENT}; border-color: {T.ACCENT}; color: white;")
        ok.clicked.connect(self.accept)
        later = QPushButton("Later")
        later.clicked.connect(self.reject)
        h.addWidget(later)
        h.addWidget(ok)
        v.addLayout(h)
        self.action = None
        self.delete.clicked.connect(self._del)
        self.delete.setAutoDefault(False)           # Enter must never delete
        later.setAutoDefault(False)
        ok.setDefault(True)
        ok.setFocus()

    def _del(self):
        n = len(self.checked())
        if not n:
            return
        if QMessageBox.question(self, "Delete recordings", f"Delete {n} recording{'s' if n > 1 else ''}? "
                                "This cannot be undone.", QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        self.action = "delete"
        self.accept()

    def checked(self):
        out = []
        for k in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(k)
            if it.checkState(0) == Qt.Checked:
                out.append(it.data(0, Qt.UserRole))
        return out


HELP = f"""
<h3 style="color:{T.TEXT_HI}">Data from the board</h3>
<p>Send one line per sample, ending with a new line (<code>\\n</code>):</p>
<table cellspacing="6">
<tr><td><code>18.43,0.512</code></td><td>numbers, separated by comma, semicolon, space or tab</td></tr>
<tr><td><code>V:18.43,I:0.512</code></td><td>name:value pairs (Arduino Serial Plotter format)</td></tr>
<tr><td><code>V,I</code></td><td>header line with channel names</td></tr>
<tr><td><code># text</code></td><td>comment, shown in the log</td></tr>
</table>
<p>Power is calculated on the PC from the voltage and current channels.</p>
<h3 style="color:{T.TEXT_HI}">The curve</h3>
<p>The line is the average. The light band behind it shows the minimum and maximum, so short peaks stay
visible at every zoom. Dots mark the real samples when you zoom in.</p>
<h3 style="color:{T.TEXT_HI}">Mouse</h3>
<table cellspacing="6">
<tr><td>Wheel</td><td>zoom time</td></tr>
<tr><td>Drag</td><td>move in time</td></tr>
<tr><td>Shift + drag</td><td>select a range</td></tr>
<tr><td>Ctrl + wheel</td><td>zoom the value axis of one channel</td></tr>
<tr><td>Double-click</td><td>auto value range</td></tr>
<tr><td>Right-click</td><td>trace options</td></tr>
<tr><td>+ Add trace</td><td>show a removed trace again; its data is always recorded</td></tr>
<tr><td>Click the minimap</td><td>jump to that time</td></tr>
<tr><td>Drag a panel edge</td><td>make the side panels wider or narrower</td></tr>
</table>
<h3 style="color:{T.TEXT_HI}">Keyboard</h3>
<table cellspacing="6">
<tr><td>Ctrl+R</td><td>start / stop</td><td>Home</td><td>zoom to all</td></tr>
<tr><td>Ctrl+S</td><td>save</td><td>End</td><td>live view</td></tr>
<tr><td>Ctrl+O</td><td>open</td><td>+ / −</td><td>zoom in / out</td></tr>
<tr><td>Ctrl+E</td><td>export CSV</td><td>← / →</td><td>move in time</td></tr>
<tr><td>Ctrl+N</td><td>new session</td><td>M</td><td>measure selection</td></tr>
<tr><td>Ctrl+A</td><td>select all</td><td>T</td><td>add timing markers</td></tr>
<tr><td>Esc</td><td>clear selection</td><td>F12</td><td>screenshot</td></tr>
</table>
"""


class HelpDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Help")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 10, 20, 14)
        l = QLabel(HELP)
        l.setTextFormat(Qt.RichText)
        l.setWordWrap(True)
        v.addWidget(l)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)


class AboutDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP}")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 18)
        v.setSpacing(0)

        def line(html, style="", gap=0):
            lab = QLabel(html)
            lab.setTextFormat(Qt.RichText)
            lab.setOpenExternalLinks(True)
            lab.setStyleSheet(style)
            v.addWidget(lab)
            v.addSpacing(gap)
            return lab

        def link(url):
            return f'<a style="color:{T.ACCENT_HI}; text-decoration:none" href="{url}">' \
                   f'{url.split("//")[1].rstrip("/")}</a>'
        line(f"{APP} {VERSION}", f"font-size: 14pt; font-weight: 600; color: {T.TEXT_HI};", 4)
        line("Voltage, current and power logger", f"color: {T.MUTED};", 22)
        line("Created by", f"color: {T.MUTED};", 8)
        self.logo = author_logo(200)
        v.addWidget(self.logo)
        v.addSpacing(8)
        line(link(AUTHOR_URL), "", 20)
        line(f"Website&nbsp;&nbsp;{link(WEBSITE)}", "", 4)
        line(f"Source code&nbsp;&nbsp;{link(SOURCE)}", "", 20)
        line(f"Free and open source, MIT licence. © 2026 {AUTHOR}", "", 4)
        line(f"Python {sys.version.split()[0]}, PySide6, pyqtgraph, pyserial, QtAwesome (Phosphor icons)",
             f"color: {T.MUTED}; font-size: 8.5pt;", 14)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)


class LicensesDialog(QDialog):
    """Licence texts of the open-source parts (they must travel with the program)."""

    def __init__(self, parent):
        super().__init__(parent)
        from PySide6.QtWidgets import QPlainTextEdit
        self.setWindowTitle("Licences")
        self.resize(760, 620)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "LICENSES.txt")
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            text = "LICENSES.txt was not found."
        t = QPlainTextEdit(text)
        t.setReadOnly(True)
        t.setFont(T.mono_font(8.5))
        t.setStyleSheet(f"background: {T.BG1}; border: 1px solid {T.BORDER};")
        v.addWidget(t)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)


# ==========================================================================
MCUS = ["Arduino (Uno, Nano, Mega)", "ESP32", "STM32", "nRF52 / nRF53 / nRF54", "Raspberry Pi Pico (RP2040 / RP2350)",
        "Teensy", "PIC / dsPIC", "AVR (bare metal)", "Raspberry Pi (Linux)", "Other"]
IDES = ["Arduino IDE", "PlatformIO", "STM32CubeIDE (HAL)", "ESP-IDF", "nRF Connect SDK (Zephyr)", "Zephyr",
        "Pico C/C++ SDK", "MicroPython", "CircuitPython", "MPLAB X", "Keil / IAR", "Python", "Other"]
VSENS = ["ADC with a resistor divider", "INA219 (I2C)", "INA226 (I2C)", "INA228 (I2C)", "INA260 (I2C)",
         "ADS1115 (I2C ADC)", "Other"]
ISENS = ["Shunt resistor + amplifier (e.g. INA181) on the ADC", "INA219 (I2C)", "INA226 (I2C)", "INA228 (I2C)",
         "INA260 (I2C)", "ACS712 / ACS723 Hall sensor on the ADC", "Not measured", "Other"]
LINKS = ["USB virtual COM port (CDC ACM, native USB)", "UART through a USB-serial adapter or on-board debugger",
         "Bluetooth SPP (virtual COM port)"]

PROMPT = """Write the firmware code I need so my board streams measurements to a PC logging tool over a serial port.

My setup
- MCU / board: {mcu}
- Framework / IDE: {ide}
- Voltage measurement: {vs}
- Current measurement: {cs}
- Connection to the PC: {link}
- Baud rate: {baud} (not used for native USB CDC)
- Sample rate: {rate} samples per second{extra}

Output format required by the PC tool (follow it exactly)
- One ASCII text line per sample, ending with "\\n" (a "\\r" before it is fine).
- Format: V:<volts>,I:<amperes>   for example: V:18.432,I:0.5123
- Base SI units only: volts and amperes, not mV or mA. Dot as decimal sign. No spaces needed.
- 3 decimals for V, 4 to 6 decimals for I. Do not send power; the tool calculates P = V x I.
- More channels are allowed in the same line as name:value pairs, e.g. V:18.432,I:0.5123,T:25.1
  (names start with a letter; the same names and number of values in every line).
- Any other text (boot or debug messages) must start with "#" so the tool ignores it.
- Send at a steady rate with a hardware timer or a non-blocking scheduler, not a long blocking delay.
- Never let the measurement stop because the PC is not connected or reads slowly:
  if the transmit buffer is full, drop the line.
- Average several ADC or sensor readings per sample (oversampling) to reduce noise.
- Optional: accept the command "RATE <n>\\n" from the PC to change the sample rate.
- For native USB: start sending when the PC opens the port, never block waiting for DTR.
- If printf has no float support on my toolchain, format the numbers without floats
  (or tell me which linker option enables it).

Please give me
1. The complete code to add, with file names for my framework, including the ADC / sensor setup
   and the calibration constants I must edit (divider resistors, shunt value, gain, offset).
2. The settings to enable in my IDE or project configuration, if any (pins, peripherals, clocks, Kconfig, menuconfig, CubeMX).
3. How to check the output in a serial terminal before I use the logging tool.
"""

C_EXAMPLE = r"""/* Send one sample. Call it at a fixed rate, e.g. when a timer flag is set. */
#include <stdio.h>

void send_sample(float volts, float amps)
{
    char line[48];
    int n = snprintf(line, sizeof line, "V:%.3f,I:%.4f
", volts, amps);
    if (n > 0)
        uart_write(line, n);   /* your UART or USB CDC transmit function */
}

/* No float printf (e.g. newlib-nano): send millivolt and microamp as integers,
   then set Scale = 0.001 for V and 0.000001 for I in the channel settings. */
void send_sample_int(int32_t mv, int32_t ua)
{
    char line[48];
    int n = snprintf(line, sizeof line, "V:%ld,I:%ld
", (long)mv, (long)ua);
    if (n > 0)
        uart_write(line, n);
}

/* Arduino */
Serial.print("V:"); Serial.print(volts, 3);
Serial.print(",I:"); Serial.println(amps, 4);

/* MicroPython / CircuitPython */
print("V:{:.3f},I:{:.4f}".format(volts, amps))

/* Debug text: start the line with # */
printf("# sensor ready
");
"""


class FirmwareDialog(QDialog):
    """How to make any board talk to the tool: AI prompt, example code, line checker."""

    def __init__(self, parent, baud="115200"):
        super().__init__(parent)
        from PySide6.QtWidgets import QPlainTextEdit, QSpinBox, QTabWidget
        self.setWindowTitle("Board code for this tool")
        self.resize(760, 680)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(10)
        top = QLabel(
            f'<span style="color:{T.TEXT_HI}">Send one text line per sample:</span>&nbsp;&nbsp;'
            f'<code style="color:{T.ACCENT_HI}">V:18.432,I:0.5123\\n</code>'
            f'&nbsp;&nbsp;<span style="color:{T.MUTED}">volts and amperes · lines starting with # are ignored</span>')
        top.setTextFormat(Qt.RichText)
        v.addWidget(top)
        tabs = QTabWidget()
        tabs.setStyleSheet(f"QTabWidget::pane {{ border: 1px solid {T.BORDER}; top: -1px; }}"
                           f"QTabBar::tab {{ padding: 6px 14px; border: 1px solid transparent; }}"
                           f"QTabBar::tab:selected {{ border-color: {T.BORDER}; border-bottom-color: {T.BG1}; }}")
        v.addWidget(tabs, 1)

        # ---- AI prompt
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(12, 12, 12, 12)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)

        def combo(items):
            c = QComboBox()
            c.setEditable(True)
            c.addItems(items)
            c.currentTextChanged.connect(self._update)
            return c
        self.mcu = combo(MCUS)
        self.ide = combo(IDES)
        self.vs = combo(VSENS)
        self.cs = combo(ISENS)
        self.link = combo(LINKS)
        self.rate = QSpinBox()
        self.rate.setRange(1, 1000)
        self.rate.setValue(10)
        self.rate.valueChanged.connect(self._update)
        self.baud = QLineEdit(baud)
        self.baud.textChanged.connect(self._update)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("optional: pins, voltage range, other channels, board name…")
        self.extra.textChanged.connect(self._update)
        rows = [("MCU / board", self.mcu), ("Framework / IDE", self.ide), ("Voltage", self.vs),
                ("Current", self.cs), ("Connection", self.link)]
        for k, (t, wd) in enumerate(rows):
            g.addWidget(QLabel(t), k, 0)
            g.addWidget(wd, k, 1, 1, 3)
        g.addWidget(QLabel("Samples / s"), 5, 0)
        g.addWidget(self.rate, 5, 1)
        g.addWidget(QLabel("Baud"), 5, 2, Qt.AlignRight)
        g.addWidget(self.baud, 5, 3)
        g.addWidget(QLabel("Details"), 6, 0)
        g.addWidget(self.extra, 6, 1, 1, 3)
        self.prompt = QPlainTextEdit()
        self.prompt.setReadOnly(True)
        self.prompt.setFont(T.mono_font(8.5))
        self.prompt.setStyleSheet(f"background: {T.BG1}; border: 1px solid {T.BORDER};")
        g.addWidget(self.prompt, 7, 0, 1, 4)
        g.setRowStretch(7, 1)
        h = QHBoxLayout()
        h.addWidget(muted("Paste the prompt into any AI assistant, then add the code it writes to your project."))
        h.addStretch()
        self.copy_p = QPushButton("  Copy prompt")
        self.copy_p.setIcon(icon("ph.copy", "#ffffff"))
        self.copy_p.setStyleSheet(f"background: {T.ACCENT}; border-color: {T.ACCENT}; color: white;")
        self.copy_p.clicked.connect(lambda: self._copy(self.prompt.toPlainText(), self.copy_p, "  Copy prompt"))
        h.addWidget(self.copy_p)
        g.addLayout(h, 8, 0, 1, 4)
        tabs.addTab(w, "AI prompt")

        # ---- example code
        w = QWidget()
        vv = QVBoxLayout(w)
        vv.setContentsMargins(12, 12, 12, 12)
        code = QPlainTextEdit(C_EXAMPLE)
        code.setReadOnly(True)
        code.setFont(T.mono_font(9))
        code.setStyleSheet(f"background: {T.BG1}; border: 1px solid {T.BORDER};")
        vv.addWidget(code, 1)
        h = QHBoxLayout()
        h.addStretch()
        cc = QPushButton("  Copy code")
        cc.setIcon(icon("ph.copy", T.TEXT))
        cc.clicked.connect(lambda: self._copy(C_EXAMPLE, cc, "  Copy code"))
        h.addWidget(cc)
        vv.addLayout(h)
        tabs.addTab(w, "Example code")

        # ---- check a line
        w = QWidget()
        vv = QVBoxLayout(w)
        vv.setContentsMargins(12, 12, 12, 12)
        vv.setSpacing(10)
        vv.addWidget(QLabel("Paste one line from your board's serial output:"))
        self.line = QLineEdit()
        self.line.setFont(T.mono_font(9.5))
        self.line.setPlaceholderText("V:18.432,I:0.5123")
        self.line.textChanged.connect(self._check)
        vv.addWidget(self.line)
        self.result = QLabel()
        self.result.setTextFormat(Qt.RichText)
        self.result.setWordWrap(True)
        self.result.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        vv.addWidget(self.result, 1)
        tabs.addTab(w, "Check a line")

        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)
        self._update()

    def _update(self, *_):
        extra = self.extra.text().strip()
        txt = PROMPT.format(mcu=self.mcu.currentText(), ide=self.ide.currentText(), vs=self.vs.currentText(),
                            cs=self.cs.currentText(), link=self.link.currentText(), baud=self.baud.text(),
                            rate=self.rate.value(), extra=f"\n- Details: {extra}" if extra else "")
        self.prompt.setPlainText(txt)

    def _copy(self, text, btn, label):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtCore import QTimer
        QGuiApplication.clipboard().setText(text)
        btn.setText("  Copied")
        QTimer.singleShot(1500, lambda: btn.setText(label))

    def _check(self, text):
        from .acquisition import default_channel, parse_line
        p = parse_line(text)
        ok, bad = T.ACCENT_HI, "#f29b38"
        if not text.strip():
            self.result.setText("")
            return
        if p is None or p[0] == "text":
            hint = "This line is ignored (comment)." if text.strip()[:1] in "#/;!" else \
                "Not a data line. Use numbers or name:value pairs, separated by commas."
            self.result.setText(f'<span style="color:{bad}">✗ {hint}</span>')
            return
        if p[0] == "names":
            self.result.setText(f'<span style="color:{ok}">✓ Header line.</span> Channel names: '
                                f'{", ".join(p[1])}. Numbers in the next lines will use these names.')
            return
        labels, vals = p[1], p[2]
        rows = []
        units = []
        for i, val in enumerate(vals):
            ch = default_channel(i, labels[i] if labels else None)
            units.append(ch["unit"])
            val = val * ch.get("scale", 1.0)
            rows.append(f'<tr><td style="color:{T.MUTED}">{i}</td><td><b>{ch["name"]}</b></td>'
                        f'<td align="right">{fmt.si(val, ch["unit"])}</td>'
                        f'<td style="color:{T.MUTED}">{ch["unit"] or "no unit"}</td></tr>')
        power = "V" in units and "A" in units
        note = " Power will be calculated." if power else ""
        self.result.setText(f'<span style="color:{ok}">✓ {len(vals)} channel{"s" if len(vals) != 1 else ""}.'
                            f'</span>{note}<br><br><table cellspacing="8">{"".join(rows)}</table>'
                            f'<br><span style="color:{T.MUTED}">Names, units and scale can be changed later '
                            f'in the channel settings.</span>')
