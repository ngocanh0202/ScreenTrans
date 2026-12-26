from app.gui.settings_dialog import SettingsDialog, SettingsValues


def test_the_page_holds_the_games_one_translator_and_reports_a_choice_at_once(qtbot):
    from app.translate.catalog import CatalogItem

    asked = []
    dlg = SettingsDialog(SettingsValues(1.0), on_translator=lambda *choice: asked.append(choice))
    qtbot.addWidget(dlg)
    dlg.translator_picker.render(
        [CatalogItem("local", "m", "offline", "m", "installed", "Đã tải · Đang dùng", True),
         CatalogItem("firefox", "", "offline", "Firefox Translations", "installed", "Đã tải"),
         CatalogItem("gemini", "g", "online", "Gemini · g", "no_key", "Chưa có khóa API")], ("local", "m"), "offline")
    dlg.translator_picker.combo.activated.emit(1)
    dlg.translator_picker.kinds.buttons["online"].click()
    assert asked == [("firefox", ""), ("gemini", "g")]
    for old in ("once_provider", "live_provider", "provider_mode", "model", "live_model"):
        assert not hasattr(dlg, old)


def test_google_key_is_masked_and_online_models_show_sample_results(qtbot, monkeypatch):
    from PySide6.QtWidgets import QLineEdit

    dlg = SettingsDialog(SettingsValues(1.0), on_read_key=lambda provider: "test-key" if provider == "google" else "")
    qtbot.addWidget(dlg)
    assert dlg._google_panel.isHidden() and not dlg._llm_panel.isHidden()
    dlg.key_provider.setCurrentIndex(dlg.key_provider.findData("google"))
    assert not dlg._google_panel.isHidden() and dlg._llm_panel.isHidden()
    assert "google-nmt" in dlg.online_review.text()
    assert dlg.google_key.echoMode() == QLineEdit.Password
    dlg.google_key.setText("typed")
    assert dlg.values().google_key == "typed"
    dlg.google_key.clear()

    calls = []

    def measure(provider, models, key, url):
        calls.append((provider, models, key, url))
        return [("google-nmt", 42, ["Bản dịch mẫu"], "")]

    monkeypatch.setattr("app.translate.benchmark.benchmark_models", measure)
    with qtbot.waitSignal(dlg.model_test_finished):
        dlg.run_model_test.click()
    assert calls == [("google", ("google-nmt",), "test-key", "")]
    assert "42 ms" in dlg.model_test_output.text() and "Bản tham chiếu" in dlg.model_test_output.text()


V = SettingsValues(text_scale=1.0, hotkeys={"Dịch vùng": "Ctrl+Alt+T"}, ocr="windows",
                   style="classic")


def test_dialog_shows_and_returns_the_values(qtbot):
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    assert d.values() == V
    d.scale.setCurrentIndex(d.scale.findData(1.25))
    d.opacity.setCurrentIndex(d.opacity.findData(1.0))
    d.ocr_scale.setCurrentIndex(d.ocr_scale.findData(2.0))
    d.long_text_mode.setCurrentIndex(d.long_text_mode.findData("shrink"))
    d.ocr.setCurrentIndex(d.ocr.findData("rapid"))
    d.style_combo.setCurrentIndex(d.style_combo.findData("match"))
    got = d.values()
    assert (got.text_scale, got.opacity, got.ocr_scale) == (1.25, 1.0, 2.0)
    assert got.ocr == "rapid"
    assert got.long_text_mode == "shrink"
    assert got.style == "match"


def test_only_engines_of_this_platform_are_listed(qtbot):
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    assert [d.ocr.itemData(i) for i in range(d.ocr.count())] == ["windows", "rapid"]


def test_settings_file_round_trip_and_junk(tmp_path):
    from app.gui.settings_dialog import load_settings, save_settings

    assert load_settings(tmp_path) == {}
    save_settings(tmp_path, {"text_scale": 1.5, "long_text": "shrink", "model": "opus-mt-en-vi"})
    assert load_settings(tmp_path) == {"text_scale": 1.5, "long_text": "shrink", "model": "opus-mt-en-vi"}
    (tmp_path / "settings.json").write_text("{broken", encoding="utf-8")
    assert load_settings(tmp_path) == {}


def test_an_engine_missing_on_this_machine_falls_back_on_load(qtbot, monkeypatch):
    """CI / the exe have no RapidOCR: a saved "rapid" in settings.json falls back to Windows OCR on load."""
    from app.ocr import engines

    monkeypatch.setattr(engines, "available", lambda name: name == "windows")
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "ocr": "rapid"}))
    qtbot.addWidget(d)
    # initial load: saved "rapid" → fallback to "windows" (combo box shows windows)
    assert d.values().ocr == "windows"


def test_kaggle_engine_is_displayed_as_custom_server(qtbot):
    from PySide6.QtWidgets import QLabel
    from app.translate.remote import NAMES

    assert NAMES["kaggle"] == "Custom server"
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    assert d.key_provider.itemData(d.key_provider.findData("kaggle")) == "kaggle"  # internal id kept
    assert d.key_provider.itemText(d.key_provider.findData("kaggle")) == "Custom server"
    assert any(label.text() == "URL Custom server" for label in d.findChildren(QLabel))


def test_translation_engines_key_model_and_privacy_warning(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "saved_keys": ("gemini",), "used_today": 1234}), game="game.exe")
    qtbot.addWidget(d)
    assert [d.key_provider.itemData(i) for i in range(d.key_provider.count())] == ["gemini", "openai", "claude", "kaggle", "google"]
    assert "1234" in d.usage_label.text()
    assert d.key_provider.currentData() == "gemini" and not d.privacy.isHidden() and "Gemini" in d.privacy.text()
    assert d.key.text() == "" and "đã lưu" in d.key.placeholderText()  # a saved key is never shown
    assert d.values().keys == {}  # untouched: nothing to save
    d.key_provider.setCurrentIndex(d.key_provider.findData("claude"))
    assert d.llm_model.text() == "claude-opus-5-5"
    d.key.setText("  sk-ant-1\n")
    d.llm_model.setText("claude-haiku-5-5")
    d.limit.setValue(1000)
    v = d.values()
    assert (v.key_provider, v.keys, v.llm_models["claude"], v.daily_limit) == ("claude", {"claude": "sk-ant-1"},
                                                                         "claude-haiku-5-5", 1000)
    d.key_provider.setCurrentIndex(d.key_provider.findData("kaggle"))
    assert not d._server_url_field.isHidden()


def test_game_notes_delete_key_and_default_models_not_saved(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "key_provider": "gemini", "saved_keys": ("gemini",),
                                         "llm_notes": "Vertin: nữ."}), game="game.exe")
    qtbot.addWidget(d)
    assert d.notes.toPlainText() == "Vertin: nữ."
    assert d.values().llm_models == {}  # the default model name shown is not a choice
    d.llm_model.setText("gemini-2.5-pro")
    assert d.values().llm_models == {"gemini": "gemini-2.5-pro"}
    assert d.delete_key.isEnabled()
    d.delete_key.click()
    v = d.values()
    assert v.delete_keys == ("gemini",) and "gemini" not in v.keys and not d.delete_key.isEnabled()
    d.notes.setPlainText("  Bối cảnh mới.  ")
    assert d.values().llm_notes == "Bối cảnh mới."
    d.key_provider.setCurrentIndex(d.key_provider.findData("claude"))  # no saved key for Claude
    assert not d.delete_key.isEnabled()


def test_model_suggestions_of_each_provider(qtbot):  # 5c
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    items = [d.model_combo.itemText(i) for i in range(d.model_combo.count())]
    assert {"gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-neon"}.issubset(items)
    d.llm_model.setText("gemini-2.5-pro")
    d.key_provider.setCurrentIndex(d.key_provider.findData("claude"))
    assert "claude-haiku-5-5" in [d.model_combo.itemText(i) for i in range(d.model_combo.count())]
    assert d.values().llm_models == {"gemini": "gemini-2.5-pro"}


def test_show_provider_brings_its_empty_field_into_view(qtbot):
    from PySide6.QtWidgets import QScrollArea

    d = SettingsDialog(SettingsValues(**{**V.__dict__, "llm_notes": "x"}))
    area = QScrollArea()
    qtbot.addWidget(area)
    area.setWidgetResizable(True)
    area.setWidget(d)
    area.resize(500, 300)
    area.show()
    for provider, field in (("google", d.google_key), ("kaggle", d.kaggle_url), ("claude", d.key)):
        d.show_provider(provider)
        qtbot.waitUntil(field.hasFocus)
        assert d.key_provider.currentData() == provider and not field.visibleRegion().isEmpty()


def test_floating_button_toggle(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "floating_button": True}))
    qtbot.addWidget(d)
    assert d.floating_button_cb.isChecked()
    assert d.values().floating_button is True
    d.floating_button_cb.setChecked(False)
    assert d.values().floating_button is False
