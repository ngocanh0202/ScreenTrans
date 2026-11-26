"""Windows settings window: text size, background darkness, OCR, model, translation engine, hotkeys.

App-wide choices are stored in data_dir/settings.json and override windows/config.yaml.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from app.gui.overlay import FONT

FILE = "settings.json"
SCALES = [(0.8, "80%"), (1.0, "100%"), (1.25, "125%"), (1.5, "150%")]
OPACITIES = [(0.8, "80%"), (0.88, "88%"), (0.94, "94%"), (1.0, "100% (đen đặc)")]  # background darkness
MODELS = [("vinai-en2vi", "vinai-en2vi (chất lượng cao)"), ("opus-mt-en-vi", "opus-mt-en-vi (nhanh, nhẹ)")]
ENGINES = [("local", "Model trên máy"), ("gemini", "Gemini"), ("openai", "OpenAI"), ("claude", "Claude"),
           ("kaggle", "Custom server")]
DAILY_LIMIT = 50000


@dataclass
class SettingsValues:
    text_scale: float
    model: str
    hotkeys: dict[str, str] = field(default_factory=dict)  # shown only
    ocr: str = "windows"   # OCR engine for the current game (one-shot translations)
    engine: str = "local"  # translation engine for the current game
    llm_models: dict[str, str] = field(default_factory=dict)  # engine -> model name (empty: the default)
    llm_live_models: dict[str, str] = field(default_factory=dict)  # engine -> model for Live (empty: the same)
    kaggle_url: str = ""
    daily_limit: int = DAILY_LIMIT  # characters sent to remote engines per day
    keys: dict[str, str] = field(default_factory=dict)  # keys the user typed now (never the saved ones)
    saved_keys: tuple[str, ...] = ()  # engines with a saved key (shown as such, never displayed)
    used_today: int = 0
    llm_notes: str = ""   # about the game / characters, for the current game
    delete_keys: tuple[str, ...] = ()  # saved keys the user chose to delete
    opacity: float = 0.94  # background darkness behind translations
    ocr_scale: float = 1.0  # enlarge before Windows OCR ("Độ nhận diện chữ")
    auto_every: int = 0     # the current game: auto-analysis after N new lines (0 = off, run it with the button)
    floating_button: bool = True  # show a small floating button when the window is hidden


def nearest(options: list[tuple[float, str]], value: float) -> int:
    """Index of the option closest to `value` (a hand-edited config may hold any number)."""
    return min(range(len(options)), key=lambda i: abs(options[i][0] - value))


def load_settings(data_dir: Path) -> dict:
    try:
        data = json.loads((Path(data_dir) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(data_dir: Path, values: dict) -> None:
    path = Path(data_dir) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")


class SettingsDialog(QDialog):
    def __init__(self, values: SettingsValues, game: str = "", parent=None, on_terms=None, models=None,
                 on_models=None, on_analysis=None):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Cài đặt — ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self._hotkeys = dict(values.hotkeys)

        from app.ocr import engines
        from app.ocr.windows_ocr import OCR_SCALES

        self._ocr_ok = {e.name for e in engines.WINDOWS if engines.available(e.name)}

        # ---- create all widgets first --------------------------------------------------
        self.scale = QComboBox()
        for v, label in SCALES:
            self.scale.addItem(label, v)
        self.scale.setCurrentIndex(nearest(SCALES, values.text_scale))

        self.opacity = QComboBox()
        for v, label in OPACITIES:
            self.opacity.addItem(label, v)
        self.opacity.setCurrentIndex(nearest(OPACITIES, values.opacity))

        self.ocr_scale = QComboBox()
        for v, label in OCR_SCALES:
            self.ocr_scale.addItem(label, v)
        self.ocr_scale.setCurrentIndex(nearest(OCR_SCALES, values.ocr_scale))
        self.ocr_scale.setToolTip("Windows OCR không có mức nhạy riêng. Phóng ảnh giúp đọc chữ nhỏ (cửa sổ game nhỏ, "
                                  "chữ mảnh) nhưng chậm hơn 2–3 lần; chữ cỡ thường để mức Thường là tốt nhất.")

        self.ocr = QComboBox()
        notes = []
        for i, e in enumerate(engines.WINDOWS):
            ok = engines.available(e.name)
            label_text = e.label + (" ⚠️" if not ok else "")
            self.ocr.addItem(label_text, e.name)
            self.ocr.model().item(i).setEnabled(ok)  # grey out unavailable engines in the dropdown list
            notes.append(f"• {e.label}: {e.note}" + ("" if ok else " Chưa có trong bản này (cần cài thêm ~190 MB, xem windows/requirements-rapidocr.txt)."))
        wanted = values.ocr if values.ocr in self._ocr_ok else "windows"
        self.ocr.setCurrentIndex(max(0, self.ocr.findData(wanted)))

        self.ocr_note = QLabel("\n".join(notes))
        self.ocr_note.setWordWrap(True)
        self.ocr_note.setStyleSheet("color: #666;")

        self._llm(values)

        self.model = QComboBox()
        labels_map = dict(MODELS)
        for v in models or [m for m, _ in MODELS]:
            self.model.addItem(labels_map.get(v, v), v)
        self.model.setCurrentIndex(max(0, self.model.findData(values.model)))

        # ---- build tight row layout inside scroll area -----------------------------------
        rows = QVBoxLayout()
        rows.setSpacing(8)
        rows.setContentsMargins(0, 0, 0, 0)

        def _add_row(label, widget):
            row = QWidget()
            r = QHBoxLayout(row)
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(8)
            lbl = QLabel(label)
            lbl.setStyleSheet("color: #333; font-weight: bold;")
            r.addWidget(lbl, 0)
            r.addWidget(widget, 1)
            rows.addWidget(row)

        def _add_sep(label):
            sep = QLabel(label)
            sep.setStyleSheet("color: #888; font-size: 11px; font-weight: bold; padding-top: 6px;")
            rows.addWidget(sep)

        _add_row("Cỡ chữ bản dịch:", self.scale)
        _add_row("Độ tối nền:", self.opacity)
        if on_models is not None:
            model_row = QWidget()
            mb = QHBoxLayout(model_row)
            mb.setContentsMargins(0, 0, 0, 0)
            mb.setSpacing(8)
            mb.addWidget(self.model, 1)
            self.models_button = QPushButton("Quản lý model…")
            self.models_button.clicked.connect(on_models)
            mb.addWidget(self.models_button)
            _add_row("Model dịch:", model_row)
        else:
            _add_row("Model dịch:", self.model)

        _add_row(f"Bộ OCR{f' ({game})' if game else ''}:", self.ocr)
        _add_sep("Ghi chú OCR:")
        rows.addWidget(self.ocr_note)
        _add_row("Độ nhận diện chữ:", self.ocr_scale)
        _add_row(f"Dịch bằng{f' ({game})' if game else ''}:", self.engine)

        key_row = QWidget()
        kb = QHBoxLayout(key_row)
        kb.setContentsMargins(0, 0, 0, 0)
        kb.setSpacing(8)
        kb.addWidget(self.key, 1)
        kb.addWidget(self.delete_key)
        _add_row("Key / token:", key_row)

        _add_row("Tên model:", self.model_combo)
        _add_row("Model cho Live:", self.live_combo)
        _add_row("URL Custom server:", self.kaggle_url)
        _add_row("Giới hạn mỗi ngày:", self.limit)

        _add_sep("Thông tin:")
        rows.addWidget(self.usage_label)
        rows.addWidget(self.privacy)
        _add_row(f"Ghi chú game cho LLM{f' ({game})' if game else ''}:", self.notes)

        if on_terms is not None:
            self.terms_button = QPushButton("Xem / sửa thuật ngữ…")
            self.terms_button.clicked.connect(on_terms)
            _add_row(f"Thuật ngữ{f' ({game})' if game else ''}:", self.terms_button)

        self.auto_every = QSpinBox()
        self.auto_every.setRange(0, 5000)
        self.auto_every.setSingleStep(100)
        self.auto_every.setSpecialValueText("tắt (bấm nút Phân tích game)")
        self.auto_every.setSuffix(" câu mới")
        self.auto_every.setValue(values.auto_every)
        _add_row(f"Tự phân tích khi có{f' ({game})' if game else ''}:", self.auto_every)

        fb_row = QWidget()
        fl = QHBoxLayout(fb_row)
        fl.setContentsMargins(0, 0, 0, 0)
        self.floating_button_cb = QCheckBox("Hiển thị nút nổi khi ẩn cửa sổ")
        self.floating_button_cb.setChecked(values.floating_button)
        fl.addWidget(self.floating_button_cb)
        rows.addWidget(fb_row)

        if on_analysis is not None:
            self.analysis_button = QPushButton("Phân tích game…")
            self.analysis_button.clicked.connect(on_analysis)
            rows.addWidget(self.analysis_button)

        for name, combo in values.hotkeys.items():
            _add_row(f"{name}:", QLabel(combo))

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setLayout(rows)
        inner.setMinimumSize(inner.sizeHint())
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)
        self.setFixedSize(520, 640)

    def values(self) -> SettingsValues:
        ocr = str(self.ocr.currentData())
        if ocr and ocr not in self._ocr_ok:
            ocr = "windows"
        return SettingsValues(
            text_scale=float(self.scale.currentData()),
            model=str(self.model.currentData()),
            hotkeys=self._hotkeys,
            ocr=ocr,
            engine=str(self.engine.currentData()),
            llm_models=self._models_now(),
            llm_live_models=self._live_models_now(),
            kaggle_url=self.kaggle_url.text().strip(),
            daily_limit=int(self.limit.value()),
            keys=self._keys_now(),
            saved_keys=self._saved_keys,
            used_today=self._used_today,
            llm_notes=self.notes.toPlainText().strip(),
            delete_keys=tuple(self._deleted),
            opacity=float(self.opacity.currentData()),
            ocr_scale=float(self.ocr_scale.currentData()),
            auto_every=int(self.auto_every.value()),
            floating_button=self.floating_button_cb.isChecked(),
        )

    # ---- remote translation engines -------------------------------------------------------------------
    def _llm(self, values: SettingsValues) -> None:
        from app.translate.remote import DEFAULT_MODELS, NAMES

        self._defaults, self._names = DEFAULT_MODELS, NAMES
        self._models = dict(values.llm_models)
        self._live_models = dict(values.llm_live_models)
        self._typed: dict[str, str] = {}
        self._saved_keys, self._used_today = tuple(values.saved_keys), values.used_today
        self._deleted: list[str] = []
        self.delete_key = QPushButton("Xóa key đã lưu")
        self.delete_key.clicked.connect(self._delete_key)
        self.notes = QPlainTextEdit(values.llm_notes)
        self.notes.setPlaceholderText("Bối cảnh, nhân vật và cách xưng hô — gửi kèm mỗi lần dịch bằng LLM.\n"
                                      "Ví dụ: Vertin: nữ, gọi Sonetto là \"em\". Sonetto gọi Vertin là \"chị\".")
        self.notes.setFixedHeight(70)
        self.engine = QComboBox()
        for v, label in ENGINES:
            self.engine.addItem(label, v)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        # editable lists: the provider's usual models as suggestions, any other name can be typed
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.llm_model = self.model_combo.lineEdit()
        self.live_combo = QComboBox()
        self.live_combo.setEditable(True)
        self.live_model = self.live_combo.lineEdit()
        self.live_model.setPlaceholderText("(để trống: dùng model ở trên; chọn model nhanh / rẻ hơn cho Live)")
        self.kaggle_url = QLineEdit(values.kaggle_url)
        self.kaggle_url.setPlaceholderText("https://….ngrok-free.app")
        self.limit = QSpinBox()
        self.limit.setRange(1000, 10_000_000)
        self.limit.setSingleStep(10_000)
        self.limit.setSuffix(" ký tự")
        self.limit.setValue(values.daily_limit)
        self.usage_label = QLabel(f"Đã dùng hôm nay: {values.used_today} ký tự")
        self.usage_label.setStyleSheet("color: #666;")
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.privacy.setStyleSheet("color: #a15c00;")
        self._shown_engine = ""
        self.engine.setCurrentIndex(max(0, self.engine.findData(values.engine)))
        self.engine.currentIndexChanged.connect(lambda _: self._show_engine())
        self._show_engine()

    def _remember_fields(self) -> None:
        e = self._shown_engine
        if e in self._names:
            if self.key.text().strip():
                self._typed[e] = self.key.text().strip()
            self._models[e] = self.llm_model.text().strip()
            self._live_models[e] = self.live_model.text().strip()

    def _show_engine(self) -> None:
        self._remember_fields()
        e = str(self.engine.currentData())
        self._shown_engine = e
        remote = e in self._names
        from app.translate.remote import SUGGESTED_MODELS

        for combo in (self.model_combo, self.live_combo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(SUGGESTED_MODELS.get(e, []) if remote else [])
            combo.blockSignals(False)
        for w in (self.key, self.model_combo, self.live_combo, self.limit, self.notes):
            w.setEnabled(remote)
        self.delete_key.setEnabled(e in self._saved_keys and e not in self._deleted)
        self.kaggle_url.setEnabled(e == "kaggle")
        self.key.setText(self._typed.get(e, ""))
        self.key.setPlaceholderText("•••• (đã lưu — nhập để thay)" if e in self._saved_keys else
                                    ("Dán key vào đây" if remote else ""))
        self.llm_model.setText(self._models.get(e) or self._defaults.get(e, "") if remote else "")
        self.live_model.setText(self._live_models.get(e, "") if remote else "")
        self.privacy.setText(f"Chữ trong game sẽ được gửi tới {self._names[e]} để dịch (tính phí theo tài khoản "
                             f"của bạn). Lỗi / hết hạn mức → tự dùng model trên máy." if remote else "")
        self.privacy.setHidden(not remote)

    def _delete_key(self) -> None:
        e = str(self.engine.currentData())
        if e in self._names and e not in self._deleted:
            self._deleted.append(e)
            self._typed.pop(e, None)
            self.key.clear()
            self.key.setPlaceholderText("Dán key vào đây")
        self.delete_key.setEnabled(False)

    def _live_models_now(self) -> dict[str, str]:
        self._remember_fields()
        main = self._models_now()
        return {e: m for e, m in self._live_models.items()  # the same as the one-shot model: no separate choice
                if m and m != (main.get(e) or self._defaults.get(e))}

    def _models_now(self) -> dict[str, str]:
        self._remember_fields()
        return {e: m for e, m in self._models.items() if m and m != self._defaults.get(e)}  # defaults are no choice

    def _keys_now(self) -> dict[str, str]:
        self._remember_fields()
        return dict(self._typed)
