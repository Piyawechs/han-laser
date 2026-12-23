"""Shared production FITS queries and per-tab Part No. / Workorder selection."""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton

import han_laser as hl


class QuerySignals(QObject):
    finished = Signal(int, object, object)


class QueryJob(QRunnable):
    def __init__(self, epoch, app, client, part):
        super().__init__()
        self.epoch, self.app, self.client, self.part = epoch, app, client, part
        self.signals = QuerySignals()

    def run(self):
        if self.part is None:
            result = hl.fits_fetch_part_numbers(self.client, self.app)
        else:
            result = hl.fits_fetch_workorders(self.client, self.app, self.part)
        self.signals.finished.emit(self.epoch, self.part, result)


class FitsLists(QObject):
    loading = Signal()
    parts_loaded = Signal(list)
    workorders_loaded = Signal(str, list)
    failed = Signal(str)
    query_failed = Signal(object, str)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.epoch = 0
        self.cache = {}
        self.pending = set()

    def reload(self):
        self.epoch += 1  # Ignore replies from before refresh or a Settings change.
        self.cache.clear()
        self.pending.clear()
        self.loading.emit()
        fs = self.win.app.fits
        if not fs.queries_configured():
            self._done(self.epoch, None, hl.FitsListOutcome(False, [], "FITS query ยังไม่ตั้งค่า"))
            return
        self._start(None)

    def request(self, part):
        if part in self.cache:
            self.workorders_loaded.emit(part, self.cache[part])
        elif part not in self.pending:
            self._start(part)

    def _start(self, part):
        self.pending.add(part)
        try:
            client = self.win.fits_factory(False)
        except Exception as exc:
            self._done(self.epoch, part, hl.FitsListOutcome(False, [], str(exc)))
            return
        job = QueryJob(self.epoch, self.win.app, client, part)
        job.signals.finished.connect(self._done)
        QThreadPool.globalInstance().start(job)

    @Slot(int, object, object)
    def _done(self, epoch, part, result):
        if epoch != self.epoch:
            return
        self.pending.discard(part)
        if not result.ok:
            self.failed.emit(result.message)
            self.query_failed.emit(part, result.message)
        elif part is None:
            self.parts_loaded.emit(result.items)
        else:
            self.cache[part] = result.items
            self.workorders_loaded.emit(part, result.items)


class FitsSelection(QObject):
    def __init__(self, parent, lists):
        super().__init__(parent)
        self.lists = lists
        self.part = QComboBox()
        self.order = QComboBox()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.refresh = QPushButton("Refresh FITS")
        self.last_part = None
        self.orders = {}
        self.refresh.clicked.connect(lists.reload)
        lists.loading.connect(self._reset)
        lists.parts_loaded.connect(self._parts)
        lists.workorders_loaded.connect(self._orders)
        lists.query_failed.connect(self._error)
        self.part.currentIndexChanged.connect(self._changed)
        self.order.currentIndexChanged.connect(self._remember)

    def _reset(self):
        self.part.clear()
        self.order.clear()
        self.status.setText("กำลังโหลด Part No.…")

    @staticmethod
    def _fill(combo, items, previous):
        combo.addItem("— เลือก —", None)
        for item in items:
            combo.addItem(item, item)
        if previous in items:
            combo.setCurrentIndex(combo.findData(previous))

    def _parts(self, items):
        self.status.clear()
        self._fill(self.part, items, self.last_part)

    def _changed(self):
        self.order.clear()
        self.status.clear()
        part = self.part.currentData()
        if part:
            self.last_part = part
            self.status.setText("กำลังโหลด Workorder…")
            self.lists.request(part)

    def _orders(self, part, items):
        if part == self.part.currentData() and not self.order.count():
            self.status.clear()
            self._fill(self.order, items, self.orders.get(part))

    def _remember(self):
        if self.order.currentData():
            self.orders[self.part.currentData()] = self.order.currentData()

    def _error(self, part, message):
        if part is None or part == self.part.currentData():
            self.status.setText(message)
