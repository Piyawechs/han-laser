"""HanLaser GUI and standalone build entry point."""
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path


def app_dir() -> Path:
    if globals().get("__compiled__") is not None:
        return Path(os.path.dirname(os.path.abspath(sys.argv[0])))
    return Path(__file__).resolve().parent


def diag(app) -> int:
    from ui.main_window import MainWindow
    import vendor.fits_client  # noqa: F401

    try:
        import dm_reader  # noqa: F401
    except ModuleNotFoundError as exc:
        if exc.name not in {"cv2", "numpy", "zxingcpp"}:
            raise

    with tempfile.TemporaryDirectory() as folder:
        cfg = Path(folder) / "config.json"
        shutil.copy(app_dir() / "config.example.json", cfg)
        win = MainWindow(cfg)
        win.show()
        app.processEvents()
        win.close()
        app.processEvents()

    if sys.platform == "win32" and (sys.stdout is None or "__compiled__" in globals()):
        # A GUI executable may have only the redirected Win32 stdout handle.
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.GetStdHandle.restype = wintypes.HANDLE
        handle = wintypes.HANDLE(kernel.GetStdHandle(-11))
        written = wintypes.DWORD()
        message = b"diag ok\n"
        if kernel.WriteFile(handle, message, len(message), ctypes.byref(written), None):
            return 0
    print("diag ok", flush=True)
    return 0


def main() -> int:
    diagnostic = "--diag" in sys.argv
    if diagnostic:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    from PySide6.QtWidgets import QApplication, QMessageBox
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("han-laser")
    app.setStyle("Fusion")

    if diagnostic:
        return diag(app)

    cfg = Path(sys.argv[1]) if len(sys.argv) > 1 else app_dir() / "config.json"
    if not cfg.exists():
        shutil.copy(app_dir() / "config.example.json", cfg)  # เปิดครั้งแรก

    def excepthook(exc_type, exc, tb):  # pythonw ไม่มี console ให้เห็น error
        QMessageBox.critical(None, "han-laser error", "".join(traceback.format_exception(exc_type, exc, tb)))
    sys.excepthook = excepthook

    try:
        import han_laser
        # FITS_* (URL / user / password) จาก .env ข้างไฟล์ config (ไม่เข้า git)
        han_laser.load_env_file(cfg.resolve().parent / han_laser.ENV_FILE)
        win = MainWindow(cfg)
    except Exception as e:  # config เสีย ฯลฯ
        QMessageBox.critical(None, "han-laser", f"เปิดไม่ได้: {e}\n\nตรวจไฟล์ {cfg}")
        return 1
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
