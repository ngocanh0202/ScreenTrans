"""Windows settings window: text size, background darkness, OCR, model, translation engine, hotkeys.

App-wide choices are stored in data_dir/settings.json and override windows/config.yaml.
"""
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from app.gui.icons import outline_icon
from app.gui.model_choices import add_connection_heading
from app.gui.model_guide import ONLINE_GUIDE
from app.gui.overlay import FONT
from app.gui.theme import COLORS

FILE = "settings.json"
SCALES = [(0.8, "80%"), (1.0, "100%"), (1.25, "125%"), (1.5, "150%")]
OPACITIES = [(0.8, "80%"), (0.88, "88%"), (0.94, "94%"), (1.0, "100% (đen đặc)")]  # background darkness
LONG_TEXT_MODES = [("grow", "Luôn trong màn hình"), ("shrink", "Thu nhỏ để vừa")]
MODELS = [("vinai-en2vi", "vinai-en2vi (chất lượng cao)"), ("opus-mt-en-vi", "opus-mt-en-vi (nhanh, nhẹ)")]
ENGINES = [("local", "Model trên máy"), ("gemini", "Gemini"), ("openai", "OpenAI"), ("claude", "Claude"),
           ("kaggle", "Custom server")]
DAILY_LIMIT = 50000


OVERLAY_STYLES = [("classic", "Dễ đọc"), ("match", "Giống game")]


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
    long_text_mode: str = "grow"
    one_shot_provider: str | None = None
    live_provider: str | None = None
    google_key: str = ""
    delete_google_key: bool = False
    provider_states: dict[str, str] = field(default_factory=dict)
    hy_mt_installed: bool = False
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

    def __init__(self, values: SettingsValues, game: str = "", parent=None, on_terms=None, models=None,
                 on_models=None, on_analysis=None, on_prepare=None, on_read_key=None):
        super().__init__(parent, Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Cài đặt — ScreenTrans")
        self.setFont(QFont(FONT, 10))
        self._hotkeys = dict(values.hotkeys)
        self._read_key = on_read_key or (lambda provider: "")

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
        self._provider_controls(values, on_prepare)

        self.model = QComboBox()
        labels_map = dict(MODELS)
        for v in models or [m for m, _ in MODELS]:
            self.model.addItem(labels_map.get(v, v), v)
        self.model.setCurrentIndex(max(0, self.model.findData(values.model)))

        self.auto_every = QSpinBox()
        self.auto_every.setRange(0, 5000)
        self.auto_every.setSingleStep(100)
        self.auto_every.setSpecialValueText("tắt (bấm nút Phân tích game)")
        self.auto_every.setSuffix(" câu mới")
        self.auto_every.setValue(values.auto_every)
        self.floating_button_cb = QCheckBox("Hiển thị nút nổi khi ẩn cửa sổ")
        self.floating_button_cb.setIcon(outline_icon("capture"))
        self.floating_button_cb.setChecked(values.floating_button)

        # every combo / field shrinks to the page width: a long item must never widen the page past the window
        for w in (self.scale, self.opacity, self.ocr, self.ocr_scale, self.model, self.engine, self.model_combo,
                  self.live_combo):
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(10)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for w in (self.key, self.kaggle_url, self.limit, self.auto_every):
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            w.setMinimumWidth(0)

        # ---- layout: one card per topic, label above its field (the page is ~490 px wide) ------------
        suffix = f" — {game}" if game else ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        def card(title: str, hint: str = "") -> QVBoxLayout:
            # the main window's dark theme (main_window._stylesheet): QFrame#card, QLabel#section / #muted / #field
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

        def pair(*widgets: QWidget) -> QWidget:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)
            for i, x in enumerate(widgets):
                h.addWidget(x, 1 if i == 0 else 0)
            return w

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

        tr = card(f"Bộ dịch{suffix}")
        model_card = tr if self.once_provider is None else card("Mô hình ngoại tuyến")
        row(model_card, "Model CTranslate2", self.model)
        if self.once_provider is None:
            row(tr, "Dịch bằng", self.engine)
        else:
            row(tr, "Cấu hình cho", self.provider_mode)
            row(tr, "Bộ dịch", self.once_provider)
            tr.addWidget(self.live_provider)
            tr.addWidget(self.provider_note)
            self._offline_panel = model_card.parentWidget()
            if self.prepare_firefox is not None:
                model_card.addWidget(self.prepare_firefox)
            google = card("Google Cloud Translation", "NMT nhận văn bản OCR cần dịch sau khi bạn chọn Google Dịch.")
            self._google_panel = google.parentWidget()
            row(google, "Khóa API", self.google_key)
            google.addWidget(self.delete_google_key)
        if on_models is not None:
            self.models_button = QPushButton("Quản lý model ngoại tuyến…")
            self.models_button.setIcon(outline_icon("model"))
            self.models_button.clicked.connect(on_models)
            tr.addWidget(self.models_button)

        llm = card("Mô hình lớn qua mạng (LLM)", "Dùng khi chọn Gemini, OpenAI, Claude hoặc Custom server.")
        if self.once_provider is not None:
            self._llm_panel = llm.parentWidget()
            self.engine.hide()
        row(llm, "Key / token", pair(self.key, self.delete_key))
        row(llm, "Tên model", self.model_combo)
        self._live_model_field, self._server_url_field = QWidget(), QWidget()
        for container, label, field in ((self._live_model_field, "Model riêng cho Live", self.live_combo),
                                        (self._server_url_field, "URL Custom server", self.kaggle_url)):
            field_layout = QVBoxLayout(container)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(6)
            row(field_layout, label, field)
            llm.addWidget(container)
        row(llm, "Giới hạn mỗi ngày", self.limit)
        llm.addWidget(self.usage_label)
        llm.addWidget(self.privacy)

        if self.once_provider is not None:
            review = card("So sánh model trực tuyến", "Định hướng chọn model từ nhà cung cấp. Độ trễ thực tế phụ thuộc mạng và API.")
            self._review_panel = review.parentWidget()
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
            for position, panel in enumerate((tr.parentWidget(), self._offline_panel, self._google_panel,
                                               self._llm_panel, self._review_panel)):
                layout.removeWidget(panel)
                layout.insertWidget(position, panel)
            for combo in (self.provider_mode, self.once_provider, self.live_provider):
                combo.currentIndexChanged.connect(self._sync_provider_panel)
            self._sync_provider_panel()

        g = card(f"Game{suffix}")
        row(g, "Ghi chú game cho LLM", self.notes)
        if on_terms is not None:
            self.terms_button = QPushButton("Xem / sửa thuật ngữ…")
            self.terms_button.setIcon(outline_icon("terms"))
            self.terms_button.clicked.connect(on_terms)
            g.addWidget(self.terms_button)
        row(g, "Tự phân tích khi có", self.auto_every)
        if on_analysis is not None:
            self.analysis_button = QPushButton("Phân tích game…")
            self.analysis_button.setIcon(outline_icon("analysis"))
            self.analysis_button.clicked.connect(on_analysis)
            g.addWidget(self.analysis_button)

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
        self.update_button = QPushButton("Kiểm tra cập nhật")
        self.update_button.setIcon(outline_icon("update"))
        self.update_button.setMinimumHeight(40)
        self.update_button.clicked.connect(self.update_clicked.emit)
        layout.addWidget(self.update_button)
        # no fixed size: shown as a page of the 520 px main window, which scrolls it (a 520 px dialog was cut off)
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
            long_text_mode=str(self.long_text_mode.currentData()),
            style=self.style_combo.currentData(),
            one_shot_provider=self.once_provider.currentData() if self.once_provider is not None else None,
            live_provider=self.live_provider.currentData() if self.live_provider is not None else None,
            google_key=self.google_key.text().strip() if self.google_key is not None else "",
            delete_google_key=self.delete_google_key.isChecked() if self.delete_google_key is not None else False,
        )

    def _provider_controls(self, values: SettingsValues, on_prepare) -> None:
        self.once_provider = self.live_provider = self.google_key = self.delete_google_key = None
        self.prepare_firefox = None
        if values.one_shot_provider is None:
            return
        self.once_provider, self.live_provider = QComboBox(), QComboBox()
        self.provider_mode = QComboBox()
        self.provider_mode.setAccessibleName("Chế độ dịch cần cấu hình")
        self.provider_mode.addItem("Dịch một lần", "one_shot")
        self.provider_mode.addItem("Dịch Live", "live")
        self._hy_mt_installed = values.hy_mt_installed
        for combo, active, label in (
            (self.once_provider, values.one_shot_provider, "Bộ dịch một lần"),
            (self.live_provider, values.live_provider, "Bộ dịch Live"),
        ):
            combo.setAccessibleName(label)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
            self._fill_providers(combo, active)
        self.provider_note = QLabel()
        self.provider_note.setWordWrap(True)
        self.provider_note.setObjectName("muted")
        self.provider_states = dict(values.provider_states)

        self.google_key = QLineEdit()
        self.google_key.setAccessibleName("Khóa Google Dịch")
        self.google_key.setEchoMode(QLineEdit.Password)
        self.google_key.setPlaceholderText("Đã lưu · nhập để thay" if "google" in values.saved_keys else "Dán API key")
        self.delete_google_key = QCheckBox("Xóa khóa Google đã lưu")
        self.delete_google_key.setIcon(outline_icon("delete"))
        self.delete_google_key.setEnabled("google" in values.saved_keys)
        if on_prepare:
            self.prepare_firefox = QPushButton("Chuẩn bị Firefox")
            self.prepare_firefox.setIcon(outline_icon("download"))
            self.prepare_firefox.clicked.connect(lambda: on_prepare("firefox"))

    def _fill_providers(self, combo, active) -> None:
        from app.translate.providers import NAMES, ON_DEVICE

        with QSignalBlocker(combo):
            combo.clear()
            for title, offline in (("Ngoại tuyến", True), ("Trực tuyến", False)):
                add_connection_heading(combo, title)
                for provider, label in NAMES.items():
                    if (provider in ON_DEVICE) == offline and (provider != "hy-mt" or self._hy_mt_installed):
                        combo.addItem(label, provider)
            index = combo.findData(active) if active else -1
            combo.setCurrentIndex(index if index >= 0 else combo.findData("local"))

    def _mode_provider(self):
        mode = self.provider_mode.currentData()
        return mode, self.live_provider if mode == "live" else self.once_provider

    def _sync_provider_panel(self) -> None:
        from app.translate.providers import ON_DEVICE
        from app.translate.remote import SUGGESTED_MODELS

        mode, combo = self._mode_provider()
        provider = combo.currentData()
        online = provider not in ON_DEVICE
        self.once_provider.setVisible(mode == "one_shot")
        self.live_provider.setVisible(mode == "live")
        state = self.provider_states.get(provider, "")
        self.provider_note.setText(state)
        self.provider_note.setVisible(bool(state))
        self._offline_panel.setVisible(not online)
        self._google_panel.setVisible(provider == "google")
        self._llm_panel.setVisible(online and provider != "google")
        self._live_model_field.setVisible(mode == "live")
        self._server_url_field.setVisible(provider == "kaggle")
        self._review_panel.setVisible(online)
        if online and provider != "google":
            self.engine.setCurrentIndex(self.engine.findData(provider))
        if self.prepare_firefox is not None:
            self.prepare_firefox.setEnabled(not self.provider_states.get("firefox", "").startswith("Đang"))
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
        mode, combo = self._mode_provider()
        provider = combo.currentData()
        configured_model = self.live_model.text().strip() if mode == "live" else ""
        configured_model = configured_model or self.llm_model.text().strip()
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

    def set_provider_state(self, provider: str, state: str, *, hy_mt_installed: bool | None = None) -> None:
        if self.once_provider is not None:
            self.provider_states[provider] = state
            if hy_mt_installed is not None and hy_mt_installed != self._hy_mt_installed:
                self._hy_mt_installed = hy_mt_installed
                for combo in (self.once_provider, self.live_provider):
                    self._fill_providers(combo, combo.currentData())
            self._sync_provider_panel()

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
        self.delete_key.setIcon(outline_icon("delete"))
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
        self.usage_label.setObjectName("muted")
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.privacy.setStyleSheet(f"color: {COLORS['warning']};")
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
        self.privacy.setText(f"Văn bản OCR sẽ được gửi tới {self._names[e]} để dịch (tính phí theo tài khoản "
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
