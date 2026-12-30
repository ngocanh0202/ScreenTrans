"""The settings page: what is chosen takes effect at once, what is typed only with its own "Lưu"."""
import json
from dataclasses import replace

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QAbstractButton, QAbstractSpinBox, QComboBox, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QScrollArea)

from app.gui import theme
from app.gui.main_window import MainWindow
from app.gui.settings_dialog import SettingsValues, load_settings, save_settings, update_settings
from app.gui.settings_page import SettingsPage
from app.profiles import ProfileStore
from app.secrets import KeyStore
from app.translate.catalog import CatalogItem
from test_app import _live_a_foreground_b, _live_app, _saved, game
from test_history_page import _add, _answer, _hold, _played, _question, _refuse

HOTKEYS = {"Dịch vùng": "Ctrl+Alt+T", "Bật/tắt Live": "Ctrl+Alt+L"}
V = SettingsValues(1.0, hotkeys=HOTKEYS, style="classic", saved_keys=("gemini", "google"), used_today=1234,
                   llm_notes="Mira: nữ.")
OTHER = SettingsValues(1.25, hotkeys=HOTKEYS, ocr="rapid", live_ocr="rapid", key_provider="claude",
                       llm_models={"gemini": "gemini-4-neon"}, kaggle_url="https://example.test", daily_limit=9000,
                       saved_keys=(), used_today=5, llm_notes="Tobin: nam.", opacity=0.5, ocr_scale=2.0,
                       floating_button=False, long_text_mode="shrink", style="match", save_history=False, save_pairs=False)
ITEMS = [CatalogItem("local", "m", "offline", "m", "installed", "Đã tải · Đang dùng", True),
         CatalogItem("firefox", "", "offline", "Firefox Translations", "installed", "Đã tải"),
         CatalogItem("gemini", "g", "online", "Gemini · g", "no_key", "Chưa có khóa API")]
GAMES = [("lantern.exe", "Lantern Road"), ("ash.exe", "Ashfall Keep")]
SIGNALS = ("scale_changed", "opacity_changed", "style_changed", "long_text_changed", "ocr_changed", "ocr_scale_changed",
           "floating_button_changed", "translator_chosen", "save_history_changed", "save_pairs_changed", "credentials_saved",
           "clear_history", "clear_again", "open_data_dir", "update_clicked", "quit_requested", "read_again")


@pytest.fixture(autouse=True)
def every_ocr_engine(monkeypatch):
    from app.ocr import engines

    monkeypatch.setattr(engines, "available", lambda name: True)


def _page(qtbot, values=V, game="Lantern Road", size=(1120, 720), group="", **kw):
    """The page in its window, with every signal recorded in page.asked."""
    window = MainWindow(QIcon(), [("windows", "Windows OCR", True)])
    qtbot.addWidget(window)
    page = SettingsPage(values, game, history_games=lambda: GAMES, **kw)
    page.window_ = window  # lives as long as the page under test
    page.asked = []
    for name in SIGNALS:
        getattr(page, name).connect(lambda *args, name=name: page.asked.append((name, *args)))
    page.translator_picker.render(ITEMS, ("local", "m"), "offline")
    window.set_page("settings", page)
    window._available = lambda: QRect(0, 0, 1920, 1040)
    window.resize(*size)
    window.show_page("settings")
    window.show()
    qtbot.waitExposed(window)
    if group:
        page.show_group(group)
    QApplication.processEvents()
    assert window.size() == QSize(*size)
    return page


def _choose(combo, value):
    row = combo.findData(value)
    combo.setCurrentIndex(row)
    combo.activated.emit(row)


def _saving(page, refuse=False):
    """An owner that saves what the page asks for and renders it, as TrayApp does."""
    def save(v):
        if refuse:
            page.not_saved()
            return
        saved = [e for e in (*v.saved_keys, *v.keys) if e not in v.delete_keys]
        page.render(replace(v, keys={}, delete_keys=(), saved_keys=tuple(saved)), "Lantern Road")

    page.credentials_saved.connect(save)


# ---- the groups ----------------------------------------------------------------------------------------------------
def test_the_groups_stand_in_the_shared_order_with_quit_below_them(qtbot):
    page = _page(qtbot)
    listed = [b for b in page.groups.findChildren(QPushButton)]
    listed.sort(key=lambda b: b.y())
    assert [b.text() for b in listed] == [label for _, label in theme.SETTINGS_GROUPS] + ["Thoát"]
    for group, label in theme.SETTINGS_GROUPS:
        page.groups.buttons[group].click()
        titles = [w.text() for w in page.findChildren(QLabel) if w.objectName() == "title" and w.isVisible()]
        assert titles == [label] and page.current_group() == group
        assert [g for g, b in page.groups.buttons.items() if b.isChecked()] == [group]
    listed[-1].click()
    assert page.asked == [("quit_requested",)]


@pytest.mark.parametrize("size", [(900, 600), (1120, 720)])
@pytest.mark.parametrize("group", [group for group, _ in theme.SETTINGS_GROUPS])
def test_every_group_fits_and_can_be_used_with_the_keyboard(qtbot, group, size):
    page = _page(qtbot, replace(OTHER, game_read=True), game="A game with a very long name " * 8, size=size, group=group)
    area = page.stack.currentWidget()
    assert isinstance(area, QScrollArea) and area.widget().width() <= area.viewport().width()
    controls = [w for w in area.findChildren((QAbstractButton)) + area.findChildren(QComboBox) + area.findChildren(QLineEdit)
                + area.findChildren(QPlainTextEdit) + area.findChildren(QAbstractSpinBox) if w.isVisible()
                and not isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox))]
    for control in controls:
        assert control.accessibleName() or getattr(control, "text", str)(), control
        assert control.focusPolicy() & Qt.TabFocus or control.property("choice"), control
    assert len([b for b in controls if b.property("role") == "primary"]) <= 1
    for label in area.findChildren(QLabel):
        if label.isVisible() and label.wordWrap():
            assert label.height() >= label.heightForWidth(label.width()), label.text()


# ---- what is chosen takes effect at once -----------------------------------------------------------------------------
ACTIONS = {
    "scale": ("display", lambda p: p.scale.up.click(), ("scale_changed", 1.25)),
    "opacity": ("display", lambda p: p.opacity.down.click(), ("opacity_changed", 0.88)),
    "style": ("display", lambda p: _choose(p.style_combo, "match"), ("style_changed", "match")),
    "long text": ("display", lambda p: _choose(p.long_text, "shrink"), ("long_text_changed", "shrink")),
    "floating button": ("display", lambda p: p.floating_button.click(), ("floating_button_changed", False)),
    "one-shot ocr": ("ocr", lambda p: _choose(p.ocr["one_shot"], "rapid"), ("ocr_changed", "one_shot", "rapid")),
    "live ocr": ("ocr", lambda p: _choose(p.ocr["live"], "rapid"), ("ocr_changed", "live", "rapid")),
    "ocr scale": ("ocr", lambda p: _choose(p.ocr_scale, 2.0), ("ocr_scale_changed", 2.0)),
    "translator": ("translator", lambda p: p.translator_picker.combo.activated.emit(1), ("translator_chosen", "firefox", "")),
    "no key yet": ("translator", lambda p: p.translator_picker.kinds.buttons["online"].click(),
                   ("translator_chosen", "gemini", "g")),
    "history": ("data", lambda p: p.save_history.click(), ("save_history_changed", False)),
    "pairs": ("data", lambda p: p.save_pairs.click(), ("save_pairs_changed", False)),
    "folder": ("data", lambda p: p.folder_button.click(), ("open_data_dir",)),
    "update": ("update", lambda p: p.update_button.click(), ("update_clicked",)),
}


@pytest.mark.parametrize("action", ACTIONS)
def test_a_choice_is_reported_once(qtbot, action):
    group, act, expected = ACTIONS[action]
    page = _page(qtbot, group=group)
    act(page)
    assert page.asked == [expected]


def test_rendering_reports_nothing_and_shows_every_value(qtbot):
    page = _page(qtbot)
    for group, _ in theme.SETTINGS_GROUPS:
        page.show_group(group)
        page.render(OTHER, "Ashfall Keep")
        page.render(V, "Lantern Road")
    page.render(OTHER, "Ashfall Keep")
    assert page.asked == []
    assert (page.scale.label.text(), page.opacity.label.text()) == ("125%", "50%")
    assert (page.style_combo.currentData(), page.long_text.currentData()) == ("match", "shrink")
    assert [page.ocr[mode].currentData() for mode in ("one_shot", "live")] == ["rapid", "rapid"]
    assert page.ocr_scale.currentData() == 2.0 and page.notes.toPlainText() == "Tobin: nam."
    assert [w.isChecked() for w in (page.floating_button, page.save_history, page.save_pairs)] == [False] * 3
    page.show_group("translator")
    assert any("Ashfall Keep" in w.text() for w in page.findChildren(QLabel) if w.isVisible())


def test_choosing_the_shown_value_again_reports_nothing(qtbot):
    page = _page(qtbot, group="display")
    _choose(page.style_combo, "classic")
    _choose(page.ocr["live"], "windows")
    assert page.asked == []


def test_a_hand_edited_value_shows_the_nearest_step(qtbot):
    page = _page(qtbot, replace(V, opacity=0.85, ocr_scale=1.6, text_scale=1.1))
    assert (page.opacity.label.text(), page.scale.label.text(), page.ocr_scale.currentData()) == ("88%", "100%", 1.5)


def test_an_ocr_engine_missing_on_this_machine_is_listed_but_not_used(qtbot, monkeypatch):
    from app.ocr import engines

    monkeypatch.setattr(engines, "available", lambda name: name == "windows")
    page = _page(qtbot, OTHER, group="ocr")
    for combo in page.ocr.values():
        assert [combo.itemData(i) for i in range(combo.count())] == ["windows", "rapid"]
        assert combo.currentData() == "windows" and not combo.model().item(1).isEnabled()
    assert "Chưa có trong bản này" in page.ocr_note.text()


@pytest.mark.parametrize("change", [{"text_scale": 1.5}, {"opacity": 0.5}, {"style": "match"}, {"long_text_mode": "shrink"}])
def test_the_sample_shows_the_display_settings(qtbot, change):
    page = _page(qtbot, group="display")
    before = page.preview.grab().toImage()
    page.render(V, "Lantern Road")
    assert page.preview.grab().toImage() == before
    page.render(replace(V, **change), "Lantern Road")
    assert page.preview.grab().toImage() != before
    assert not page.preview.region_button.isVisible() and not page.preview.source_button.isVisible()


def test_the_hotkeys_are_only_shown(qtbot):
    page = _page(qtbot, group="hotkeys")
    shown = [w.text() for w in page.stack.currentWidget().findChildren(QLabel) if w.isVisible()]
    assert {*HOTKEYS, *HOTKEYS.values()} <= set(shown)


def test_the_update_group_has_the_version_and_the_button(qtbot):
    from app.build_info import BUILD_VERSION

    page = _page(qtbot, group="update")
    assert page.version_label.text() == f"Phiên bản {BUILD_VERSION}" and page.update_button.text() == "Kiểm tra cập nhật"
    page.set_update("Đang tải cập nhật… 40%", False)
    assert page.update_button.text() == "Đang tải cập nhật… 40%" and not page.update_button.isEnabled()


# ---- keys ------------------------------------------------------------------------------------------------------------
def _texts(page):
    return [getattr(w, name)() for w in page.findChildren((QLabel)) + page.findChildren(QLineEdit)
            + page.findChildren(QAbstractButton) for name in ("text", "accessibleName", "toolTip", "accessibleDescription")]


def test_one_key_field_stands_under_its_heading_for_every_provider(qtbot):
    page = _page(qtbot, group="keys")
    providers = [page.provider.itemData(i) for i in range(page.provider.count())]
    assert providers == ["gemini", "openai", "claude", "kaggle", "google"]
    assert page.provider.itemText(3) == "Custom server"
    for provider in providers:
        page.show_provider(provider)
        assert page.provider.currentData() == provider and page.key.isVisible()
        assert page.key.echoMode() == QLineEdit.Password
        assert page.url.isVisible() == (provider == "kaggle")
        assert page.model.isVisible() == page.limit.isVisible() == (provider != "google")
        assert page.provider.itemText(page.provider.currentIndex()) in page.privacy.text() and page.privacy.isVisible()
        assert page.delete_key.isEnabled() == (provider in V.saved_keys)
        assert ("Đã lưu" in page.key.placeholderText()) == (provider in V.saved_keys)
    assert "1234" in page.usage.text()


def test_a_saved_key_is_never_shown(qtbot):
    secret = "AIza-SECRET"
    page = _page(qtbot, on_read_key=lambda provider: secret, group="keys")
    _saving(page)
    page.key.setText(secret)
    page.save_keys_row.save_button.click()
    assert page.key.text() == "" and "Đã lưu" in page.key.placeholderText()
    assert not [text for text in _texts(page) if secret in text]


def test_only_the_keys_group_is_saved_with_its_button(qtbot):
    page = _page(qtbot, group="keys")
    page.show_provider("claude")
    assert not page.save_keys_row.save_button.isEnabled() and not page.unsaved()
    page.key.setText("  sk-ant-1\n")
    page.model.setCurrentText("claude-haiku-5-5")
    page.limit.setValue(2000)
    page.save_keys_row.save_button.click()
    assert page.asked == [("credentials_saved", replace(V, keys={"claude": "sk-ant-1"}, daily_limit=2000,
                                                        llm_models={"claude": "claude-haiku-5-5"}))]


def test_the_default_model_is_no_choice(qtbot):
    page = _page(qtbot, OTHER, group="keys")
    page.show_provider("gemini")
    assert page.model.currentText() == "gemini-4-neon"
    page.model.setCurrentText("gemini-3.8-flash")
    page.save_keys_row.save_button.click()
    assert page.asked[0][1].llm_models == {}


def test_a_hand_edited_limit_is_no_change(qtbot):
    page = _page(qtbot, replace(V, daily_limit=7), group="keys")
    assert not page.unsaved()
    page.key.setText("k")
    page.save_keys_row.save_button.click()
    assert page.asked[0][1].daily_limit == 7


def test_models_are_suggested_for_each_provider(qtbot):
    page = _page(qtbot, group="keys")
    for provider, name in (("gemini", "gemini-4-neon"), ("claude", "claude-haiku-5-5")):
        page.show_provider(provider)
        assert name in [page.model.itemText(i) for i in range(page.model.count())]


def test_what_is_being_typed_survives_other_changes(qtbot):
    page = _page(qtbot, group="keys")
    page.key.setText("half a k")
    page.model.setCurrentText("gemini-x")
    page.render(replace(OTHER, llm_models={}, saved_keys=("gemini",)), "Ashfall Keep")
    assert (page.key.text(), page.model.currentText(), page.limit.value()) == ("half a k", "gemini-x", 9000)
    assert page.asked == [] and page.unsaved()


@pytest.mark.parametrize("leave", ["group", "provider"])
@pytest.mark.parametrize("answer", ["Lưu", "Bỏ thay đổi", "Ở lại"])
def test_leaving_an_unsaved_key_asks(qtbot, leave, answer):
    page = _page(qtbot, group="keys")
    _saving(page)
    page.key.setText("AIza-1")
    if leave == "group":
        page.groups.buttons["data"].click()
    else:
        _choose(page.provider, "claude")
    assert page.current_group() == "keys" and page.provider.currentData() == "gemini" and _question(page) is not None
    assert "AIza" not in _question(page).text()
    _answer(page, answer)
    saved = [v.keys for name, v in page.asked]
    assert saved == ([{"gemini": "AIza-1"}] if answer == "Lưu" else [])
    stayed = page.current_group() == "keys" and page.provider.currentData() == "gemini"
    assert stayed == (answer == "Ở lại") and page.key.text() == ("AIza-1" if stayed else "")
    assert page.unsaved() == stayed


def test_a_key_that_could_not_be_saved_stays(qtbot):
    page = _page(qtbot, group="keys")
    _saving(page, refuse=True)
    page.key.setText("AIza-1")
    page.groups.buttons["data"].click()
    _answer(page, "Lưu")
    assert page.current_group() == "keys" and page.key.text() == "AIza-1" and page.unsaved()
    assert "Không lưu được" in page.save_keys_row.note.text()


def test_changes_can_be_dropped(qtbot):
    page = _page(qtbot, group="keys")
    page.key.setText("AIza-1")
    page.limit.setValue(3000)
    page.save_keys_row.discard_button.click()
    assert page.key.text() == "" and page.limit.value() == 50000 and not page.unsaved() and page.asked == []


@pytest.mark.parametrize("answer", ["Xóa khóa", "Không xóa"])
def test_deleting_a_saved_key_asks_and_takes_nothing_else_along(qtbot, answer):
    page = _page(qtbot, group="keys")
    _saving(page)
    page.key.setText("half a k")
    page.delete_key.click()
    assert page.asked == []
    _answer(page, answer)
    assert page.asked == ([("credentials_saved", replace(V, delete_keys=("gemini",)))] if answer == "Xóa khóa" else [])
    assert page.key.text() == "half a k" and page.delete_key.isEnabled() == (answer != "Xóa khóa")


@pytest.mark.parametrize("provider, box", [("google", "key"), ("claude", "key"), ("kaggle", "url")])
def test_a_provider_that_is_to_be_set_up_is_ready_to_be_typed(qtbot, provider, box):
    page = _page(qtbot, size=(900, 600))
    page.show_provider(provider)
    qtbot.waitUntil(getattr(page, box).hasFocus)
    assert page.current_group() == "keys" and page.provider.currentData() == provider
    assert not getattr(page, box).visibleRegion().isEmpty()


@pytest.mark.parametrize("typed", ["", "typed-key"])
def test_the_speed_test_uses_the_typed_key_or_the_saved_one(qtbot, monkeypatch, typed):
    calls = []

    def measure(provider, models, key, url):
        calls.append((provider, models, key, url))
        return [("google-nmt", 42, ["Bản dịch mẫu"], "")]

    monkeypatch.setattr("app.translate.benchmark.benchmark_models", measure)
    page = _page(qtbot, on_read_key=lambda provider: "saved-key" if provider == "google" else "", group="keys")
    page.show_provider("google")
    assert "google-nmt" in page.review.text()
    page.key.setText(typed)
    with qtbot.waitSignal(page.model_test_finished):
        page.test_button.click()
    assert calls == [("google", ("google-nmt",), typed or "saved-key", "")]
    assert "42 ms" in page.test_output.text() and "Bản tham chiếu" in page.test_output.text()
    page.key.clear()
    page.show_provider("openai")
    page.test_button.click()
    assert len(calls) == 1 and page.test_output.text() == "Nhập khóa API để chạy thử."


# ---- the notes about the game ------------------------------------------------------------------------------------------
def test_the_notes_are_saved_with_their_own_button(qtbot):
    page = _page(qtbot)
    _saving(page)
    assert page.notes.toPlainText() == "Mira: nữ." and not page.save_notes_row.save_button.isEnabled()
    page.notes.setPlainText("  Mira: nữ, thuyền trưởng. ")
    page.save_notes_row.save_button.click()
    assert page.asked == [("credentials_saved", replace(V, llm_notes="Mira: nữ, thuyền trưởng."))]
    assert not page.unsaved() and "Đã lưu" in page.save_notes_row.note.text()


def test_leaving_unsaved_notes_asks(qtbot):
    page = _page(qtbot)
    page.notes.setPlainText("Mới")
    page.show_group("display")
    assert page.current_group() == "translator"
    _answer(page, "Bỏ thay đổi")
    assert page.current_group() == "display" and page.notes.toPlainText() == "Mira: nữ."


def test_notes_with_only_other_spaces_make_room_for_the_next_game(qtbot):
    page = _page(qtbot)
    page.notes.setPlainText("Mira: nữ.  ")
    page.render(OTHER, "Ashfall Keep")
    assert page.notes.toPlainText() == "Tobin: nam."


# ---- a game whose settings could not be read ---------------------------------------------------------------------------
@pytest.mark.parametrize("group", ["translator", "display", "ocr"])
def test_defaults_are_not_shown_as_the_games_own_settings(qtbot, group):
    page = _page(qtbot, replace(V, game_read=False, llm_notes="", style=None), group=group)
    own = {"translator": [page.translator_picker, page.notes], "display": [page.style_combo], "ocr": [*page.ocr.values()]}
    assert not [w for w in own[group] if w.isVisible()]
    assert page.scale.isVisible() == (group == "display")  # what is not of the game goes on working
    notice = page.unread[group]
    assert notice.isVisible() and "Chưa đọc được" in notice.text.text()
    first = notice.text.text()
    notice.button.click()  # and it still cannot be read
    assert page.asked == [("read_again",)] and "Vẫn chưa đọc được" in notice.text.text()
    page.render(page._values, "Ashfall Keep")  # another game, for which nobody tried yet
    assert notice.text.text() == first
    page.render(V, "Lantern Road")
    assert all(w.isVisible() for w in own[group]) and not notice.isVisible()


# ---- history -------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("answer", ["Xóa", "Không xóa"])
@pytest.mark.parametrize("what", ["game", "all"])
def test_deleting_the_history_asks_first(qtbot, what, answer):
    page = _page(qtbot, group="data")
    _choose(page.history_game, "ash.exe")
    (page.clear_game if what == "game" else page.clear_all).click()
    assert page.asked == []
    if what == "game":
        assert "Ashfall Keep" in _question(page).text()
    _answer(page, answer)
    asked = [("clear_history", "ash.exe" if what == "game" else None)]
    assert page.asked == (asked if answer == "Xóa" else [])


def test_the_data_group_says_what_stays(qtbot):
    page = _page(qtbot, group="data")
    text = ("Xóa Lịch sử không xóa dữ liệu dịch (translations.jsonl, corrections.jsonl), bộ nhớ đệm và ngữ cảnh của mô "
            "hình qua mạng.")
    shown = [w.text() for w in page.findChildren(QLabel) if w.isVisible()]
    assert text in shown
    assert any("vào translations.jsonl" in t and "vào corrections.jsonl" in t for t in shown)  # what the switch covers


def test_only_providers_with_a_fallback_promise_one(qtbot):
    page = _page(qtbot, group="keys")
    for provider in ("gemini", "openai", "claude", "kaggle"):
        page.show_provider(provider)
        assert "tự dùng model trên máy" in page.privacy.text()
    page.show_provider("google")
    assert "model trên máy" not in page.privacy.text().replace("không tự đổi sang model trên máy", "")
    assert "app báo lỗi" in page.privacy.text() and "Google Dịch" in page.privacy.text()


@pytest.mark.parametrize("pending", ["", "Ashfall Keep"])
def test_the_page_says_whether_the_history_is_off_the_disk(qtbot, pending):
    left = [pending]
    page = _page(qtbot, group="data", pending_clears=lambda: left[0])
    _choose(page.history_game, "ash.exe")
    page.clear_game.click()
    _answer(page, "Xóa")
    page.show_group("ocr"), page.show_group("data")
    assert page.clear_note.text() == "Đang xóa…" and not page.clear_again_button.isVisible()
    assert not page.clear_all.isEnabled() and not page.clear_game.isEnabled()
    page.history_cleared()
    assert page.clear_all.isEnabled() and "Ashfall Keep" in page.clear_note.text() and page.clear_note.isVisible()
    assert ("chưa xóa được" in page.clear_note.text()) == page.clear_again_button.isVisible() == bool(pending)
    page.show_group("ocr"), page.show_group("data")
    assert page.clear_note.isVisible() == bool(pending)  # what was done is old; what is left still holds
    left[0] = ""  # reached the disk meanwhile
    page.show_group("ocr"), page.show_group("data")
    assert not page.clear_note.isVisible() and not page.clear_again_button.isVisible()


def test_trying_a_deletion_again_deletes_nothing_else(qtbot):
    page = _page(qtbot, group="data", pending_clears=lambda: "Ashfall Keep")
    page.clear_again_button.click()
    assert page.asked == [("clear_again",)] and not page.clear_all.isEnabled()


def test_trying_again_says_it_when_the_deletion_ended_by_itself_meanwhile(qtbot):
    left = ["Ashfall Keep"]
    page = _page(qtbot, group="data", pending_clears=lambda: left[0])
    assert page.clear_note.text().startswith("Lịch sử cũ của Ashfall Keep")  # Live may have added new sentences since
    left[0] = ""
    page.clear_again_button.click()
    assert page.asked == [] and page.clear_note.isVisible() and not page.clear_again_button.isVisible()
    assert page.clear_note.text() == "Đã xóa lịch sử của Ashfall Keep." and page.clear_all.isEnabled()


# ==== in the app ==========================================================================================================
def _file(tmp_path):
    return json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))


def _open(app, group=""):
    app.open_settings()
    if group:
        app._settings_page.show_group(group)
    return app._settings_page


def _sets(worker):
    return [job for job in worker.all_jobs if job.mode == "set_game"]


def test_a_display_choice_is_seen_saved_and_keeps_the_rest_of_the_file(qtbot, tmp_path):
    save_settings(tmp_path, {"later": {"x": 1}, "llm": {"models": {}, "live_models": {"gemini": "g"}}, "opacity": 0.8})
    app, *_ = _played(qtbot, tmp_path)
    page = _open(app, "display")
    before = page.preview.grab().toImage()
    page.scale.up.click()
    assert page.preview.grab().toImage() != before and app.config.overlay.text_scale == 1.25
    assert page.scale.label.text() == "125%" and app.window.home.scale_stepper.label.text() == "125%"
    assert _file(tmp_path) == {"later": {"x": 1}, "llm": {"models": {}, "live_models": {"gemini": "g"}}, "opacity": 0.8,
                               "text_scale": 1.25}


def test_every_app_wide_choice_is_applied_saved_and_there_again(qtbot, tmp_path):
    app, worker, *_ = _played(qtbot, tmp_path)
    scales = []
    worker.set_ocr_scale = scales.append
    page = _open(app, "display")
    page.opacity.down.click()
    _choose(page.long_text, "shrink")
    page.floating_button.click()
    assert app._floating_button is None
    page.show_group("ocr")
    _choose(page.ocr_scale, 2.0)
    page.show_group("data")
    page.save_history.click()
    page.save_pairs.click()
    assert scales == [2.0] and not app.history._enabled
    again, *_ = _live_app(qtbot, tmp_path, game())
    for a in (app, again):
        c = a.config
        assert (c.overlay.opacity, c.overlay.long_text, c.floating_button, c.ocr.upscale) == (0.88, "shrink", False, 2.0)
        assert (c.logging.save_history, c.logging.save_pairs) == (False, False)
    assert again._floating_button is None
    page.show_group("display")
    page.floating_button.click()
    app.window.hide()
    assert app._floating_button.isVisible()


@pytest.mark.parametrize("live", [False, True])
def test_a_display_choice_does_not_send_the_game_to_the_worker_again(qtbot, tmp_path, live):
    _saved(tmp_path, regions=[(0.0, 0.0, 0.5, 0.5)])
    app, worker, *_ = _played(qtbot, tmp_path)
    app._send_set_game(app._profile())
    if live:
        app.toggle_live()
    sent = len(_sets(worker))
    page = _open(app, "display")
    page.scale.up.click()
    page.opacity.down.click()
    _choose(page.long_text, "shrink")
    _choose(page.style_combo, "classic")
    page.floating_button.click()
    assert len(_sets(worker)) == sent and (not live or app.live.running and app.live.style == "classic")


def test_a_half_typed_key_is_not_written_with_another_choice(qtbot, tmp_path):
    app, *_ = _played(qtbot, tmp_path)
    page = _open(app, "keys")
    page.key.setText("half a k")
    page.model.setCurrentText("gemini-x")
    app.window.home.scale_changed.emit(1.25)
    app.set_save_pairs(False)
    assert page.key.text() == "half a k" and KeyStore(tmp_path).get("gemini") == ""
    assert "llm" not in _file(tmp_path)


def test_a_saved_key_reaches_the_worker_and_no_file_as_text(qtbot, tmp_path):
    app, worker, *_ = _played(qtbot, tmp_path)
    app.profiles.save(app._window_profile().with_translator("claude"))
    page = _open(app, "keys")
    assert page.provider.currentData() == "claude"  # the game's own
    page.key.setText("sk-ant-SECRET")
    page.model.setCurrentText("claude-haiku-5-5")
    page.limit.setValue(1000)
    page.save_keys_row.save_button.click()
    assert KeyStore(tmp_path).get("claude") == "sk-ant-SECRET" and "SECRET" not in json.dumps(_file(tmp_path))
    payload = _sets(worker)[-1].payload
    assert payload["provider"] == "claude" and "SECRET" not in str(payload)
    assert (payload["llm"]["model"], payload["llm"]["daily_limit"]) == ("claude-haiku-5-5", 1000)
    assert not page.unsaved() and "Đã lưu" in page.key.placeholderText()
    page.delete_key.click()
    _answer(page, "Xóa khóa")
    assert KeyStore(tmp_path).get("claude") == "" and worker.stopped[-1] is None
    assert _sets(worker)[-1].payload["provider"] == "local" and not page.delete_key.isEnabled()


def test_a_key_that_cannot_be_written_stays_typed(qtbot, tmp_path, monkeypatch):
    app, worker, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    page = _open(app, "keys")
    page.key.setText("AIza-1")
    sent = len(_sets(worker))
    with monkeypatch.context() as broken:
        broken.setattr(KeyStore, "set", _refuse)
        page.save_keys_row.save_button.click()
    assert page.key.text() == "AIza-1" and page.unsaved() and len(said) == 1 and "AIza" not in said[0]
    assert len(_sets(worker)) == sent
    page.save_keys_row.save_button.click()
    assert KeyStore(tmp_path).get("gemini") == "AIza-1" and not page.unsaved()


def test_a_key_that_cannot_be_deleted_goes_on_working(qtbot, tmp_path, monkeypatch):
    KeyStore(tmp_path).set("gemini", "AIza-1")
    app, worker, *_ = _played(qtbot, tmp_path)
    page = _open(app, "keys")
    page.delete_key.click()
    with monkeypatch.context() as broken:
        broken.setattr(KeyStore, "set", _refuse)
        _answer(page, "Xóa khóa")
    assert page.delete_key.isEnabled() and "Không xóa được" in page.save_keys_row.note.text()
    assert None not in worker.stopped  # nothing would send the game to the worker again


def test_models_saved_before_are_kept_when_the_page_could_not_read_them(qtbot, tmp_path):
    save_settings(tmp_path, {"llm": {"models": {"openai": "gpt-5"}, "kaggle_url": "https://a.test", "daily_limit": 9000}})
    app, *_ = _played(qtbot, tmp_path)
    with pytest.MonkeyPatch.context() as held:
        _hold(held, tmp_path / "settings.json")
        page = _open(app, "keys")
    page.show_provider("gemini")
    page.model.setCurrentText("gemini-x")
    page.save_keys_row.save_button.click()
    assert _file(tmp_path)["llm"] == {"models": {"openai": "gpt-5", "gemini": "gemini-x"}, "kaggle_url": "https://a.test",
                                      "daily_limit": 9000}


# ---- settings.json in trouble
def test_a_settings_file_that_cannot_be_read_is_not_saved_over(qtbot, tmp_path, monkeypatch):
    save_settings(tmp_path, {"private_models_repo": "me/private", "text_scale": 0.8})
    before = (tmp_path / "settings.json").read_bytes()
    app, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    page = _open(app, "display")
    changes = (lambda: page.scale.up.click(), lambda: page.opacity.down.click(), lambda: _choose(page.long_text, "shrink"),
               lambda: page.floating_button.click(), lambda: _choose(page.ocr_scale, 2.0))
    with monkeypatch.context() as held:
        _hold(held, tmp_path / "settings.json")
        for number, change in enumerate(changes, 1):
            change()
            assert len(said) == number and "Không lưu được" in said[-1]
    assert (tmp_path / "settings.json").read_bytes() == before
    c = app.config
    assert (c.overlay.text_scale, c.overlay.opacity, c.overlay.long_text, c.ocr.upscale) == (0.8, 0.94, "grow", 0.0)
    assert c.floating_button
    assert (page.scale.label.text(), page.opacity.label.text()) == ("80%", "94%")  # the true values again
    assert page.long_text.currentData() == "grow" and page.ocr_scale.currentData() == 0.0
    assert page.floating_button.isChecked()


@pytest.mark.parametrize("key, name", [("save_history", "Lưu lịch sử"), ("save_pairs", "Ghi dữ liệu dịch")])
def test_nothing_more_is_kept_when_off_cannot_be_saved(qtbot, tmp_path, monkeypatch, key, name):
    app, worker, *_ = _played(qtbot, tmp_path)
    pairs, said = [], []
    worker.set_save_pairs, app.notify = pairs.append, said.append
    page = _open(app, "data")
    box = getattr(page, key)
    assert not page.session_note.isVisible()
    with monkeypatch.context() as held:
        held.setattr("os.replace", _refuse)
        box.click()
        assert not box.isChecked() and getattr(app.config.logging, key) is False and len(said) == 1 and name in said[0]
        assert app.history._enabled == (key != "save_history") and pairs == ([False] if key == "save_pairs" else [])
        assert page.session_note.isVisible() and name in page.session_note.text() and "lại bật" in page.session_note.text()
        box.click()  # on again: it cannot be saved, so it stays off
        assert not box.isChecked() and getattr(app.config.logging, key) is False and "Không lưu được" in said[1]
        assert page.session_note.isVisible()
    box.click()
    assert box.isChecked() and not page.session_note.isVisible()
    box.click()
    assert _file(tmp_path)[key] is False and not page.session_note.isVisible() and len(said) == 2


def test_a_broken_settings_file_is_kept_beside_the_new_one(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"text_scale": 1.25,', encoding="utf-8")
    update_settings(tmp_path, lambda values: values.update(opacity=0.5))
    assert load_settings(tmp_path) == {"opacity": 0.5}
    assert (tmp_path / "settings.json.bad").read_text(encoding="utf-8") == '{"text_scale": 1.25,'


def test_a_failed_write_leaves_the_old_settings(tmp_path, monkeypatch):
    save_settings(tmp_path, {"text_scale": 1.25})
    with monkeypatch.context() as broken:
        broken.setattr("os.replace", _refuse)
        with pytest.raises(OSError):
            save_settings(tmp_path, {"text_scale": 1.5})
    assert load_settings(tmp_path) == {"text_scale": 1.25}


# ---- the game of the page
def test_choices_go_to_the_game_the_page_shows(qtbot, tmp_path):
    """Live runs on a.exe, b.exe is in front: the tray opens the settings of b.exe."""
    app, factory, _ = _live_a_foreground_b(qtbot, tmp_path)
    page = _open(app, "display")
    live, sent = app.live, len(_sets(factory.workers[0]))
    _choose(page.style_combo, "classic")
    page.show_group("ocr")
    _choose(page.ocr["live"], "rapid")
    page.show_group("translator")
    page.notes.setPlainText("Ghi chú của b")
    page.save_notes_row.save_button.click()
    store = ProfileStore(tmp_path / "profiles")
    a, b = store.get("a.exe"), store.get("b.exe")
    assert (b.style, b.live_ocr, b.llm_notes) == ("classic", "rapid", "Ghi chú của b")
    assert (a.style, a.live_ocr, a.llm_notes) == ("match", "auto", "")
    assert app.live is live and app.live.running and {j.payload["game"] for j in _sets(factory.workers[0])[sent:]} <= {"a.exe"}
    assert (page.style_combo.currentData(), page.ocr["live"].currentData()) == ("classic", "rapid")


def test_the_tray_opens_the_settings_of_the_game_in_front(qtbot, tmp_path):
    app, *_ = _live_a_foreground_b(qtbot, tmp_path)
    page = app._settings_page
    app.window.nav.buttons["settings"].click()
    assert app._settings_profile.id == "a.exe"  # the window follows Live
    page.notes.setPlainText("Đang gõ cho a")
    app.open_settings()
    assert app._settings_profile.id == "a.exe" and _question(page) is not None
    _answer(page, "Ở lại")
    assert app._settings_profile.id == "a.exe" and page.notes.toPlainText() == "Đang gõ cho a"
    app.open_settings()
    _answer(page, "Lưu")
    assert app._settings_profile.id == "b.exe" and page.notes.toPlainText() == ""
    assert ProfileStore(tmp_path / "profiles").get("a.exe").llm_notes == "Đang gõ cho a"
    assert any("Other Game" in w.text() for w in page.findChildren(QLabel) if w.isVisible())


def test_a_typed_key_does_not_hold_back_another_game(qtbot, tmp_path):
    app, *_ = _live_a_foreground_b(qtbot, tmp_path)
    app.window.nav.buttons["settings"].click()
    page = app._settings_page
    page.show_group("keys")
    page.key.setText("half a k")
    app.open_settings()
    assert _question(page) is None and app._settings_profile.id == "b.exe" and page.key.text() == "half a k"


def test_going_away_and_back_keeps_what_was_typed(qtbot, tmp_path):
    app, *_ = _played(qtbot, tmp_path)
    page = _open(app)
    page.notes.setPlainText("Đang gõ")
    app.window.nav.buttons["home"].click()
    app.set_text_scale(1.25)
    app.window.nav.buttons["settings"].click()
    assert page.notes.toPlainText() == "Đang gõ" and page.scale.label.text() == "125%" and _question(page) is None


# ---- a profile in trouble
def _in_trouble(qtbot, tmp_path):
    _saved(tmp_path, overrides={"Old.": "Cũ."}, llm_notes="Mira: nữ.", style="classic", one_shot_ocr="rapid",
           live_ocr="rapid")
    app, worker, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    return app, worker, said, tmp_path / "profiles" / "game.exe.json"


@pytest.mark.parametrize("group, change, shown", [
    ("display", lambda p: _choose(p.style_combo, "match"), lambda p: p.style_combo.currentData() == "classic"),
    ("ocr", lambda p: _choose(p.ocr["live"], "windows"), lambda p: p.ocr["live"].currentData() == "rapid"),
    ("ocr", lambda p: _choose(p.ocr["one_shot"], "windows"), lambda p: p.ocr["one_shot"].currentData() == "rapid"),
    ("translator", lambda p: _choose(p.translator_picker.combo, ("vinai", "")),
     lambda p: p.translator_picker.combo.currentData() == ("local", "opus-mt-en-vi")),
], ids=["style", "live ocr", "one-shot ocr", "translator"])
@pytest.mark.parametrize("trouble", ["read", "write"])
def test_a_choice_that_cannot_be_saved_is_told_and_taken_back(qtbot, tmp_path, monkeypatch, group, change, shown, trouble):
    app, worker, said, path = _in_trouble(qtbot, tmp_path)
    page = _open(app, group)
    before = path.read_bytes()
    with monkeypatch.context() as held:
        if group == "translator":
            held.setattr(app, "_unusable", lambda *args: "")
            change = lambda p: p.translator_picker.chosen.emit("firefox", "")
        if trouble == "read":
            _hold(held, path)
        else:
            held.setattr("os.replace", _refuse)
        change(page)
        assert shown(page) and page.notes.toPlainText() == "Mira: nữ."
    assert path.read_bytes() == before and len(said) == 1 and "Không lưu được" in said[0]


def test_notes_that_cannot_be_saved_stay_on_the_page(qtbot, tmp_path, monkeypatch):
    app, worker, said, path = _in_trouble(qtbot, tmp_path)
    page = _open(app)
    before = path.read_bytes()
    page.notes.setPlainText("Tobin: nam.")
    with monkeypatch.context() as held:
        _hold(held, path)
        page.save_notes_row.save_button.click()
        assert page.notes.toPlainText() == "Tobin: nam." and page.unsaved()
        assert "Không lưu được" in page.save_notes_row.note.text()
    assert path.read_bytes() == before and len(said) == 1 and "Tobin" not in said[0]
    page.save_notes_row.save_button.click()
    now = ProfileStore(tmp_path / "profiles").get("game.exe")
    assert (now.llm_notes, now.overrides, now.style) == ("Tobin: nam.", {"Old.": "Cũ."}, "classic") and not page.unsaved()
    assert _sets(worker)[-1].payload["llm"]["notes"] == "Tobin: nam."


def test_a_page_opened_without_the_profile_says_so_and_reads_it_again(qtbot, tmp_path, monkeypatch):
    app, worker, said, path = _in_trouble(qtbot, tmp_path)
    before = path.read_bytes()
    with monkeypatch.context() as held:
        _hold(held, path)
        page = _open(app)
        notice = page.unread["translator"]
        assert notice.isVisible() and not page.notes.isVisible() and not page.translator_picker.isVisible()
        notice.button.click()
        assert notice.isVisible()
        page.show_group("keys")  # what is not of the game is saved, and nobody complains about the game
        page.key.setText("AIza-1")
        page.save_keys_row.save_button.click()
        page.show_group("display")
        page.scale.up.click()
        assert said == [] and KeyStore(tmp_path).get("gemini") == "AIza-1" and _file(tmp_path)["text_scale"] == 1.25
        page.show_group("translator")
    notice.button.click()
    assert not notice.isVisible() and page.notes.toPlainText() == "Mira: nữ." and page.style_combo.currentData() == "classic"
    assert path.read_bytes() == before


def test_a_profile_out_of_reach_for_a_moment_changes_nothing_on_the_open_page(qtbot, tmp_path, monkeypatch):
    app, _, said, path = _in_trouble(qtbot, tmp_path)
    page = _open(app)
    with monkeypatch.context() as held:
        _hold(held, path)
        app.refresh_window()
        assert page.notes.isVisible() and page.notes.toPlainText() == "Mira: nữ." and said == []


# ---- history
def test_deleting_the_history_deletes_only_that(qtbot, tmp_path):
    app, *_ = _played(qtbot, tmp_path)
    (tmp_path / "translations.jsonl").write_text("{}\n", encoding="utf-8")
    _add(app.history, ("Hello.", "Xin chào."), game="game.exe")
    _add(app.history, ("Ash falls.", "Tro rơi."), game="ash.exe")
    app.history.flush()
    app.refresh_window()
    page = _open(app, "data")
    assert [page.history_game.itemData(i) for i in range(page.history_game.count())] == ["ash.exe", "game.exe"]
    _choose(page.history_game, "game.exe")
    page.clear_game.click()
    _answer(page, "Xóa")
    qtbot.waitUntil(page.clear_all.isEnabled)
    assert "Đã xóa" in page.clear_note.text()
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["ash.exe.jsonl"]
    assert [page.history_game.itemData(i) for i in range(page.history_game.count())] == ["ash.exe"]
    page.clear_all.click()
    _answer(page, "Xóa")
    qtbot.waitUntil(page.clear_all.isEnabled)
    assert list((tmp_path / "history").iterdir()) == [] and app.history.games() == []
    assert not page.clear_game.isEnabled() and (tmp_path / "translations.jsonl").exists()
    app.window.nav.buttons["home"].click()
    assert app.window.home.recent_list.entries() == []


def test_a_history_file_that_cannot_be_deleted_is_told_and_tried_again(qtbot, tmp_path, monkeypatch):
    app, *_ = _played(qtbot, tmp_path)
    said = []
    app.notify = said.append
    for game_id in ("game.exe", "ash.exe"):
        _add(app.history, ("Hello.", "Xin chào."), game=game_id)
    app.history.flush()
    page = _open(app, "data")
    _choose(page.history_game, "ash.exe")
    with monkeypatch.context() as held:
        held.setattr("app.history._replace", _refuse)
        page.clear_game.click()
        _answer(page, "Xóa")
        qtbot.waitUntil(page.clear_all.isEnabled)
        for number in (1, 2):
            assert "chưa xóa được" in page.clear_note.text() and "ash.exe" in page.clear_note.text()
            assert len(said) == number and "ash.exe" in said[-1]
            if number == 1:
                page.clear_again_button.click()  # still in the way
                qtbot.waitUntil(page.clear_all.isEnabled)
    assert page.history_game.currentData() == "game.exe"  # the next one stands there now
    page.clear_again_button.click()
    qtbot.waitUntil(page.clear_all.isEnabled)
    assert "Đã xóa" in page.clear_note.text() and "ash.exe" in page.clear_note.text() and len(said) == 2
    assert not page.clear_again_button.isVisible()
    assert [p.name for p in (tmp_path / "history").iterdir()] == ["game.exe.jsonl"]
    assert [e.source for e in app.history.entries("game.exe")] == ["Hello."]


# ---- quitting
@pytest.fixture
def quitting(qtbot, tmp_path, monkeypatch):
    import app.main as m

    app, *_ = _played(qtbot, tmp_path)
    done = []
    monkeypatch.setattr(m.QApplication, "quit", staticmethod(lambda: done.append("quit")))
    yield app, done
    app._quit_now()


@pytest.mark.parametrize("what", ["key", "notes"])
@pytest.mark.parametrize("answer", ["Lưu", "Bỏ thay đổi", "Ở lại"])
def test_quitting_asks_about_what_was_typed(quitting, tmp_path, what, answer):
    app, done = quitting
    page = _open(app, "keys" if what == "key" else "translator")
    if what == "key":
        page.key.setText("AIza-1")
    else:
        page.notes.setPlainText("Mira: nữ.")
    app.window.show_page("home")
    app.window.hide()
    app.quit()
    assert done == [] and page.isVisible() and _question(page) is not None
    _answer(page, answer)
    assert done == ([] if answer == "Ở lại" else ["quit"]) and page.unsaved() == (answer == "Ở lại")
    profile = ProfileStore(tmp_path / "profiles").get("game.exe")
    saved = KeyStore(tmp_path).get("gemini") if what == "key" else profile.llm_notes if profile else ""
    assert bool(saved) == (answer == "Lưu")


def test_quitting_asks_about_the_settings_and_then_about_the_history(quitting):
    app, done = quitting
    _add(app.history, ("Hello.", "Xin chào."), game="game.exe")
    app.edit_last()
    app._history_page.edit.setPlainText("Đang gõ")
    _open(app).notes.setPlainText("Đang gõ")
    app._settings_page.groups.findChildren(QPushButton)[-1].click()  # "Thoát"
    _answer(app._settings_page, "Bỏ thay đổi")
    assert done == [] and app._history_page.isVisible() and _question(app._history_page) is not None
    _answer(app._history_page, "Bỏ thay đổi")
    assert done == ["quit"]
