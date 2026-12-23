from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QTabWidget, QVBoxLayout, QWidget,
)

import han_laser as hl
from ui.common import ArabicSpinBox, ImageLabel, error, rel_or_abs


def pairs_of(edit: QPlainTextEdit, what: str) -> list[tuple[str, str]]:
    """บรรทัดแบบ 'ซ้าย = ขวา' (ขวาไม่มีได้) ตัดบรรทัดว่าง/ซ้ำ"""
    out, seen = [], set()
    for line in edit.toPlainText().splitlines():
        if not line.strip():
            continue
        left, _, right = line.partition("=")
        left, right = left.strip(), right.strip()
        if not left:
            raise ValueError(f"{what}: บรรทัด '{line}' ไม่มีชื่อด้านซ้ายของ =")
        if left not in seen:
            seen.add(left)
            out.append((left, right))
    return out


def lines_of(edit: QPlainTextEdit) -> list[str]:
    """แยกบรรทัด ตัดช่องว่าง ตัดบรรทัดว่างและรายการซ้ำ (คงลำดับเดิม)"""
    out = []
    for line in edit.toPlainText().splitlines():
        s = line.strip()
        if s and s not in out:
            out.append(s)
    return out


class PathEdit(QWidget):
    """ช่อง path + ปุ่ม Browse"""

    def __init__(self, base_dir, filt: str, save: bool = False):
        super().__init__()
        self.base_dir, self.filt, self.save = base_dir, filt, save
        self.edit = QLineEdit()
        btn = QPushButton("Browse…")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)
        btn.clicked.connect(self.browse)

    def browse(self) -> None:
        base = self.base_dir()
        start = str(base / self.edit.text()) if self.edit.text() else str(base)
        fn = (QFileDialog.getSaveFileName if self.save else QFileDialog.getOpenFileName)(
            self, "เลือกไฟล์", start, self.filt)[0]
        if fn:
            self.edit.setText(rel_or_abs(fn, base))

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, t: str) -> None:
        self.edit.setText(t)


class SettingsTab(QWidget):
    saved = Signal(object)  # AppConfig ใหม่
    change_password_requested = Signal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.work: hl.AppConfig | None = None   # สำเนาที่กำลังแก้ ยังไม่ save
        self.cur_id: str | None = None

        # ---- รายการ product
        self.list = QListWidget()
        add = QPushButton("+ เพิ่ม product")
        remove = QPushButton("ลบ")
        lbox = QVBoxLayout()
        lbox.addWidget(QLabel("Products"))
        lbox.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        lbox.addLayout(row)
        left = QWidget()
        left.setLayout(lbox)
        left.setFixedWidth(220)

        # ---- ฟอร์ม product
        base = lambda: self.win.config_path.resolve().parent  # noqa: E731
        self.id_lbl = QLabel()
        self.name = QLineEdit()
        self.aaa = QLineEdit()
        self.fff = QLineEdit()
        self.ppp = QLineEdit()
        self.fmt = QLineEdit()
        self.fmt.setToolTip(
            "{aaa}{fff}{ppp}{yy}{ww}{seq:05d}\n"
            "{aaa} {fff} {ppp} = รหัส 3 ช่องด้านบน\n"
            "{yy} ปี ISO และ {ww} สัปดาห์ ISO อย่างละ 2 หลัก (วันที่แบบอื่นใช้ {date:%y%m})\n"
            "สร้าง product แยกต่อ P/N และตั้ง never เพื่อนับ Part ID ต่อเนื่อง 00001–99999"
        )
        self.reset = QComboBox()
        self.reset.addItems(list(hl.PERIOD_FORMATS))
        self.seq_start = ArabicSpinBox()
        self.seq_start.setRange(0, 10**9)
        self.seq_max = ArabicSpinBox()
        self.seq_max.setRange(1, 10**9)
        self.example = QLabel()
        self.template = PathEdit(base, "Han's template (*.hs);;All files (*)")
        self.txt = PathEdit(base, "Text (*.txt)", save=True)
        self.exe = PathEdit(base, "Program (*.exe);;All files (*)")
        self.launch_mode = QComboBox()
        self.launch_mode.addItem("ผ่าน Explorer (เหมือน Win+R)", "explorer")
        self.launch_mode.addItem("เปิด HLM.exe ตรง ๆ", "direct")
        self.exe.edit.setPlaceholderText("ว่าง = เปิด .hs ด้วยโปรแกรมที่ Windows ผูกไว้")
        self.image_path = PathEdit(base, "Images (*.png *.jpg *.jpeg *.bmp)")
        self.image = ImageLabel()
        self.image.setMinimumSize(200, 150)
        self.image.setMaximumHeight(220)

        pform = QFormLayout()
        pform.addRow("ID", self.id_lbl)
        pform.addRow("ชื่อ", self.name)
        pform.addRow("Assembler Supplier Code (AAA)", self.aaa)
        pform.addRow("Fabrication Supplier Code (FFF)", self.fff)
        pform.addRow("Part Number Code (PPP)", self.ppp)
        pform.addRow("รูปแบบ serial", self.fmt)
        pform.addRow("เริ่มเลขใหม่", self.reset)
        pform.addRow("เลขเริ่มต้น", self.seq_start)
        pform.addRow("เลขสูงสุด", self.seq_max)
        pform.addRow("ตัวอย่าง", self.example)
        pform.addRow("Template (.hs)", self.template)
        pform.addRow("ไฟล์ serial .txt", self.txt)
        pform.addRow("วิธีเปิด template", self.launch_mode)
        pform.addRow("โปรแกรมมาร์ก (ใช้เมื่อเปิดตรง ๆ)", self.exe)
        pform.addRow("รูปตำแหน่งมาร์ก", self.image_path)
        pform.addRow("", self.image)
        pbox = QGroupBox("Product")
        pbox.setLayout(pform)

        # ---- ค่ารวม
        self.encoding = QComboBox()
        self.encoding.setEditable(True)
        self.encoding.addItems(["utf-8", "utf-8-sig", "ascii", "cp874", "gbk"])
        gform = QFormLayout()
        gform.addRow("Encoding ไฟล์ .txt", self.encoding)
        gbox = QGroupBox("ทั่วไป")
        gbox.setLayout(gform)

        # ---- รายการ dropdown ของหน้า Verify (บรรทัดละ 1 รายการ)
        self.operators = QPlainTextEdit()
        self.shifts = QPlainTextEdit()
        self.iqr_codes = QPlainTextEdit()
        vrow = QHBoxLayout()
        for title, w in (("EN (พนักงาน)", self.operators), ("Shift", self.shifts),
                         ("iQR code", self.iqr_codes)):
            w.setMinimumHeight(160)
            w.setPlaceholderText("บรรทัดละ 1 รายการ")
            col = QVBoxLayout()
            col.addWidget(QLabel(title))
            col.addWidget(w)
            vrow.addLayout(col)
        vbox = QGroupBox("รายการ dropdown หน้า Verify")
        vbox.setLayout(vrow)

        # ---- FITS
        self.fits_enabled = QCheckBox("ส่ง FITS (handshake + log) หลัง verify ผ่านในเครื่อง")
        self.fits_model = QLineEdit()
        self.fits_operation = QLineEdit()
        self.query_operation = QLineEdit()
        self.pn_query = QLineEdit()
        self.wo_query = QLineEdit()
        self.fits_params = QPlainTextEdit()
        self.fits_params.setMinimumHeight(130)
        self.fits_params.setPlaceholderText("บรรทัดละ 1 parameter ตามลำดับใน FITS\nชื่อ parameter = ค่า\n"
                                            "เช่น  Serial = serial")
        self.fits_fsp = QComboBox()
        self.fits_fsp.addItems([",", ";", ":", "|"])
        self.fits_timeout = ArabicSpinBox()
        self.fits_timeout.setRange(1, 120)
        self.fits_timeout.setSuffix(" วินาที")
        src_help = QLabel("ค่าที่ใช้ได้: " + ", ".join(f"<b>{k}</b> ({v})" for k, v in hl.FITS_SOURCES.items()))
        src_help.setWordWrap(True)
        src_help.setStyleSheet("color: #6b7280;")
        self.fits_env = QLabel()
        self.fits_env.setWordWrap(True)
        fform = QFormLayout()
        fform.addRow(self.fits_enabled)
        fform.addRow("Model", self.fits_model)
        fform.addRow("Operation", self.fits_operation)
        fform.addRow("Query operation", self.query_operation)
        fform.addRow("Part No. query", self.pn_query)
        fform.addRow("Workorder query", self.wo_query)
        fform.addRow("Parameters (log)", self.fits_params)
        fform.addRow("", src_help)
        fform.addRow("ตัวคั่น (fsp)", self.fits_fsp)
        fform.addRow("Timeout", self.fits_timeout)
        fform.addRow("การเชื่อมต่อ", self.fits_env)
        fbox = QGroupBox("FITS")
        fbox.setLayout(fform)

        # ---- กล้อง Dino-Lite (โหมดกล้องในหน้า Verify)
        self.cam_device = QComboBox()
        self.cam_device.setMinimumWidth(320)
        self.cam_refresh = QPushButton("รีเฟรช")
        self.cam_refresh.setToolTip("อ่านรายชื่อกล้องใหม่ (หลังเสียบ/ถอดกล้อง)")
        self.cam_view_btn = QPushButton("ดูภาพ")
        self.cam_view_btn.setToolTip("ถ่ายภาพจากกล้องที่เลือก 1 ภาพ เพื่อดูว่าเป็นกล้องตัวไหน")
        cam_row = QHBoxLayout()
        cam_row.addWidget(self.cam_device, 1)
        cam_row.addWidget(self.cam_refresh)
        cam_row.addWidget(self.cam_view_btn)
        self.cam_regex = QLineEdit()
        self.cam_help = QLabel()
        self.cam_help.setWordWrap(True)
        self.cam_help.setStyleSheet("color: #6b7280;")
        cform = QFormLayout()
        cform.addRow("กล้อง", cam_row)
        cform.addRow("Serial regex", self.cam_regex)
        cform.addRow("", self.cam_help)
        cbox = QGroupBox("กล้อง Dino-Lite (โหมดกล้องในหน้า Verify)")
        cbox.setLayout(cform)

        save = QPushButton("บันทึก")
        save.setMinimumHeight(36)
        save.setStyleSheet("QPushButton { font-weight: bold; }")
        revert = QPushButton("ยกเลิกการแก้")
        chpw = QPushButton("เปลี่ยนรหัสผ่าน Engineer")
        chpw.clicked.connect(self.change_password_requested)
        brow = QHBoxLayout()
        brow.addWidget(chpw)
        brow.addStretch(1)
        brow.addWidget(revert)
        brow.addWidget(save)

        # แท็บย่อย: Products | Verify และทั่วไป
        page1 = QWidget()
        p1 = QHBoxLayout(page1)
        p1.addWidget(left)
        p1.addWidget(pbox, 1)
        page2 = QWidget()
        p2 = QVBoxLayout(page2)
        p2.addWidget(vbox)
        p2.addWidget(fbox)
        p2.addWidget(cbox)
        p2.addWidget(gbox)
        p2.addStretch(1)
        scroll2 = QScrollArea()                      # จอเล็กเลื่อนดูได้
        scroll2.setWidgetResizable(True)
        scroll2.setFrameShape(QScrollArea.NoFrame)
        scroll2.setWidget(page2)
        inner = QTabWidget()
        inner.addTab(page1, "Products")
        inner.addTab(scroll2, "Verify, FITS และทั่วไป")

        lay = QVBoxLayout(self)
        lay.addWidget(inner, 1)
        lay.addLayout(brow)

        self.list.currentItemChanged.connect(self._select)
        add.clicked.connect(self.add_product)
        remove.clicked.connect(self.remove_product)
        save.clicked.connect(self.save)
        revert.clicked.connect(self.reload)
        for w in (self.aaa, self.fff, self.ppp, self.fmt):
            w.textChanged.connect(self._update_example)
        for w in (self.seq_start,):
            w.valueChanged.connect(self._update_example)
        self.reset.currentIndexChanged.connect(self._update_example)
        self.image_path.edit.textChanged.connect(self._update_image)
        self.cam_refresh.clicked.connect(self._refresh_cameras)
        self.cam_view_btn.clicked.connect(self.preview_camera)

    # ------------------------------------------------------------
    def reload(self) -> None:
        self.work = copy.deepcopy(self.win.app)
        self.cur_id = None
        self.encoding.setCurrentText(self.work.txt_encoding)
        self.operators.setPlainText("\n".join(self.work.operators))
        self.shifts.setPlainText("\n".join(self.work.shifts))
        fs = self.work.fits
        self.fits_enabled.setChecked(fs.enabled)
        self.fits_model.setText(fs.model)
        self.fits_operation.setText(fs.operation)
        self.query_operation.setText(fs.query_operation)
        self.pn_query.setText(fs.pn_query)
        self.wo_query.setText(fs.wo_query)
        self.fits_params.setPlainText("\n".join(f"{n} = {s}" for n, s in fs.parameters))
        self.fits_fsp.setCurrentText(fs.fsp)
        self.fits_timeout.setValue(int(fs.timeout))
        self._update_fits_env()
        self.iqr_codes.setPlainText("\n".join(self.work.iqr_codes))
        self._fill_cameras(self.work.camera)
        self.cam_regex.setText(self.work.camera.serial_regex)
        default = hl.default_serial_regex(self.work) or "(ไม่มีรหัส: รับทุก code)"
        self.cam_regex.setPlaceholderText(f"ว่าง = {default}")
        self.cam_help.setText(
            "<b>อัตโนมัติ</b> = กล้องตัวแรกที่ชื่อมีคำว่า Dino (ไม่เลือกกล้องในตัวโน้ตบุ๊ก)<br>"
            "มี Dino หลายตัว: เลือกตัวที่ใช้ (กด <b>ดูภาพ</b> เพื่อดูว่าเป็นตัวไหน) โปรแกรมจำกล้องตาม USB port "
            "ถ้าย้ายสายไป port อื่นต้องเลือกใหม่ ถ้าไม่เจอกล้องที่เลือกไว้จะไม่เปิดตัวอื่นแทน<br>"
            "ชิ้นงานอาจมีหลาย code: เฉพาะ code ที่ตรง regex เท่านั้นที่ส่งไป verify "
            f"(ไม่สนตัวพิมพ์เล็ก/ใหญ่) ว่างไว้ = ขึ้นต้นด้วย AAA+FFF+PPP ของ product: <b>{default}</b>")
        self._fill_list(self.work.last_product)

    # ------------------------------------------------------------ camera
    @staticmethod
    def _list_devices() -> list:
        try:
            import dm_reader as dm
        except Exception:  # noqa: BLE001  ยังไม่ได้ติดตั้ง package ของกล้อง
            return []
        return dm.list_devices()

    def _fill_cameras(self, cam: hl.CameraSettings) -> None:
        """dropdown กล้อง: item data = (index, device path, ชื่อ)"""
        devices = self._list_devices()
        cb = self.cam_device
        cb.clear()
        cb.addItem("อัตโนมัติ: Dino-Lite ตัวแรกที่เจอ", ("auto", "", ""))
        names = [d.name for d in devices]
        nth: dict[str, int] = {}
        for d in devices:
            nth[d.name] = nth.get(d.name, 0) + 1
            label = f"{d.index}: {d.name}" + (f"  (ตัวที่ {nth[d.name]})" if names.count(d.name) > 1 else "")
            cb.addItem(label, (str(d.index), d.path, d.name))
        if not devices:                       # อ่านชื่อไม่ได้ (ไม่ใช่ Windows / ไม่มี pygrabber) เลือกตาม index
            for i in range(4):
                cb.addItem(f"index {i}", (str(i), "", ""))
        pick = -1
        for i in range(cb.count()):
            idx, path, _ = cb.itemData(i)
            if (cam.device and path and path.lower() == cam.device.lower()) or \
                    (not cam.device and idx == cam.index):
                pick = i
                break
        if pick < 0:                          # กล้องที่ตั้งไว้ไม่ได้เสียบอยู่: เก็บไว้ ไม่เปลี่ยนเอง
            label = cam.device_name or ("กล้องที่เลือกไว้" if cam.device else f"index {cam.index}")
            cb.addItem(f"(ไม่ได้เสียบ) {label}", (cam.index, cam.device, cam.device_name))
            pick = cb.count() - 1
        cb.setCurrentIndex(pick)

    def _refresh_cameras(self) -> None:
        idx, path, name = self.cam_device.currentData()
        self._fill_cameras(hl.CameraSettings(index=idx, device=path, device_name=name))

    def preview_camera(self) -> None:
        idx, path, name = self.cam_device.currentData()
        vt = self.win.verify_tab
        was_running = vt.worker is not None   # หน้า Verify อาจเปิดกล้องตัวเดียวกันอยู่ ปิดก่อน
        vt.stop_camera()
        msg, qimg, label = "", None, name
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            try:
                import cv2
                import dm_reader as dm
                from ui.camera import bgr_to_qimage
            except Exception as e:  # noqa: BLE001
                msg = f"ยังไม่ได้ติดตั้ง package ของกล้อง\n\n{e}"
            else:
                i, label = dm.resolve_camera(idx, path)
                if i is None:
                    msg = label
                else:
                    label = f"{i}: {label}"
                    try:
                        cap = dm.open_camera(i, self.work.camera.width, self.work.camera.height)
                    except RuntimeError as e:
                        msg = str(e)
                    else:
                        img = None
                        try:
                            for _ in range(8):        # เฟรมแรก ๆ อาจมืด รอให้ปรับแสงก่อน
                                ok, f = cap.read()
                                if ok and f is not None:
                                    img = f
                        finally:
                            cap.release()
                        if img is None:
                            msg = "อ่านภาพจากกล้องไม่ได้"
                        else:
                            qimg = bgr_to_qimage(cv2, img, 640)
        finally:
            QApplication.restoreOverrideCursor()
            if was_running:
                vt.start_camera()
        if qimg is None:
            return error(self, msg)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"กล้อง {label}")
        lay = QVBoxLayout(dlg)
        pic = QLabel()
        pic.setPixmap(QPixmap.fromImage(qimg))
        lay.addWidget(pic)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.exec()

    def _fill_list(self, select: str | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.work.products.values():
            it = QListWidgetItem(f"{p.name}\n  {p.id}")
            it.setData(256, p.id)
            self.list.addItem(it)
        self.list.blockSignals(False)
        ids = list(self.work.products)
        self.list.setCurrentRow(ids.index(select) if select in ids else 0)

    def _select(self, cur, _prev) -> None:
        self._commit_form()
        self.cur_id = cur.data(256) if cur else None
        if self.cur_id:
            self._load_form(self.work.products[self.cur_id])

    def _load_form(self, p: hl.Product) -> None:
        self.id_lbl.setText(p.id)
        self.name.setText(p.name)
        self.aaa.setText(p.assembler_code)
        self.fff.setText(p.fabrication_code)
        self.ppp.setText(p.part_code)
        self.fmt.setText(p.serial_format)
        self.reset.setCurrentText(p.seq_reset)
        self.seq_start.setValue(p.seq_start)
        self.seq_max.setValue(p.seq_max)
        self.template.setText(p.template)
        self.txt.setText(p.serial_txt)
        self.exe.setText(p.marking_exe)
        self.launch_mode.setCurrentIndex(max(0, self.launch_mode.findData(p.launch_mode)))
        self.image_path.setText(p.image)
        self._update_example()
        self._update_image()

    def _commit_form(self) -> None:
        """เอาค่าจากฟอร์มใส่สำเนา (ยังไม่ save ลงไฟล์)"""
        if not self.cur_id or self.cur_id not in self.work.products:
            return
        p = self.work.products[self.cur_id]
        p.name = self.name.text().strip()
        p.assembler_code = self.aaa.text().strip()
        p.fabrication_code = self.fff.text().strip()
        p.part_code = self.ppp.text().strip()
        p.serial_format = self.fmt.text().strip()
        p.seq_reset = self.reset.currentText()
        p.seq_start = self.seq_start.value()
        p.seq_max = self.seq_max.value()
        p.template = self.template.text()
        p.serial_txt = self.txt.text()
        p.marking_exe = self.exe.text()
        p.launch_mode = self.launch_mode.currentData()
        p.image = self.image_path.text()

    def _update_fits_env(self) -> None:
        try:
            try:
                import fits_client
            except ImportError:
                from vendor import fits_client
            wheel = ("ติดตั้ง fits_client แล้ว" if hasattr(fits_client.FitsClient, "query_table")
                     else "กรุณาอัปเดต fits_client ให้รองรับ query_table")
        except ImportError:
            wheel = "<span style='color:#b91c1c'>ยังไม่ได้ติดตั้ง fabrinet_fits_client ใน .venv</span>"

        def fmt(items):
            return " ".join(f"<span style='color:{'#15803d' if ok else '#b91c1c'}'>{n} {'✓' if ok else '✗'}</span>"
                            for n, ok in items)
        self.fits_env.setText(f"{wheel}<br>Operator: {fmt(hl.fits_env_status(False))}"
                              f"<br>Engineer (TEST): {fmt(hl.fits_env_status(True))}"
                              "<br><span style='color:#6b7280'>ค่าเหล่านี้อ่านจากไฟล์ .env ในโฟลเดอร์ han-laser"
                              " ตอนเปิดโปรแกรม (ไม่เก็บใน config) แก้ .env แล้วต้องเปิดโปรแกรมใหม่</span>")

    def _update_example(self) -> None:
        p = hl.Product(id="x", name="x", template="x", serial_txt="x", assembler_code=self.aaa.text().strip(),
                       fabrication_code=self.fff.text().strip(), part_code=self.ppp.text().strip(),
                       serial_format=self.fmt.text().strip(), seq_reset=self.reset.currentText(),
                       seq_start=self.seq_start.value(), seq_max=max(self.seq_max.value(), self.seq_start.value()))
        try:
            p.validate()
            self.example.setText(f"<b>{p.format_serial(datetime.now(), p.seq_start)}</b>")
        except ValueError as e:
            self.example.setText(f"<span style='color:#d62828'>{str(e).split(': ', 1)[-1]}</span>")

    def _update_image(self) -> None:
        t = self.image_path.text()
        self.image.set_image(self.work.abspath(t) if (t and self.work) else None)

    # ------------------------------------------------------------
    def add_product(self) -> None:
        self._commit_form()
        pid, ok = QInputDialog.getText(self, "เพิ่ม product", "ID (a-z 0-9 _ เปลี่ยนภายหลังไม่ได้):")
        pid = pid.strip().lower()
        if not ok or not pid:
            return
        if not hl.PRODUCT_ID_RE.match(pid) or pid in self.work.products:
            return error(self, f"ID '{pid}' ใช้ไม่ได้ หรือมีอยู่แล้ว")
        self.work.products[pid] = hl.Product(
            id=pid, name=pid.replace("_", " ").title(), assembler_code="385", fabrication_code="383", part_code=pid[:3].upper(),
            template=f"{pid}.hs", serial_txt=f"serial_{pid}.txt")
        self._fill_list(pid)

    def remove_product(self) -> None:
        if not self.cur_id:
            return
        if len(self.work.products) == 1:
            return error(self, "ต้องมีอย่างน้อย 1 product")
        if QMessageBox.question(self, "ลบ product",
                                f"ลบ '{self.cur_id}' ออกจาก config?\n(ประวัติใน database ยังอยู่)") != QMessageBox.Yes:
            return
        del self.work.products[self.cur_id]
        self.cur_id = None
        self._fill_list()

    def save(self) -> None:
        self._commit_form()
        self.work.txt_encoding = self.encoding.currentText().strip()
        self.work.operators = lines_of(self.operators)
        self.work.shifts = lines_of(self.shifts)
        try:
            params = pairs_of(self.fits_params, "FITS parameters")
        except ValueError as e:
            return error(self, f"บันทึกไม่ได้\n\n{e}")
        fs = self.work.fits
        fs.enabled = self.fits_enabled.isChecked()
        fs.model = self.fits_model.text().strip()
        fs.operation = self.fits_operation.text().strip()
        fs.query_operation = self.query_operation.text().strip()
        fs.pn_query = self.pn_query.text().strip()
        fs.wo_query = self.wo_query.text().strip()
        fs.parameters = [[n, s] for n, s in params]
        fs.fsp = self.fits_fsp.currentText()
        fs.timeout = float(self.fits_timeout.value())
        self.work.iqr_codes = lines_of(self.iqr_codes)
        self.work.camera.index, self.work.camera.device, self.work.camera.device_name = self.cam_device.currentData()
        self.work.camera.serial_regex = self.cam_regex.text().strip()
        if self.work.last_product not in self.work.products:
            self.work.last_product = next(iter(self.work.products))
        try:
            self.work.save(self.win.config_path)
        except (ValueError, OSError) as e:
            return error(self, f"บันทึกไม่ได้\n\n{e}")
        self.saved.emit(copy.deepcopy(self.work))
        QMessageBox.information(self, "Settings", "บันทึกแล้ว")
