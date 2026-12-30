# VIP Profiler

**Website: https://tarek-sh.github.io/vip-profiler/** · Created by [Tarek Sharbo](https://github.com/tarek-sh) · MIT licence

Free Windows program to log **voltage, current and power** from any board on a COM port
(Arduino, STM32, ESP32, any USB-serial device), for minutes, days or months.

![Five days of a solar panel in VIP Profiler (simulated data)](docs/screenshot.png)

*Five days of a solar panel. The data in the pictures is simulated.*

I needed a simple tool for long recordings of solar panels and battery charging, and I could not find a free one
with these options. So I made it, and I share it with everyone who needs the same.

- **Long recordings:** data goes to the disk all the time. A crash or a power cut does not destroy the recording.
- **You choose the sampling rate**, and with it the file size: from every sample down to 1 sample every 10 minutes.
  The minimum and maximum of each average are kept, so short peaks are not lost.
- **See everything:** zoom from one year to one sample, value at the cursor, charge (Ah) and energy (Wh).
- **Any board:** it only has to send lines like `12.34,0.56`. The program contains example code.

The program does not measure by itself: your board and sensor (for example an INA219 or INA226) do the measurement,
and they decide the accuracy.

![Live recording of the built-in demo signal](docs/live.png)

## Start: portable program (no installation, no Python)

1. Download **VIP_Profiler_1.4.1_Portable.zip** from the [Releases](https://github.com/tarek-sh/vip-profiler/releases) page, extract it, and double-click
   **VIP_Profiler_1.4.1_Portable.exe**. Windows 10 or 11, 64-bit.
2. **SELECT DEVICE** → choose the COM port (or *Demo signal* to try it without hardware).
3. Choose the sampling rate and duration, then press **Start** (or Ctrl+R).

A short tour explains the window at the first start. You can see it again with Help → Show tour.

The first start takes a few seconds, because the program unpacks itself.

**If Windows stops the program:** it is not signed with a paid certificate, so Windows does not know the publisher.

- Blue window *"Windows protected your PC"*: click **More info** → **Run anyway**.
- *"Smart App Control blocked an app"*: this has no "run anyway" button. Use the Python version below.
- Company PCs can block all unknown programs. Ask the IT department.

Where the program keeps its files:

| Folder | Content |
|---|---|
| `%LOCALAPPDATA%\VIPProfiler\sessions` | recordings that are not saved yet, log file |
| `%LOCALAPPDATA%\VIPProfiler\run` | the unpacked program, removed when you close it |

To remove everything: delete the `.exe` and the folder `%LOCALAPPDATA%\VIPProfiler`.

## Start: with Python (also works with Smart App Control)

1. Before you extract the source zip: right-click it → Properties → tick **Unblock** → OK. Then extract it.
2. Install Python 3.10 or newer from python.org (tick "Add python.exe to PATH").
3. Double-click **run.bat**. The first start installs the packages (needs internet once).

## Build the portable .exe yourself

Run **build_exe.bat** (needs Python 3.12 and internet once). The result is in `dist`.
The recipe is `packaging/vipprofiler.spec`; the exact package versions are in `packaging/requirements-build.txt`.

## Data from the board

Click **Board code for this tool** in the side panel: it builds an AI prompt for your MCU, IDE and sensors
(copy it into any AI assistant), shows example code, and checks a line from your board.


One line per sample, ending with `\n`, at any baud rate:

| Line | Meaning |
|---|---|
| `18.43,0.512` | numbers separated by comma, semicolon, space or tab |
| `V:18.43,I:0.512` | name:value pairs (Arduino Serial Plotter format) |
| `V,I` | header line with channel names |
| `# text` | comment, shown in the log |

Names starting with V / I / P get the units V / A / W automatically.
Names like `mV`, `I_mA` or `V[mV]` are converted to volts and amperes.
Lines with `nan`, `inf` or a different number of values are ignored and reported in the log.
Unnamed fields: field 1 = Voltage (V), field 2 = Current (A).
Power = V × I is calculated on the PC.
See `examples/arduino_vi/arduino_vi.ino`.

## Features

**The curve**
- The line is the average; the light band behind it is the minimum and maximum.
  Short peaks stay visible at every zoom, and the picture does not change style while the log grows.
- Dots mark the real samples when you zoom in.

**Traces**
- All traces are on at the start: voltage, current, power and every other value the board sends
- Remove a trace with ×. **Add trace** (in the plot or in the side panel) brings it back, also while recording:
  all channels are always recorded, only the picture changes
- If the program does not know which value is voltage and which is current: Add trace → Power = V × I

**Logging**
- Sampling rate slider: every sample, or averaged to 1000/s … 1 sample every 10 min
  (min and max inside each average are kept, so peaks are never lost)
- Sample until stopped (default), or for N seconds / minutes / hours / days
- Estimated disk space and free space, disk-full trigger, root (temp) directory
- Data is written to disk every 50 ms; a crash or power loss keeps everything.
  Unsaved recordings are offered for recovery at the next start.
- Sessions are stored in `%LOCALAPPDATA%\VIPProfiler\sessions` (not in %TEMP%, which Windows may clean)
- Steady time stamps: Windows clock synchronisation cannot create jumps in a long log
- Reconnects by itself if the USB cable is unplugged; clear message when a port is busy or missing
- Warns when the board stops sending ("No data since …") and when lines are ignored
- A disk error stops the recording safely and keeps the data (a failed write can never damage the file)
- Save and export also work while recording
- Energy (Wh) and charge (Ah) are correct for every sampling setting
- Keeps Windows awake while recording
- Start with a finished recording open: continue in the same session or start a new one
  (the choice can be remembered; change it in the menu Capture)
- Live view, lock Y-axis, time window buttons (1 s … 1 day, All)
- Minimap with channel selector; click it to jump
- Side panel and right panel: drag the edge to make them wider or narrower
- Window and selection statistics: average, min, max, peak-to-peak, total charge (Ah) and energy (Wh)
- Save / open sessions (`.vip`), export CSV (all, window or selection, with averaging,
  standard or Excel with comma decimal), screenshot

**Analysis**
- Stacked channel lanes with time ruler, value at cursor, zoom and pan
- Measurements on a range: max and min (click to jump to the exact time), mean, RMS, σ, p-p, Ah, Wh
- Timing marker pairs: Δt and the value of every channel at both markers
- Find peaks: maximum or minimum, threshold, spacing or one per day, list with jump
- Notes saved with the session, several sessions in tabs
- Channel name, unit, colour, scale and offset (calibration)

**Board options** (Advanced configuration)
- Time from the board (first field in ms, s or µs) instead of the PC clock
- Text sent on connect, and a line to send commands to the board
- Show every received line in the log (for firmware debugging)

## Start logging automatically (after a PC restart)

```
VIP_Profiler_1.4.1_Portable.exe --port COM7 --baud 115200 --record
```
Connects, waits for the first data line and records with the last used settings.
Put a shortcut with these arguments in the Windows Startup folder (Win+R, `shell:startup`) and the log
continues after a restart. Recordings from before the restart: File → Recover unsaved sessions.

## Mouse and keys

| | |
|---|---|
| Wheel | zoom time |
| Drag | move in time |
| Shift + drag | select a range |
| Ctrl + wheel | zoom value axis of one channel |
| Double-click | auto value range |
| Right-click | trace menu |
| Click the minimap | jump to that time |
| Drag a panel edge | resize the side panels |
| Ctrl+R | start / stop |
| Home / End | zoom to all / live view |
| M / T | measure selection / add timing markers |
| F12 | screenshot |

## Disk use (3 channels: V, I, P)

| Stored rate | Per day | Per year |
|---|---|---|
| 1 sample / s | 4.7 MB | 1.7 GB |
| 10 samples / s | 47 MB | 17 GB |
| 1 sample / 10 s | 0.5 MB | 170 MB |

## Changes

**1.4.1**
- Name and logo of the author, and the MIT licence (Help → About, Help → Licences, start screen, file details)
- New: Help → Website

**1.4**
- Fixed: scrolling the side panel with the mouse wheel could change settings by accident (for example the time source,
  and then the voltage trace disappeared). The wheel now only scrolls. Wrong settings from 1.3 are repaired once.
- Fixed: a voltage can no longer be used as the clock by mistake
- Fixed: the plot can no longer be moved away from the data
- Fixed: the Enter key in the window "These recordings were not saved" deleted the recordings. Now it opens them,
  and "Delete" asks first
- Fixed: small empty windows could appear for a moment when the trace list changed
- New: Add trace menu, all traces on by default
- New: continue in the same session, or start a new one
- New: short tour at the first start

## Built with

Python · PySide6 (Qt, LGPL) · pyqtgraph (MIT) · pyserial (BSD) · QtAwesome with Phosphor icons (MIT) · NumPy (BSD)

## Tests

`tests/run_all.sh` runs all automatic tests (storage, drawing stability, acquisition, reliability, speed,
automatic start, and the full window with a simulated board). They need Linux because they use pseudo serial
ports. `test_store`, `test_render`, `gui_run`, `gui_long`, `gui_full` and `gui_v14` also run on Windows.

## Licence

VIP Profiler is open source under the [MIT licence](LICENSE). © 2026 Tarek Sharbo. You can use it, change it and share
it, also in a company. Keep the copyright line and the licence text with it. The name and the logo of Tarek Sharbo are
not part of this licence: please do not use them for your own version.

The parts it uses have their own licences. See **Help → Licences** or `vipprofiler/assets/LICENSES.txt`. If you give the program to other people, keep that
file with it (it is inside the `.exe`) and offer this source package too: the LGPL licence of Qt asks for it.

Not affiliated with Nordic Semiconductor, Saleae, Arduino, STMicroelectronics or Espressif. Names are used only to
describe what the program works with.
