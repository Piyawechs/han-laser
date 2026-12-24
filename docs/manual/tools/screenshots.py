"""Take annotated screenshots of the han-laser UI with DEMO data only (offscreen Qt).

    QT_QPA_PLATFORM=offscreen python docs/manual/tools/screenshots.py docs/manual/img

Uses a throw-away config in a temp folder and a fake FITS client: no real FITS values appear in the images.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QThreadPool, QRect
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMessageBox

import han_laser as hl
from ui.main_window import MainWindow
from test_ui_smoke import FakeFits as _Fake


class FakeFits(_Fake):
    """Demo FITS: fake part numbers / workorders only."""

    def query_table(self, model, operation, serial, parameters, fsp):
        reply = self.R(True, "")
        reply.rows = [{"part_no": "PN-DEMO-1"}, {"part_no": "PN-DEMO-2"}]
        return reply

    def query(self, model, operation, serial, parameters, fsp):
        return self.R(True, "parameter:" + ("WO-DEMO-001,WO-DEMO-002" if serial == "PN-DEMO-1" else "WO-DEMO-003"))

RED = QColor(214, 40, 40)


def settle(app):
    for _ in range(3):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def mark(pix, items, root):
    """items: [(n, widget)] -> red box + numbered circle on the pixmap."""
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont("DejaVu Sans", 10, QFont.Bold)
    p.setFont(f)
    for n, w in items:
        tl = w.mapTo(root, QPoint(0, 0))
        r = QRect(tl, w.size()).adjusted(-3, -3, 3, 3)
        p.setPen(QPen(RED, 3))
        p.setBrush(QColor(0, 0, 0, 0))
        p.drawRoundedRect(r, 6, 6)
        cx, cy = max(12, r.left()), max(12, r.top())
        p.setPen(QPen(QColor("white"), 2))
        p.setBrush(RED)
        p.drawEllipse(QPoint(cx, cy), 12, 12)
        p.setPen(QColor("white"))
        p.drawText(QRect(cx - 12, cy - 12, 24, 24), 0x84, str(n))  # AlignCenter
    p.end()


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    d = Path(tempfile.gettempdir()) / "han-laser-demo"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    raw = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
    for pid, p in raw["products"].items():
        p["template"] = f"{pid}.hs"
        p["serial_txt"] = f"serial/serial_{pid}.txt"
        p["image"] = f"images/{pid}.png"
    raw["fits"].update(enabled=True, model="DEMO-MODEL", operation="DEMO-OP", query_operation="-",
                       pn_query="demo_parts", wo_query="demo_orders",
                       parameters=[["SERIAL", "serial"], ["WORKORDER", "workorder"], ["WO_PN", "wo_pn"],
                                   ["IQR", "iqr"], ["RESULT", "result"], ["FAILURE_CODE", "failure_code"]])
    raw["engineer_password"] = hl.hash_password("demo-only-1234")
    raw["operators"] = ["EN001", "EN002", "EN003"]
    raw["shifts"] = ["A", "B", "C"]
    raw["iqr_codes"] = ["IQR-DEMO-01", "IQR-DEMO-02"]
    (d / "config.json").write_text(json.dumps(raw), encoding="utf-8")
    shutil.copytree(ROOT / "images", d / "images")

    for p in (mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
              mock.patch.object(QMessageBox, "information")):
        p.start()
    win = MainWindow(d / "config.json")
    fake = FakeFits()
    win.fits_factory = mock.Mock(return_value=fake)
    win.fits_lists.reload()
    settle(app)
    for tab in (win.gen_tab, win.verify_tab):
        tab.part_no.setCurrentText("PN-DEMO-1")
    settle(app)
    win.resize(1240, 720)
    win.statusBar().clearMessage()
    win.show()
    app.processEvents()
    v, g = win.verify_tab, win.gen_tab

    def shot(name, items=()):
        settle(app)
        pix = win.grab()
        if items:
            mark(pix, items, win)
        pix.save(str(out / f"{name}.png"))
        print("saved", name)

    # ---- Verify (ยังไม่เลือกอะไร)
    v.reload()
    shot("01_verify_empty", [(1, v.mode), (2, v.en), (3, v.shift), (4, v.part_no), (5, v.workorder), (6, v.iqr)])

    # ---- Generate
    g.lot.setCurrentIndex(1)
    win.tabs.setCurrentIndex(1)
    settle(app)
    shot("02_generate_empty", [(1, g.product), (2, g.part_no), (3, g.lot), (4, g.count), (5, g.gen_btn), (6, g.launch_btn)])
    g.count.setValue(5)
    g.do_generate()
    settle(app)
    shot("03_generate_done", [(1, g.result)])

    # ---- Verify หลัง generate
    win.tabs.setCurrentIndex(0)
    v.reload()
    v.en.setCurrentIndex(v.en.findData("EN001"))
    v.shift.setCurrentIndex(v.shift.findData("A"))
    v.workorder.setCurrentIndex(v.workorder.findData(g.lot.currentData()))
    v.iqr.setCurrentIndex(v.iqr.findData("IQR-DEMO-01"))
    pid = g.current().id
    first = win.app.abspath(win.app.product(pid).serial_txt).read_text(encoding="utf-8").splitlines()
    print("product", pid, "serials", len(first))
    v.scan.setText(first[0]); v.do_verify(); settle(app)
    shot("04_verify_pass", [(1, v.scan), (2, v.result_box), (3, v.stat_wo), (4, v.table)])
    v.scan.setText(first[0]); v.do_verify(); settle(app)
    shot("05_verify_fail_duplicate", [(1, v.result_box)])
    v.scan.setText("385383XXX265300009"); v.do_verify(); settle(app)
    shot("06_verify_fail_notfound", [(1, v.result_box)])

    # ---- FITS ล้ม -> ปุ่มส่งซ้ำ
    fake.handshake_ok = False
    v.scan.setText(first[1]); v.do_verify(); settle(app)
    shot("07_verify_fits_fail", [(1, v.result_box), (2, v.retry_btn)])
    fake.handshake_ok = True

    # ---- History
    win.tabs.setCurrentIndex(2)
    shot("08_history", [(1, win.hist_tab.product), (2, win.hist_tab.lot), (3, win.hist_tab.table)])

    # ---- Settings (ล็อก)
    win.tabs.setCurrentIndex(3)
    from PySide6.QtWidgets import QPushButton
    shot("09_settings_locked", [(1, win.lock_page.findChildren(QPushButton)[0])])

    # ---- Engineer mode
    win.settings_tab.reload()
    win.settings_stack.setCurrentIndex(1)
    win.tabs.setTabText(win.tabs.indexOf(win.settings_stack), "Settings (Engineer)")
    win.mode_lbl.setText("<b style='color:#b45309'>Engineer mode</b>")
    win.lock_btn.show()
    st = win.settings_tab
    shot("10_settings_products", [(1, st.name), (2, st.aaa), (3, st.fmt), (4, st.template), (5, st.txt),
                                  (6, st.launch_mode), (7, st.image_path)])
    inner = st.findChildren(type(win.tabs))[0]
    inner.setCurrentIndex(1)
    win.resize(1240, 1080)
    app.processEvents()
    shot("11_settings_general", [(1, st.operators), (2, st.fits_enabled), (3, st.fits_model), (4, st.fits_params),
                                 (5, st.pn_query)])
    from PySide6.QtWidgets import QScrollArea
    sa = st.findChildren(QScrollArea)[0]
    sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
    shot("13_settings_camera", [(1, st.cam_device), (2, st.cam_view_btn), (3, st.cam_regex), (4, st.fits_env)])

    win.resize(1240, 720)
    # ---- Verify โหมด Engineer (TEST)
    win.tabs.setCurrentIndex(0)
    v.mode.setCurrentIndex(1)
    settle(app)
    v.scan.setText(first[2]); v.do_verify(); settle(app)
    shot("12_verify_test_mode", [(1, v.banner), (2, v.mode), (3, v.result_box)])
    print("done")


if __name__ == "__main__":
    main(sys.argv[1])
