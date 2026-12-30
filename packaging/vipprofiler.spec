# PyInstaller recipe for the portable, one-file Windows program.
# Use:  python -m PyInstaller --noconfirm --clean packaging/vipprofiler.spec      (from the main folder)
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(SPECPATH))
sys.path.insert(0, ROOT)
from vipprofiler import AUTHOR, __version__ as VERSION

import qtawesome
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

nums = tuple(([int(x) for x in VERSION.split(".")] + [0, 0, 0])[:4])
exe_name = f"VIP_Profiler_{VERSION}_Portable"
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=nums, prodvers=nums, mask=0x3F, flags=0, OS=0x40004, fileType=1, subtype=0),
    kids=[StringFileInfo([StringTable("040904B0", [
              StringStruct("CompanyName", AUTHOR),
              StringStruct("LegalCopyright", f"Copyright (c) 2026 {AUTHOR}. MIT licence."),
              StringStruct("FileDescription", "VIP Profiler - voltage, current and power logger"),
              StringStruct("ProductName", "VIP Profiler"),
              StringStruct("InternalName", "VIP Profiler"),
              StringStruct("OriginalFilename", exe_name + ".exe"),
              StringStruct("FileVersion", VERSION),
              StringStruct("ProductVersion", VERSION)])]),
          VarFileInfo([VarStruct("Translation", [1033, 1200])])])

fonts = os.path.join(os.path.dirname(qtawesome.__file__), "fonts")
datas = [(os.path.join(ROOT, "vipprofiler", "assets", f), "vipprofiler/assets") for f in ("icon.ico", "LICENSES.txt", "author_logo.png")]
datas += [(os.path.join(fonts, f), "qtawesome/fonts") for f in os.listdir(fonts) if f.startswith("phosphor")]

a = Analysis(
    [os.path.join(ROOT, "launcher.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=["serial.tools.list_ports", "serial.tools.list_ports_windows", "serial.serialwin32"],
    excludes=["tkinter", "sqlite3", "ssl", "_ssl", "_hashlib", "_bz2", "_lzma",
              "matplotlib", "scipy", "IPython", "PIL", "cupy", "numba", "h5py", "OpenGL", "colorcet",
              "PyQt5", "PyQt6", "PySide2", "setuptools", "pkg_resources", "pip",
              "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtSql", "PySide6.QtXml",
              "PySide6.QtTest", "PySide6.QtDBus", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtPrintSupport",
              "pyqtgraph.opengl", "pyqtgraph.examples", "pyqtgraph.jupyter"],
    noarchive=False,
)

# Leave out Qt parts that a plain desktop window does not need, and system files that Windows 10/11 has
DROP = re.compile(r"(opengl32sw|d3dcompiler|Qt6(Network|Pdf|Qml|Quick|VirtualKeyboard|Sql|Xml|DBus|Test)\w*\.dll"
                  r"|plugins[\\/](tls|networkinformation|platforminputcontexts|generic|qmltooling|sqldrivers)[\\/]"
                  r"|plugins[\\/]platforms[\\/]q(direct2d|minimal|offscreen)"
                  r"|plugins[\\/]imageformats[\\/]q(gif|icns|pdf|tga|tiff|wbmp|webp)"
                  r"|[\\/]translations[\\/]|^api-ms-win-|^ucrtbase\.dll"
                  r"|qtawesome[\\/]fonts[\\/](?!phosphor)|pyqtgraph[\\/](colors[\\/]maps|icons[\\/]peegee)[\\/]"
                  r"|direct_url\.json|\.pyi$)", re.I)
a.binaries = [b for b in a.binaries if not DROP.search(b[0])]
a.datas = [d for d in a.datas if not DROP.search(d[0])]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name=exe_name,
    icon=os.path.join(ROOT, "vipprofiler", "assets", "icon.ico"),
    version=version_info,
    console=False,
    upx=False,                       # compressed programs cause more false virus alarms
    # Unpack here and not in %TEMP%: Windows may clean %TEMP% while a log runs for months
    runtime_tmpdir="%LOCALAPPDATA%\\VIPProfiler\\run",
)
