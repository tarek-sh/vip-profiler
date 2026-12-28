"""Program start. Nothing may fail silently: the Windows program has no console."""
import os
import sys
import time

APP_TITLE = "VIP Profiler"


def data_dir():
    """Per-user folder for logs and (portable .exe) the unpacked program files."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "VIPProfiler")


def message_box(text):
    """Plain Windows message, works even when Qt could not start."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, 0x10)
            return
        except Exception:
            pass
    if sys.stderr:
        sys.stderr.write(text + "\n")


def write_error(text):
    """Append to errors.log. Returns its path, or None."""
    try:
        os.makedirs(data_dir(), exist_ok=True)
        path = os.path.join(data_dir(), "errors.log")
        with open(path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + text + "\n")
        return path
    except OSError:
        return None


def clean_unpack_folder():
    """The one-file .exe unpacks itself to %LOCALAPPDATA%\\VIPProfiler\\run and removes that copy on exit.
    After a crash or power loss the copy stays behind: remove old copies that no program uses."""
    here = getattr(sys, "_MEIPASS", None)
    if not here:
        return
    import shutil
    root = os.path.dirname(here)
    if os.path.basename(root).lower() != "run":
        return
    for name in os.listdir(root):
        path = os.path.join(root, name)
        try:
            if name.endswith("_old"):
                shutil.rmtree(path, ignore_errors=True)
                continue
            if not name.startswith("_MEI") or os.path.normcase(path) == os.path.normcase(here):
                continue
            if time.time() - os.path.getmtime(path) < 600:
                continue                          # may be another copy that is just starting
            os.rename(path, path + "_old")        # Windows refuses this while a program uses the folder
            shutil.rmtree(path + "_old", ignore_errors=True)
        except OSError:
            pass


def parse_args(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="vipprofiler", description=APP_TITLE, exit_on_error=False, add_help=False)
    ap.add_argument("file", nargs="?", help="session file (.vip) to open")
    ap.add_argument("--port", help="connect to this port at start, e.g. COM7")
    ap.add_argument("--baud", type=int, help="baud rate for --port")
    ap.add_argument("--record", action="store_true",
                    help="start recording at once (with --port, or the last used port)")
    try:
        return ap.parse_known_args(argv)[0]
    except (argparse.ArgumentError, SystemExit) as e:
        message_box(f"Wrong start option: {e}\n\nExample:  --port COM7 --baud 115200 --record")
        return ap.parse_known_args([])[0]


def run():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VIPProfiler.App")
        except Exception:
            pass
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from . import theme
    from .mainwindow import MainWindow
    from .widgets import icon

    args = parse_args(sys.argv[1:])
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName("VIPProfiler")
    app.setStyle("Fusion")
    theme.apply_palette(app)
    ico = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icon.ico")
    app.setWindowIcon(QIcon(ico) if os.path.exists(ico) else icon("ph.lightning-fill", theme.ACCENT))
    w = MainWindow(auto=args.record)

    def on_error(etype, value, tb):
        """Keep running after an unexpected error; write it to the log."""
        import traceback
        text = "".join(traceback.format_exception(etype, value, tb))
        if sys.stderr:
            sys.stderr.write(text)
        write_error(text)
        try:
            w.log("Unexpected error: " + text.strip().splitlines()[-1])
        except Exception:
            pass
    sys.excepthook = on_error
    w.show()
    if args.file and os.path.isfile(args.file):
        w.open_file(args.file)
    port = args.port or (w.settings.value("port", "") if args.record else "")
    if port:
        if args.baud:
            w.left.baud.setCurrentText(str(args.baud))
        w.connect_device(port, "")
        if args.record:
            w.log("Automatic start (--record)")
            w.start_record()          # waits for the first data line, then records
    import threading
    threading.Thread(target=clean_unpack_folder, daemon=True).start()
    return app.exec()


def main():
    try:
        code = run()
    except Exception:
        import traceback
        text = traceback.format_exc()
        path = write_error(text)
        message_box(f"{APP_TITLE} could not start.\n\n{text.strip().splitlines()[-1]}"
                    + (f"\n\nDetails: {path}" if path else ""))
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
