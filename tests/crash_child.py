"""Child process: records the demo signal until it is killed (simulates a crash / power loss)."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
app = QApplication(sys.argv); app.setStyle("Fusion")
QSettings("VIPProfiler", "VIPProfiler").setValue("root", sys.argv[1])
from vipprofiler.mainwindow import MainWindow
from vipprofiler.acquisition import DEMO
w = MainWindow(); w.show()
w.left.rate.setIndex(0)
w.connect_device(DEMO, "")
e = time.time() + 1.3
while time.time() < e: app.processEvents(); time.sleep(0.01)
w.start_record()
print("recording", flush=True)
while True: app.processEvents(); time.sleep(0.01)
