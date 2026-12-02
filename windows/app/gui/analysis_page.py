"""Phân tích game: estimate, run on click (background thread), review with checkboxes, apply
(docs/superpowers/specs/2026-11-25-game-context-analyser-design.md). Shown as a page of the main window."""
import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from app.analysis.analyser import LineStat, Proposal
from app.analysis.apply import Choice
from app.gui.icons import outline_icon

FEW_LINES = 50


def _n(x: int) -> str:
    return f"{x:,}".replace(",", ".")


class _Bridge(QObject):
    progress = Signal(str)
    finished = Signal(object)


class AnalysisPage(QDialog):
    apply_requested = Signal(object)  # Choice

    def __init__(self, game_name: str, engines: list[tuple[str, str]], default_engine: str, lines: list[LineStat],
                 retranslate_for: Callable[[bool], list[LineStat]], estimate: Callable[[str, bool], int],
                 remaining: int, runner: Callable[..., Proposal], pending: Proposal | None = None,
                 can_images: Callable[[str], bool] = lambda e: False, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Phân tích game — {game_name}")
        self._lines, self._retranslate_for, self._estimate = lines, retranslate_for, estimate
        self._remaining, self._runner, self._can_images = remaining, runner, can_images
        self._proposal: Proposal | None = None
        self._stop = threading.Event()
        self._busy = False
        self._bridge = _Bridge()
        self._bridge.progress.connect(lambda msg: self.status.setText(msg))
        self._bridge.finished.connect(self._show)

        self.engine = QComboBox()
        for eid, label in engines:
            self.engine.addItem(label, eid)
        self.engine.setCurrentIndex(max(0, self.engine.findData(default_engine)))
        self.include_existing = QCheckBox("Dịch lại cả câu đã có bản tự động")
        self.send_images = QCheckBox("Gửi kèm ảnh màn hình gần nhất")
        self.estimate_label = QLabel()
        self.estimate_label.setWordWrap(True)
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.run_button = QPushButton("Phân tích")
        self.run_button.setIcon(outline_icon("analysis"))
        self.run_button.clicked.connect(self.start)
        self.stop_button = QPushButton("Dừng")
        self.stop_button.setIcon(outline_icon("stop"))
        self.stop_button.clicked.connect(self._stop.set)
        self.stop_button.setEnabled(False)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Nhân vật & xưng hô (ghi vào Ghi chú game cho LLM — sửa được)")
        self.notes_edit.setMinimumHeight(110)
        self.terms_list = QListWidget()
        self.retranslations_list = QListWidget()
        self.retranslations_list.setWordWrap(True)
        self.apply_button = QPushButton("Áp dụng đã chọn")
        self.apply_button.setIcon(outline_icon("check"))
        self.apply_button.clicked.connect(self._apply)
        self.apply_button.setEnabled(False)
        skip = QPushButton("Bỏ qua")
        skip.setIcon(outline_icon("close"))
        skip.clicked.connect(self.reject)

        top = QHBoxLayout()
        top.addWidget(QLabel("Engine:"))
        top.addWidget(self.engine, 1)
        top.addWidget(self.run_button)
        top.addWidget(self.stop_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        for w in (self.estimate_label, self.include_existing, self.send_images, self.privacy, self.status):
            layout.addWidget(w)
        layout.addWidget(QLabel("Nhân vật & xưng hô (ghi vào Ghi chú game cho LLM)"))
        layout.addWidget(self.notes_edit)
        layout.addLayout(self._header("Thuật ngữ mới", self.terms_list))
        layout.addWidget(self.terms_list, 1)
        layout.addLayout(self._header("Câu dịch lại", self.retranslations_list))
        layout.addWidget(self.retranslations_list, 2)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(skip)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)

        self.engine.currentIndexChanged.connect(lambda _: self._refresh())
        self.include_existing.toggled.connect(lambda _: self._refresh())
        self._refresh()
        if not engines:
            self.status.setText("Chưa có engine dịch qua mạng có key / URL. Mở Cài đặt → Dịch bằng.")
        elif len(lines) < FEW_LINES:
            self.status.setText(f"Mới có {len(lines)} câu: nên chơi thêm (khoảng 200–300 câu) để phân tích chính xác hơn.")
        if pending is not None:
            self._show(pending)

    @staticmethod
    def _header(title: str, target: QListWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel(title))
        row.addStretch(1)
        for label, state, icon in (("Chọn tất cả", Qt.Checked, "check"), ("Bỏ chọn", Qt.Unchecked, "close")):
            b = QPushButton(label)
            b.setIcon(outline_icon(icon))
            b.clicked.connect(lambda _=False, s=state: [target.item(i).setCheckState(s) for i in range(target.count())])
            row.addWidget(b)
        return row

    def proposal(self) -> Proposal | None:
        return self._proposal

    def _engine(self) -> str:
        return str(self.engine.currentData() or "")

    def _refresh(self) -> None:
        engine = self._engine()
        chars = self._estimate(engine, self.include_existing.isChecked()) if engine else 0
        over = chars > self._remaining
        n = len(self._retranslate_for(self.include_existing.isChecked())) if engine else 0
        self.estimate_label.setText(f"{len(self._lines)} câu mới · dịch lại {n} câu · ~{_n(chars)} ký tự "
                                    f"(còn {_n(self._remaining)} hôm nay)" +
                                    ("\nVượt hạn mức ký tự hôm nay: tăng giới hạn trong Cài đặt hoặc để mai." if over else ""))
        images = bool(engine) and self._can_images(engine)
        self.send_images.setEnabled(images)
        if not images:
            self.send_images.setChecked(False)
        self.privacy.setText(f"Chữ trong game{' (và ảnh nếu chọn)' if images else ''} sẽ được gửi tới "
                             f"{self.engine.currentText()} để phân tích (tính phí theo tài khoản của bạn)." if engine else "")
        self.run_button.setEnabled(bool(engine) and not over and not self._busy)

    def start(self) -> None:
        if self._busy or not self._engine():
            return
        self._busy = True
        self._stop.clear()
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.apply_button.setEnabled(False)
        args = (self._engine(), self.include_existing.isChecked(), self.send_images.isChecked())

        def work() -> None:
            try:
                result = self._runner(*args, self._bridge.progress.emit, self._stop)
            except Exception as e:  # shown, the page stays usable
                result = Proposal(error=f"Lỗi: {e}")
            self._bridge.finished.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _show(self, p: Proposal) -> None:
        self._busy = False
        self._proposal = p
        self.stop_button.setEnabled(False)
        self.notes_edit.setPlainText(p.notes)
        self.terms_list.clear()
        for t in p.terms:
            label = f"{t['source']}  (giữ nguyên)" if t["type"] == "keep" else f"{t['source']}  →  {t['target']}"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.terms_list.addItem(item)
        self.retranslations_list.clear()
        for src, old, new in p.retranslations:
            item = QListWidgetItem(f"{src}\n  Cũ: {old or '—'}\n  Mới: {new}")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.retranslations_list.addItem(item)
        parts = []
        if p.error:
            parts.append(p.error)
        if p.failed_batches:
            parts.append(f"{p.failed_batches} lô câu trả về sai định dạng: đã bỏ qua.")
        parts.append(f"{len(p.terms)} thuật ngữ, {len(p.retranslations)} câu dịch lại, "
                     f"{len(p.speakers)} người nói (tên người nói được ghi ngay khi áp dụng).")
        self.status.setText(" ".join(parts))
        self.apply_button.setEnabled(bool(p.notes or p.terms or p.retranslations or p.speakers))
        self._refresh()

    def _apply(self) -> None:
        p = self._proposal
        if p is None:
            return
        terms = [t for i, t in enumerate(p.terms) if self.terms_list.item(i).checkState() == Qt.Checked]
        retr = [(src, new) for i, (src, _, new) in enumerate(p.retranslations)
                if self.retranslations_list.item(i).checkState() == Qt.Checked]
        self.apply_requested.emit(Choice(terms, self.notes_edit.toPlainText().strip(), retr))
        self.accept()

    def done(self, result: int) -> None:
        self._stop.set()  # leaving the page stops a running analysis between calls
        super().done(result)
