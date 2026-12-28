"""Windows settings window: text size, background darkness, OCR, the game's translator, API keys, hotkeys.

App-wide choices are stored in data_dir/settings.json and override windows/config.yaml.
"""
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from app.build_info import BUILD_VERSION
from app.gui.icons import outline_icon
from app.gui.model_guide import ONLINE_GUIDE
from app.gui.overlay import FONT
from app.gui.theme import COLORS
from app.translate.providers import NAMES as PROVIDER_NAMES

FILE = "settings.json"
SCALES = [(0.8, "80%"), (1.0, "100%"), (1.25, "125%"), (1.5, "150%")]
# background darkness ("Dễ đọc" style); Android has the same steps (core Layout.DIMS)
OPACITIES = [(0.5, "50%"), (0.65, "65%"), (0.8, "80%"), (0.88, "88%"), (0.94, "94%"), (1.0, "100% (đen đặc)")]
LONG_TEXT_MODES = [("grow", "Luôn trong màn hình"), ("shrink", "Thu nhỏ để vừa")]
KEY_PROVIDERS = ("gemini", "openai", "claude", "kaggle", "google")
DAILY_LIMIT = 50000


OVERLAY_STYLES = [("classic", "Dễ đọc"), ("match", "Giống game")]


@dataclass
class SettingsValues:
    text_scale: float
    hotkeys: dict[str, str] = field(default_factory=dict)  # shown only
    ocr: str = "windows"   # OCR engine for the current game (one-shot translations)
    key_provider: str = "gemini"  # the online translator whose key and model the page shows first
    llm_models: dict[str, str] = field(default_factory=dict)  # engine -> model name (empty: the default)
    kaggle_url: str = ""
    daily_limit: int = DAILY_LIMIT  # characters sent to remote engines per day
    keys: dict[str, str] = field(default_factory=dict)  # keys the user typed now (never the saved ones)
    saved_keys: tuple[str, ...] = ()  # engines with a saved key (shown as such, never displayed)
    used_today: int = 0
    llm_notes: str = ""   # about the game / characters, for the current game
    delete_keys: tuple[str, ...] = ()  # saved keys the user chose to delete
    opacity: float = 0.94  # background darkness behind translations
    ocr_scale: float = 1.0  # enlarge before Windows OCR ("Độ nhận diện chữ")
    floating_button: bool = True  # show a small floating button when the window is hidden
    long_text_mode: str = "grow"
    google_key: str = ""
    delete_google_key: bool = False
    style: str | None = None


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
    model_test_finished = Signal(str, object)
    update_clicked = Signal()

    def __init__(self, values: SettingsValues, game: str = "", parent=None, on_terms=None,
                 on_models=None, on_read_key=None, on_translator=None):
        """`on_translator(provider, model)`: the user asked for this translator for the game. That takes effect at
        once, also when the page is then cancelled; the owner renders `translator_picker`."""
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Cài đặt — ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self._hotkeys = dict(values.hotkeys)
        self._read_key = on_read_key or (lambda provider: "")
        self._reveal_timer = QTimer(self)
        self._reveal_timer.setSingleShot(True)
        self._reveal_timer.timeout.connect(self._reveal)

        from app.gui.widgets import TranslatorPicker  # here: widgets needs this module
        from app.ocr import engines
        from app.ocr.windows_ocr import OCR_SCALES

        self._ocr_ok = {e.name for e in engines.WINDOWS if engines.available(e.name)}

        # ---- create all widgets first --------------------------------------------------
        self.scale = QComboBox()
        for v, label in SCALES:
            self.scale.addItem(label, v)
        self.scale.setCurrentIndex(nearest(SCALES, values.text_scale))
        self.scale.setToolTip("100% lấy cỡ chữ tiếng Anh gốc. Cỡ lớn hơn vẫn được căn vừa màn hình.")

        self.style_combo = QComboBox()
        for value, label in OVERLAY_STYLES:
            self.style_combo.addItem(label, value)
        self.style_combo.setCurrentIndex(max(0, self.style_combo.findData(values.style or "match")))
        self.long_text_mode = QComboBox()
        for mode, label in LONG_TEXT_MODES:
            self.long_text_mode.addItem(label, mode)
        self.long_text_mode.setCurrentIndex(max(0, self.long_text_mode.findData(values.long_text_mode)))
        self.long_text_mode.setToolTip("Giữ cỡ chữ đã chọn khi còn chỗ, hoặc ưu tiên thu nhỏ để vừa vùng chữ gốc.")

        self.opacity = QComboBox()
        for v, label in OPACITIES:
            self.opacity.addItem(label, v)
        self.opacity.setCurrentIndex(nearest(OPACITIES, values.opacity))

        self.ocr_scale = QComboBox()
        for v, label in OCR_SCALES:
            self.ocr_scale.addItem(label, v)
        self.ocr_scale.setCurrentIndex(nearest(OCR_SCALES, values.ocr_scale))
        self.ocr_scale.setToolTip("Tự động chỉ đọc lại chữ nhỏ trên Windows OCR. PP-OCR dùng ×1 ở mức Tự động.")

        self.ocr = QComboBox()
        notes = []
        for e in engines.WINDOWS:
            ok = engines.available(e.name)
            self.ocr.addItem(e.label + ("" if ok else " — chưa cài"), e.name)
            # an engine missing from this build cannot be picked (it would silently fall back to Windows OCR)
            self.ocr.model().item(self.ocr.count() - 1).setEnabled(ok)
            notes.append(f"• {e.label}: {e.note}" + ("" if ok else " Chưa có trong bản này "
                                                         "(pip install -r windows\\requirements-rapidocr.txt)."))
        wanted = values.ocr if values.ocr in self._ocr_ok else "windows"
        self.ocr.setCurrentIndex(max(0, self.ocr.findData(wanted)))

        self.ocr_note = QLabel("\n".join(notes))
        self.ocr_note.setWordWrap(True)
        self.ocr_note.setObjectName("muted")

        self._llm(values)
        self._google(values)
        self.translator_picker = TranslatorPicker()
        if on_translator is not None:
            self.translator_picker.chosen.connect(on_translator)
            self.translator_picker.setup_requested.connect(on_translator)

        self.floating_button_cb = QCheckBox("Hiển thị nút nổi khi ẩn cửa sổ")
        self.floating_button_cb.setIcon(outline_icon("capture"))
        self.floating_button_cb.setChecked(values.floating_button)

        # every combo / field shrinks to the page width: a long item must never widen the page past the window
        for w in (self.scale, self.opacity, self.ocr, self.ocr_scale, self.key_provider, self.model_combo):
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(10)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for w in (self.key, self.kaggle_url, self.limit):
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            w.setMinimumWidth(0)

        # ---- layout: one card per topic, label above its field (the page is ~490 px wide) ------------
        suffix = f" — {game}" if game else ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        def card(title: str, hint: str = "") -> QVBoxLayout:
            # the main window's dark theme (widgets.stylesheet): QFrame#card, QLabel#section / #muted / #field
            box = QFrame()
            box.setObjectName("card")
            v = QVBoxLayout(box)
            v.setContentsMargins(14, 12, 14, 14)
            v.setSpacing(6)
            head = QLabel(title)
            head.setObjectName("section")
            v.addWidget(head)
            if hint:
                h = QLabel(hint)
                h.setWordWrap(True)
                h.setObjectName("muted")
                v.addWidget(h)
            layout.addWidget(box)
            return v

        def row(v: QVBoxLayout, label: str, widget: QWidget) -> None:
            lbl = QLabel(label)
            lbl.setObjectName("field")
            v.addWidget(lbl)
            v.addWidget(widget)

        display = card("Hiển thị")
        row(display, "Cỡ chữ bản dịch", self.scale)
        row(display, "Kiểu bản dịch", self.style_combo)
        row(display, "Bản dịch dài", self.long_text_mode)
        row(display, "Độ tối nền", self.opacity)
        display.addWidget(self.floating_button_cb)

        ocr = card(f"Nhận diện chữ (OCR){suffix}")
        row(ocr, "Bộ OCR", self.ocr)
        ocr.addWidget(self.ocr_note)
        row(ocr, "Độ nhận diện chữ", self.ocr_scale)
        scale_hint = QLabel("Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ”.")
        scale_hint.setWordWrap(True)
        scale_hint.setObjectName("muted")
        ocr.addWidget(scale_hint)

        tr = card(f"Bộ dịch{suffix}")
        tr.addWidget(self.translator_picker)
        if on_models is not None:
            self.models_button = QPushButton("Quản lý model…")
            self.models_button.setIcon(outline_icon("model"))
            self.models_button.clicked.connect(on_models)
            tr.addWidget(self.models_button)

        keys = card("Khóa API", "Bộ dịch trực tuyến cần khóa của bạn. Nhập khóa, bấm “Lưu”, rồi chọn “Trực tuyến” "
                                "ở mục Bộ dịch.")
        row(keys, "Nhà cung cấp", self.key_provider)
        google = card("Google Cloud Translation", "NMT nhận văn bản OCR cần dịch sau khi bạn chọn Google Dịch.")
        self._google_panel = google.parentWidget()
        row(google, "Khóa API", self.google_key)
        google.addWidget(self.delete_google_key)
        llm = card("Mô hình lớn qua mạng (LLM)", "Dùng khi chọn Gemini, OpenAI, Claude hoặc Custom server.")
        self._llm_panel = llm.parentWidget()
        row(llm, "Key / token", self.key)
        llm.addWidget(self.delete_key)  # the box has its own row, its button goes under it
        row(llm, "Tên model", self.model_combo)
        self._server_url_field = QWidget()
        url = QVBoxLayout(self._server_url_field)
        url.setContentsMargins(0, 0, 0, 0)
        url.setSpacing(6)
        row(url, "URL Custom server", self.kaggle_url)
        llm.addWidget(self._server_url_field)
        row(llm, "Giới hạn mỗi ngày", self.limit)
        llm.addWidget(self.usage_label)
        llm.addWidget(self.privacy)

        review = card("So sánh model trực tuyến", "Định hướng chọn model từ nhà cung cấp. Độ trễ thực tế phụ thuộc mạng và API.")
        self.online_review = QLabel()
        self.online_review.setTextFormat(Qt.PlainText)
        self.online_review.setWordWrap(True)
        review.addWidget(self.online_review)
        self.run_model_test = QPushButton("Đo tốc độ và đối chiếu 3 câu mẫu qua API")
        self.run_model_test.setIcon(outline_icon("speed"))
        self.run_model_test.clicked.connect(self._run_model_test)
        review.addWidget(self.run_model_test)
        self.model_test_output = QLabel()
        self.model_test_output.setTextFormat(Qt.PlainText)
        self.model_test_output.setWordWrap(True)
        self.model_test_output.hide()
        review.addWidget(self.model_test_output)
        self._review_models = ()
        self._model_test_running = False
        self._model_test_results = {}
        self.model_test_finished.connect(self._on_model_test_finished)
        for position, box in enumerate((tr, keys, google, llm, review)):
            layout.removeWidget(box.parentWidget())
            layout.insertWidget(position, box.parentWidget())
        self.key_provider.currentIndexChanged.connect(self._sync_provider_panel)
        self._sync_provider_panel()

        g = card(f"Game{suffix}")
        row(g, "Ghi chú game cho LLM", self.notes)
        if on_terms is not None:
            self.terms_button = QPushButton("Xem / sửa thuật ngữ…")
            self.terms_button.setIcon(outline_icon("terms"))
            self.terms_button.clicked.connect(on_terms)
            g.addWidget(self.terms_button)

        if values.hotkeys:
            hk = card("Phím tắt")
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(4)
            for i, (name, combo) in enumerate(values.hotkeys.items()):
                n = QLabel(name)
                n.setObjectName("field")
                c = QLabel(combo)
                c.setStyleSheet("font-family: Consolas, monospace;")
                grid.addWidget(n, i, 0)
                grid.addWidget(c, i, 1)
            grid.setColumnStretch(1, 1)
            hk.addLayout(grid)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Lưu")
        buttons.button(QDialogButtonBox.Save).setIcon(outline_icon("check", on_primary=True))
        buttons.button(QDialogButtonBox.Save).setProperty("role", "primary")
        buttons.button(QDialogButtonBox.Cancel).setText("Hủy")
        buttons.button(QDialogButtonBox.Cancel).setIcon(outline_icon("close"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        # update lives at the bottom of Settings, separate from saving settings
        self.version_label = QLabel(f"Phiên bản {BUILD_VERSION}")
        self.version_label.setObjectName("muted")
        layout.addWidget(self.version_label)
        self.update_button = QPushButton("Kiểm tra cập nhật")
        self.update_button.setIcon(outline_icon("update"))
        self.update_button.setMinimumHeight(40)
        self.update_button.clicked.connect(self.update_clicked.emit)
        layout.addWidget(self.update_button)
        # no fixed size: shown as a page of the main window, which scrolls it
        self.setMinimumWidth(0)

    def set_update(self, text: str | None, enabled: bool = True) -> None:
        """Update button at the bottom of Settings; `text` mirrors `UpdateState` (None → manual check)."""
        self.update_button.setText(text or "Kiểm tra cập nhật")
        self.update_button.setIcon(outline_icon("refresh" if text and "Đang tải" in text else "update"))
        self.update_button.setEnabled(enabled)

    def values(self) -> SettingsValues:
        ocr = str(self.ocr.currentData()) or "windows"
        return SettingsValues(
            text_scale=float(self.scale.currentData()),
            hotkeys=self._hotkeys,
            ocr=ocr,
            key_provider=str(self.key_provider.currentData()),
            llm_models=self._models_now(),
            kaggle_url=self.kaggle_url.text().strip(),
            daily_limit=int(self.limit.value()),
            keys=self._keys_now(),
            saved_keys=self._saved_keys,
            used_today=self._used_today,
            llm_notes=self.notes.toPlainText().strip(),
            delete_keys=tuple(self._deleted),
            opacity=float(self.opacity.currentData()),
            ocr_scale=float(self.ocr_scale.currentData()),
            floating_button=self.floating_button_cb.isChecked(),
            long_text_mode=str(self.long_text_mode.currentData()),
            style=self.style_combo.currentData(),
            google_key=self.google_key.text().strip(),
            delete_google_key=self.delete_google_key.isChecked(),
        )

    def show_provider(self, provider: str) -> None:
        """Show this online translator's key (or server address), ready to be typed."""
        self.key_provider.setCurrentIndex(max(0, self.key_provider.findData(provider)))
        # once the page is laid out: it may have been put into the window just now
        self._reveal_timer.start(0)

    def _reveal(self) -> None:
        provider = self.key_provider.currentData()
        box = (self.google_key if provider == "google" else
               self.kaggle_url if provider == "kaggle" and not self.kaggle_url.text().strip() else self.key)
        box.setFocus(Qt.OtherFocusReason)
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            area.ensureWidgetVisible(box, 0, 120)

    def _google(self, values: SettingsValues) -> None:
        self.google_key = QLineEdit()
        self.google_key.setAccessibleName("Khóa Google Dịch")
        self.google_key.setEchoMode(QLineEdit.Password)
        self.google_key.setPlaceholderText("Đã lưu · nhập để thay" if "google" in values.saved_keys else "Dán API key")
        self.delete_google_key = QCheckBox("Xóa khóa Google đã lưu")
        self.delete_google_key.setIcon(outline_icon("delete"))
        self.delete_google_key.setEnabled("google" in values.saved_keys)

    def _sync_provider_panel(self) -> None:
        from app.translate.remote import SUGGESTED_MODELS

        provider = self.key_provider.currentData()
        self._google_panel.setVisible(provider == "google")
        self._llm_panel.setVisible(provider != "google")
        self._server_url_field.setVisible(provider == "kaggle")
        self._review_models = ("google-nmt",) if provider == "google" else tuple(SUGGESTED_MODELS.get(provider, ("server",)))
        self.online_review.setText("\n\n".join(f"{model} · {ONLINE_GUIDE[model][0]}\n{ONLINE_GUIDE[model][1]}"
                                              for model in self._review_models))
        result = self._model_test_results.get(provider, "")
        self.model_test_output.setText(result)
        self.model_test_output.setVisible(bool(result))
        self.run_model_test.setEnabled(not self._model_test_running)

    def _run_model_test(self) -> None:
        from app.translate.benchmark import benchmark_models

        if self._model_test_running:
            return
        provider = self.key_provider.currentData()
        configured_model = self.llm_model.text().strip()
        models = self._review_models
        if provider != "google" and configured_model:
            models = (configured_model,) if provider == "kaggle" else tuple(dict.fromkeys((*models, configured_model)))
        raw_key = self.google_key.text().strip() if provider == "google" else self.key.text().strip()
        removed = self.delete_google_key.isChecked() if provider == "google" else provider in self._deleted
        key = raw_key or ("" if removed else self._read_key(provider))
        if not key:
            self._model_test_results[provider] = "Nhập khóa API để chạy thử."
            self._sync_provider_panel()
            return
        url = self.kaggle_url.text().strip() if provider == "kaggle" else ""
        self._model_test_running = True
        self._model_test_results[provider] = f"Đang gửi ba câu mẫu đến {len(models)} model…"
        self._sync_provider_panel()

        def work():
            rows = benchmark_models(provider, models, key, url)
            try:
                self.model_test_finished.emit(provider, rows)
            except RuntimeError:
                pass  # Settings may have been closed during the requests.

        threading.Thread(target=work, name="translation-sample-test", daemon=True).start()

    def _on_model_test_finished(self, provider: str, rows) -> None:
        from app.translate.benchmark import SAMPLES

        references = "\n".join(f"{i}. {source} → {target}" for i, (source, target) in enumerate(SAMPLES, 1))
        reports = []
        for model, elapsed, outputs, error in rows:
            reports.append(f"{model} · {error}" if error else
                           f"{model} · {elapsed} ms\n" + "\n".join(f"{i}. {text}" for i, text in enumerate(outputs, 1)))
        self._model_test_results[provider] = "Bản tham chiếu\n" + references + "\n\n" + "\n\n".join(reports)
        self._model_test_running = False
        self._sync_provider_panel()

    # ---- remote translation engines -------------------------------------------------------------------
    def _llm(self, values: SettingsValues) -> None:
        from app.translate.remote import DEFAULT_MODELS, NAMES

        self._defaults, self._names = DEFAULT_MODELS, NAMES
        self._models = dict(values.llm_models)
        self._typed: dict[str, str] = {}
        self._saved_keys, self._used_today = tuple(values.saved_keys), values.used_today
        self._deleted: list[str] = []
        self.delete_key = QPushButton("Xóa key đã lưu")
        self.delete_key.setIcon(outline_icon("delete"))
        self.delete_key.clicked.connect(self._delete_key)
        self.notes = QPlainTextEdit(values.llm_notes)
        self.notes.setPlaceholderText("Bối cảnh, nhân vật và cách xưng hô — gửi kèm mỗi lần dịch bằng LLM.\n"
                                      "Ví dụ: Vertin: nữ, gọi Sonetto là \"em\". Sonetto gọi Vertin là \"chị\".")
        self.notes.setFixedHeight(70)
        self.key_provider = QComboBox()
        self.key_provider.setAccessibleName("Nhà cung cấp cần khóa")
        for provider in KEY_PROVIDERS:
            self.key_provider.addItem(PROVIDER_NAMES[provider], provider)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        # editable lists: the provider's usual models as suggestions, any other name can be typed
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.llm_model = self.model_combo.lineEdit()
        self.kaggle_url = QLineEdit(values.kaggle_url)
        self.kaggle_url.setPlaceholderText("https://….ngrok-free.app")
        self.limit = QSpinBox()
        self.limit.setRange(1000, 10_000_000)
        self.limit.setSingleStep(10_000)
        self.limit.setSuffix(" ký tự")
        self.limit.setValue(values.daily_limit)
        self.usage_label = QLabel(f"Đã dùng hôm nay: {values.used_today} ký tự")
        self.usage_label.setObjectName("muted")
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.privacy.setStyleSheet(f"color: {COLORS['warning']};")
        self._shown_engine = ""
        self.key_provider.setCurrentIndex(max(0, self.key_provider.findData(values.key_provider)))
        self.key_provider.currentIndexChanged.connect(lambda _: self._show_engine())
        self._show_engine()

    def _remember_fields(self) -> None:
        e = self._shown_engine
        if e in self._names:
            if self.key.text().strip():
                self._typed[e] = self.key.text().strip()
            self._models[e] = self.llm_model.text().strip()

    def _show_engine(self) -> None:
        self._remember_fields()
        e = str(self.key_provider.currentData())
        self._shown_engine = e
        remote = e in self._names
        from app.translate.remote import SUGGESTED_MODELS

        with QSignalBlocker(self.model_combo):
            self.model_combo.clear()
            self.model_combo.addItems(SUGGESTED_MODELS.get(e, []))
        self.delete_key.setEnabled(e in self._saved_keys and e not in self._deleted)
        self.key.setText(self._typed.get(e, ""))
        self.key.setPlaceholderText("•••• (đã lưu — nhập để thay)" if e in self._saved_keys else
                                    "Dán key vào đây")
        self.llm_model.setText(self._models.get(e) or self._defaults.get(e, "") if remote else "")
        self.privacy.setText(f"Văn bản OCR sẽ được gửi tới {self._names[e]} để dịch (tính phí theo tài khoản "
                             f"của bạn). Lỗi / hết hạn mức → tự dùng model trên máy." if remote else "")
        self.privacy.setHidden(not remote)

    def _delete_key(self) -> None:
        e = str(self.key_provider.currentData())
        if e in self._names and e not in self._deleted:
            self._deleted.append(e)
            self._typed.pop(e, None)
            self.key.clear()
            self.key.setPlaceholderText("Dán key vào đây")
        self.delete_key.setEnabled(False)

    def _models_now(self) -> dict[str, str]:
        self._remember_fields()
        return {e: m for e, m in self._models.items() if m and m != self._defaults.get(e)}  # defaults are no choice

    def _keys_now(self) -> dict[str, str]:
        self._remember_fields()
        return dict(self._typed)
