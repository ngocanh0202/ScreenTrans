from app.gui.settings_dialog import SettingsDialog, SettingsValues


def test_windows_provider_controls_store_independent_choices_and_mask_google_key(qtbot):
    from PySide6.QtWidgets import QLineEdit

    values = SettingsValues(1.0, "opus-mt-en-vi", one_shot_provider="hy-mt", live_provider="firefox",
                            hy_mt_installed=True)
    prepared = []
    dlg = SettingsDialog(values, on_prepare=prepared.append)
    qtbot.addWidget(dlg)
    assert dlg.once_provider.currentData() == "hy-mt"
    assert dlg.live_provider.findData("hy-mt") >= 0
    assert dlg.google_key.echoMode() == QLineEdit.Password
    dlg.prepare_firefox.click()
    assert prepared == ["firefox"]
    dlg.live_provider.setCurrentIndex(dlg.live_provider.findData("google"))
    dlg.google_key.setText("test-key")
    saved = dlg.values()
    assert (saved.one_shot_provider, saved.live_provider, saved.google_key) == ("hy-mt", "google", "test-key")


def test_connection_headings_are_not_selectable_and_online_models_show_sample_results(qtbot, monkeypatch):
    values = SettingsValues(1.0, "opus-mt-en-vi", one_shot_provider="hy-mt", live_provider="google")
    dlg = SettingsDialog(values, on_read_key=lambda provider: "test-key" if provider == "google" else "")
    qtbot.addWidget(dlg)
    assert dlg.once_provider.currentData() == "local" and not dlg._offline_panel.isHidden()
    assert dlg.once_provider.findData("hy-mt") == -1
    for title in ("Ngoại tuyến", "Trực tuyến"):
        heading = dlg.once_provider.model().item(dlg.once_provider.findText(title))
        assert not heading.isEnabled() and not heading.isSelectable()
        assert heading.font().bold()
    dlg.set_provider_state("hy-mt", "Sẵn sàng", hy_mt_installed=True)
    assert dlg.once_provider.findData("hy-mt") >= 0
    assert dlg.live_provider.findData("hy-mt") >= 0
    assert dlg.once_provider.currentData() == "local"
    dlg.provider_mode.setCurrentIndex(dlg.provider_mode.findData("live"))
    assert dlg.live_provider.currentData() == "google" and not dlg._google_panel.isHidden()
    assert "google-nmt" in dlg.online_review.text()

    calls = []

    def measure(provider, models, key, url):
        calls.append((provider, models, key, url))
        return [("google-nmt", 42, ["Bản dịch mẫu"], "")]

    monkeypatch.setattr("app.translate.benchmark.benchmark_models", measure)
    with qtbot.waitSignal(dlg.model_test_finished):
        dlg.run_model_test.click()
    assert calls == [("google", ("google-nmt",), "test-key", "")]
    assert "42 ms" in dlg.model_test_output.text() and "Bản tham chiếu" in dlg.model_test_output.text()


V = SettingsValues(text_scale=1.0, model="vinai-en2vi", hotkeys={"Dịch vùng": "Ctrl+Alt+T"}, ocr="windows",
                   style="classic")


def test_dialog_shows_and_returns_the_values(qtbot):
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    assert d.values() == V
    d.scale.setCurrentIndex(d.scale.findData(1.25))
    d.opacity.setCurrentIndex(d.opacity.findData(1.0))
    d.ocr_scale.setCurrentIndex(d.ocr_scale.findData(2.0))
    d.long_text_mode.setCurrentIndex(d.long_text_mode.findData("shrink"))
    d.model.setCurrentIndex(d.model.findData("opus-mt-en-vi"))
    d.ocr.setCurrentIndex(d.ocr.findData("rapid"))
    d.style_combo.setCurrentIndex(d.style_combo.findData("match"))
    got = d.values()
    assert (got.text_scale, got.opacity, got.ocr_scale, got.model) == (1.25, 1.0, 2.0, "opus-mt-en-vi")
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
    from app.gui.settings_dialog import ENGINES
    from app.translate.remote import NAMES

    assert dict(ENGINES)["kaggle"] == "Custom server"
    assert NAMES["kaggle"] == "Custom server"
    d = SettingsDialog(V)
    qtbot.addWidget(d)
    assert d.engine.itemData(d.engine.findData("kaggle")) == "kaggle"  # internal id kept
    assert d.engine.itemText(d.engine.findData("kaggle")) == "Custom server"
    assert any(label.text() == "URL Custom server" for label in d.findChildren(QLabel))


def test_translation_engines_key_model_and_privacy_warning(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "saved_keys": ("gemini",), "used_today": 1234}), game="game.exe")
    qtbot.addWidget(d)
    assert [d.engine.itemData(i) for i in range(d.engine.count())] == ["local", "gemini", "openai", "claude", "kaggle"]
    assert d.engine.currentData() == "local" and not d.key.isEnabled() and d.privacy.isHidden()
    assert "1234" in d.usage_label.text()
    d.engine.setCurrentIndex(d.engine.findData("gemini"))
    assert d.key.isEnabled() and not d.privacy.isHidden() and "Gemini" in d.privacy.text()
    assert d.key.text() == "" and "đã lưu" in d.key.placeholderText()  # a saved key is never shown
    assert d.values().keys == {}  # untouched: nothing to save
    d.engine.setCurrentIndex(d.engine.findData("claude"))
    assert d.llm_model.text() == "claude-opus-5-5"
    d.key.setText("  sk-ant-1\n")
    d.llm_model.setText("claude-haiku-5-5")
    d.limit.setValue(1000)
    v = d.values()
    assert (v.engine, v.keys, v.llm_models["claude"], v.daily_limit) == ("claude", {"claude": "sk-ant-1"},
                                                                         "claude-haiku-5-5", 1000)
    d.engine.setCurrentIndex(d.engine.findData("kaggle"))
    assert d.kaggle_url.isEnabled()


def test_game_notes_delete_key_and_default_models_not_saved(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "engine": "gemini", "saved_keys": ("gemini",),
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
    d.engine.setCurrentIndex(d.engine.findData("claude"))  # no saved key for Claude
    assert not d.delete_key.isEnabled()


def test_model_suggestions_and_a_separate_live_model(qtbot):  # 5c
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "engine": "gemini", "llm_live_models": {"gemini": "gemini-2.5-flash-lite"}}))
    qtbot.addWidget(d)
    items = [d.model_combo.itemText(i) for i in range(d.model_combo.count())]
    assert {"gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-neon"}.issubset(items)
    assert d.live_model.text() == "gemini-2.5-flash-lite"
    d.llm_model.setText("gemini-2.5-pro")
    d.live_model.setText("")  # empty: Live uses the same model
    v = d.values()
    assert v.llm_models == {"gemini": "gemini-2.5-pro"} and v.llm_live_models == {}
    d.engine.setCurrentIndex(d.engine.findData("claude"))
    assert "claude-haiku-5-5" in [d.model_combo.itemText(i) for i in range(d.model_combo.count())]
    d.live_model.setText("claude-haiku-5-5")
    assert d.values().llm_live_models == {"claude": "claude-haiku-5-5"}


def test_auto_analysis_spin_and_analysis_button(qtbot):
    opened = []
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "auto_every": 300}), on_analysis=lambda: opened.append(1))
    qtbot.addWidget(d)
    assert d.auto_every.value() == 300 and d.values().auto_every == 300
    d.auto_every.setValue(0)
    assert d.values().auto_every == 0 and "tắt" in d.auto_every.specialValueText()
    d.analysis_button.click()
    assert opened == [1]


def test_floating_button_toggle(qtbot):
    d = SettingsDialog(SettingsValues(**{**V.__dict__, "floating_button": True}))
    qtbot.addWidget(d)
    assert d.floating_button_cb.isChecked()
    assert d.values().floating_button is True
    d.floating_button_cb.setChecked(False)
    assert d.values().floating_button is False
