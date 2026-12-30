"""One translator per game, for one-shot and Live alike, and always clear whether it works offline or online."""
import json
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from app.gui.worker import Job
from app.pipeline import Segment
from app.profiles import Profile, ProfileStore
from app.text.postprocess import Paragraph
from app.translate.catalog import CatalogItem
from app.translate.providers import NAMES, TranslatorStatus, kind
from fakes import FakeTranslator
from test_app import FakeCaptureBackend, _app, _committed_source, _selected_monitor_live, game
from test_history_page import _answer
from test_worker_modes import IMG, _wait, run_worker  # noqa: F401 (a fixture)

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"
OFFLINE_LINE = "Dịch ngay trên máy, chữ không gửi đi đâu."
DEFAULT = "opus-mt-en-vi"


# ---- the profile --------------------------------------------------------------------------------------------
def test_every_translator_is_offline_or_online():
    assert {name for name in NAMES if kind(name) == "offline"} == {"local", "firefox", "hy-mt", "hy-mt3"}
    assert kind("kaggle") == "online"  # Custom server: another computer, wherever it stands


def test_with_translator_changes_both_modes_and_forgets_the_old_model():
    p = Profile("g", engine="local", model="vinai-en2vi", live_ocr="rapid")
    moved = p.with_translator("gemini")
    assert moved.translator() == ("gemini", "")  # no Marian id sent to Gemini
    assert p.translator() == ("local", "vinai-en2vi") and moved.ocr_for("live") == "rapid"
    assert p.with_translator("gemini", "gemini-4-neon").translator() == ("gemini", "gemini-4-neon")
    data = moved.to_json()
    assert (data["one_shot_provider"], data["live_provider"], data["engine"]) == ("gemini",) * 3


def test_reading_an_old_profile_does_not_rewrite_it(tmp_path):
    path = tmp_path / "g.json"
    text = json.dumps({"id": "g", "one_shot_provider": "gemini", "live_provider": "local", "live_model": "vinai-en2vi"})
    path.write_text(text, encoding="utf-8")
    store = ProfileStore(tmp_path)
    assert store.get("g").translator() == ("local", "vinai-en2vi")
    store.all()
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("case", json.loads((FIXTURES / "translator_catalog" / "status.json").read_text(encoding="utf-8")),
                         ids=lambda c: c["name"])
def test_status_label(case):
    status = TranslatorStatus(case["kind"], case["translator"], case["fallback"], case["reason"])
    assert (status.label, status.note, status.line) == (case["label"], case["note"], case["line"])


# ---- the picker ---------------------------------------------------------------------------------------------
ITEMS = [
    CatalogItem("local", DEFAULT, "offline", DEFAULT, "installed", "Đã tải · Đang dùng", True),
    CatalogItem("local", "vinai-en2vi", "offline", "vinai-en2vi", "missing", "Chưa tải · 300 MB"),
    CatalogItem("firefox", "", "offline", "Firefox Translations", "installed", "Đã tải"),
    CatalogItem("gemini", "gemini-3.8-flash", "online", "Gemini · gemini-3.8-flash", "no_key", "Chưa có khóa API"),
    CatalogItem("claude", "claude-opus-5-5", "online", "Claude · claude-opus-5-5", "ready", "Đã có khóa"),
]
TARGETS = {"offline": ("local", DEFAULT), "online": ("claude", "claude-opus-5-5")}


@pytest.fixture
def picker(qtbot):
    from app.gui.widgets import TranslatorPicker

    w = TranslatorPicker()
    qtbot.addWidget(w)
    w.events = []
    w.chosen.connect(lambda *a: w.events.append(("chosen", *a)))
    w.setup_requested.connect(lambda *a: w.events.append(("setup", *a)))
    w.render(ITEMS, ("local", DEFAULT), "offline", TARGETS)
    return w


def _rows(picker):
    return [picker.combo.itemData(i) for i in range(picker.combo.count())]


def _pick(picker, choice):
    row = _rows(picker).index(choice)
    picker.combo.setCurrentIndex(row)
    picker.combo.activated.emit(row)


def test_picker_lists_one_kind_and_says_where_the_text_goes(picker):
    assert _rows(picker) == [("local", DEFAULT), ("local", "vinai-en2vi"), ("firefox", "")]
    assert picker.kinds.value() == "offline" and picker.combo.currentData() == ("local", DEFAULT)
    assert picker.line.text() == OFFLINE_LINE and not picker.line_icon.pixmap().isNull()
    picker.render(ITEMS, ("claude", "claude-opus-5-5"), "online", TARGETS)
    assert [p for p, _ in _rows(picker)] == ["gemini", "claude"]
    assert picker.line.text() == "Chữ trong game được gửi tới Claude."
    assert picker.events == []  # render never chooses


@pytest.mark.parametrize("reason, line", [
    ("chưa có khóa API", "Hiện chưa gửi: chưa có khóa API."),
    ("đã tới giới hạn hôm nay", "Hiện chưa gửi: đã tới giới hạn hôm nay."),
    ("không kết nối được", "App vẫn thử gửi chữ tới Gemini ở câu sau; lỗi thì dịch trên máy."),
])
def test_picker_says_whether_text_is_sent_and_the_badge_what_stands_in(picker, qtbot, reason, line):
    from app.gui.widgets import TranslatorBadge

    status = TranslatorStatus("online", "Gemini", DEFAULT, reason)
    picker.render(ITEMS, ("gemini", "gemini-3.8-flash"), "online", TARGETS, status)
    badge = TranslatorBadge()
    qtbot.addWidget(badge)
    badge.show_status(status)
    assert picker.line.text() == line and line not in badge.note.text()  # said once on the page
    assert line in badge.accessibleName()  # which may be heard alone
    assert badge.label.text() == "Tạm dùng ngoại tuyến" and DEFAULT in badge.note.text()


def test_picker_reports_a_choice_and_shows_only_what_the_app_confirms(picker):
    _pick(picker, ("firefox", ""))
    assert picker.events == [("chosen", "firefox", "")]
    assert picker.combo.currentData() == ("local", DEFAULT)  # until the app renders the new choice
    _pick(picker, ("local", "vinai-en2vi"))
    assert picker.events[-1] == ("setup", "local", "vinai-en2vi")
    assert picker.combo.currentData() == ("local", DEFAULT)


def test_the_segment_goes_to_its_target(picker, qtbot):
    picker.show()
    picker.kinds.buttons["online"].click()
    assert picker.events == [("chosen", "claude", "claude-opus-5-5")] and picker.kinds.value() == "offline"
    picker.render(ITEMS, ("local", DEFAULT), "offline", {**TARGETS, "online": ("gemini", "gemini-3.8-flash")})
    qtbot.keyClick(picker.kinds.buttons["offline"], Qt.Key_Right)
    assert picker.events[-1] == ("setup", "gemini", "gemini-3.8-flash") and picker.kinds.value() == "offline"
    assert len(picker.events) == 2


def test_a_closed_select_opens_with_the_arrow_keys_instead_of_choosing(picker, qtbot):
    picker.show()
    qtbot.keyClick(picker.combo, Qt.Key_Down)
    assert picker.events == [] and picker.combo.view().isVisible()
    picker.combo.hidePopup()


def test_picker_names_and_status_lines_reach_a_screen_reader(picker):
    assert picker.kinds.accessibleName() and "goại tuyến" in picker.combo.accessibleName()
    assert "Chưa tải · 300 MB" in picker.combo.itemData(1, Qt.AccessibleTextRole)
    captions = [label.text() for label in picker.findChildren(QLabel)]
    assert "Model" in captions  # the caption above the select


def test_a_download_tick_does_not_rebuild_the_open_list(picker):
    model = picker.combo.model()
    removed = []
    model.rowsRemoved.connect(lambda *a: removed.append(a))
    model.modelReset.connect(lambda: removed.append("reset"))
    items = [replace(item, state="downloading", status="Đang tải 7%") if item.model == "vinai-en2vi" else item
             for item in ITEMS]
    picker.render(items, ("local", DEFAULT), "offline", TARGETS)
    from app.gui.model_choices import STATUS_ROLE

    assert picker.combo.itemData(1, STATUS_ROLE) == "Đang tải 7%" and removed == []


# ---- the app ------------------------------------------------------------------------------------------------
@pytest.fixture
def app(qtbot, tmp_path):
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=FakeCaptureBackend())
    factory.workers[0].ready.emit()
    yield app
    app.selected_capture.shutdown()


def _key(tmp_path, provider, key="k-1"):
    from app.secrets import KeyStore

    KeyStore(tmp_path).set(provider, key)


def _settings(tmp_path):
    path = tmp_path / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _set_games(app):
    return [job.payload for job in app.worker.all_jobs if job.mode == "set_game"]


def _choice(app):
    return app._window_profile().translator()


def test_one_choice_is_sent_for_both_modes(app, tmp_path):
    _key(tmp_path, "gemini")
    app.select_translator("gemini", "gemini-4-neon")
    payload = _set_games(app)[-1]
    assert payload["provider"] == "gemini" and payload["llm"]["model"] == "gemini-4-neon"
    assert not {"providers", "local_models", "provider_llm", "engine"} & set(payload)
    assert "live_model" not in payload["llm"]


def test_saved_live_models_are_ignored_but_not_deleted(qtbot, tmp_path):
    from app.gui.settings_dialog import save_settings

    live = {"gemini": "gemini-3.5-flash-lite"}
    save_settings(tmp_path, {"model": "vinai-en2vi", "llm": {"models": {}, "live_models": live, "later": 1}})
    _key(tmp_path, "gemini")
    app, *_ = _app(qtbot, tmp_path=tmp_path, capture_backend=FakeCaptureBackend())
    app.select_translator("gemini", "")
    assert "gemini-3.5-flash-lite" not in str(_set_games(app)[-1])
    app.open_settings()
    page = app._settings_page
    page.show_group("keys")
    page.limit.setValue(2000)
    page.save_keys()
    saved = _settings(tmp_path)
    assert saved["llm"]["live_models"] == live and saved["llm"]["later"] == 1 and saved["llm"]["daily_limit"] == 2000
    assert saved["model"] == "vinai-en2vi"  # the default model is no setting any more: what was saved stays
    app.selected_capture.shutdown()


def test_online_without_any_key_stays_offline_and_opens_the_key_field(app, tmp_path):
    app.window.home.translator_picker.kinds.buttons["online"].click()
    assert _choice(app) == ("local", "") and app.window.home.translator_picker.kinds.value() == "offline"
    page = app._settings_page
    assert page.provider.currentData() == "gemini" and page.key.isVisible()
    page.key.setText("AIza-1")
    page.save_keys()
    assert _choice(app) == ("local", "")  # set up, but never switched on silently
    app.window.home.translator_picker.kinds.buttons["online"].click()
    assert _choice(app)[0] == "gemini"


def test_the_segment_returns_to_the_last_choice_of_each_kind(app, tmp_path, monkeypatch):
    monkeypatch.setattr(app, "_model_ready", lambda model_id: True)
    _key(tmp_path, "gemini"), _key(tmp_path, "claude")
    kinds = app.window.home.translator_picker.kinds
    app.select_translator("local", "vinai-en2vi")
    kinds.buttons["online"].click()
    assert _choice(app)[0] == "gemini"  # none chosen before: the first with a key
    app.select_translator("claude", "claude-haiku-5-5")
    kinds.buttons["offline"].click()
    assert _choice(app) == ("local", "vinai-en2vi")
    kinds.buttons["online"].click()
    assert _choice(app) == ("claude", "claude-haiku-5-5")
    assert _settings(tmp_path)["last_translator"] == {"offline": ["local", "vinai-en2vi"],
                                                      "online": ["claude", "claude-haiku-5-5"],
                                                      "local": ["local", "vinai-en2vi"]}
    kinds.buttons["offline"].click()
    _key(tmp_path, "claude", "")  # its key is gone: the first that still has one
    app.refresh_window()
    kinds.buttons["online"].click()
    assert _choice(app)[0] == "gemini"


@pytest.mark.parametrize("broken", [5, {"offline": "local"}, {"offline": ["gemini", ""], "online": ["babelfish", 3]}])
def test_a_broken_last_translator_is_ignored(app, tmp_path, broken):
    from app.gui.settings_dialog import save_settings

    save_settings(tmp_path, {"last_translator": broken})
    _key(tmp_path, "openai")
    app.refresh_window()
    app.window.home.translator_picker.kinds.buttons["online"].click()
    assert _choice(app)[0] == "openai"
    app.window.home.translator_picker.kinds.buttons["offline"].click()
    assert _choice(app)[0] == "local"


def test_a_translator_that_is_not_downloaded_opens_the_model_page(app, monkeypatch):
    from app.translate import assets

    monkeypatch.setattr(assets, "hy_mt_ready", lambda data_dir, provider="hy-mt": False)
    before = _choice(app)
    app.select_translator("hy-mt", "")
    page = app._models_page
    assert page.isVisible() and page._target == ("hy-mt", "")  # its row
    assert _choice(app) == before and not app._downloads  # neither chosen nor downloaded without being asked


def test_status_says_what_really_translates(app, tmp_path):
    worker = app.worker
    assert app.translator_status() == TranslatorStatus("offline", DEFAULT)
    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    assert app.translator_status() == TranslatorStatus("online", "Gemini")
    worker.fallback.emit("live", "Gemini", DEFAULT, "không kết nối được")
    worker.used.emit("live", "Windows OCR", DEFAULT)
    assert app.translator_status() == TranslatorStatus("online", "Gemini", DEFAULT, "không kết nối được")
    badge = app.window.home.translator_badge
    assert badge.label.text() == "Tạm dùng ngoại tuyến"
    tries = "App vẫn thử gửi chữ tới Gemini ở câu sau; lỗi thì dịch trên máy."
    assert badge.note.text() == f"Đang dùng {DEFAULT}. Gemini: không kết nối được."
    assert app.window.home.translator_picker.line.text() == tries
    worker.used.emit("live", "Windows OCR", "")  # Live read the screen: says nothing about the translator
    assert app.translator_status().fallback == DEFAULT
    worker.used.emit("one_shot", "Windows OCR", "Gemini")  # e.g. a line it translated earlier, from the cache
    assert app.translator_status().fallback == DEFAULT
    worker.translator_works.emit("Gemini")
    assert app.translator_status() == TranslatorStatus("online", "Gemini")
    assert badge.label.text() == "Trực tuyến · Gemini" and badge.note.isHidden()


def test_a_choice_without_its_key_says_so_before_anything_ran(app):
    app.profiles.save(app._window_profile().with_translator("claude"))
    app.refresh_window()
    assert app.translator_status() == TranslatorStatus("online", "Claude", DEFAULT, "chưa có khóa API")


def test_reports_of_the_translator_before_the_choice_are_ignored(app, tmp_path):
    _key(tmp_path, "gemini")
    app.worker.answers = False  # the worker is still busy with a job of the old choice
    app.select_translator("gemini", "")
    app.worker.fallback.emit("live", "Gemini", DEFAULT, "quá thời gian")
    app.worker.used.emit("live", "Windows OCR", "Old")
    assert app.translator_status() == TranslatorStatus("online", "Gemini")
    app.worker.job_done.emit(app._set_game_job, [])
    app.worker.fallback.emit("live", "Gemini", DEFAULT, "quá thời gian")
    app.worker.answers = False
    app._worker_game = None
    app._send_set_game(app._window_profile())
    app.worker.translator_works.emit("Gemini")  # an older job as well
    assert app.translator_status().fallback == DEFAULT


def test_a_wrong_key_is_said_until_the_game_is_sent_again(app, tmp_path):
    from app.secrets import KeyStore

    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")

    def refused():
        app.worker.fallback.emit("live", "Gemini", DEFAULT, "sai khóa API")
        assert app.window.home.translator_picker.line.text() == "Hiện chưa gửi: sai khóa API."

    refused()
    app._send_set_game(app._window_profile())  # as each job does: the worker has the game already
    assert app.translator_status().reason == "sai khóa API"
    app._worker_game = None
    app._send_set_game(app._window_profile())  # e.g. new corrections: the next sentence is sent again, so the line says it
    assert app.window.home.translator_picker.line.text() == "Chữ trong game được gửi tới Gemini."
    refused()
    before = len(_set_games(app))
    app.open_settings()
    app._settings_page.show_group("keys")
    app._settings_page.key.setText("k")
    app._settings_page.save_keys()
    assert len(_set_games(app)) == before + 1  # the same key saved again
    assert app.translator_status() == TranslatorStatus("online", "Gemini")


def test_the_daily_limit_is_told_before_anything_ran_and_ends_with_the_day(app, tmp_path):
    from app.usage import Usage

    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    limit = app._llm_settings()["daily_limit"]
    Usage(tmp_path).add(limit)
    app.refresh_window()
    line = "Hiện chưa gửi: đã tới giới hạn hôm nay."
    assert app.window.home.translator_picker.line.text() == line
    assert app.window.home.translator_badge.note.text() == f"Đang dùng {DEFAULT} thay cho Gemini."
    app.worker.fallback.emit("live", "Gemini", DEFAULT, "đã tới giới hạn hôm nay")
    (tmp_path / "usage.json").write_text(json.dumps({"date": "2000-01-01", "chars": limit}), encoding="utf-8")
    app.refresh_window()  # a new day: the next sentence is sent
    assert app.window.home.translator_picker.line.text() == "Chữ trong game được gửi tới Gemini."


@pytest.mark.parametrize("resend", [True, False])
def test_history_names_what_ran_whatever_was_sent_to_the_worker_meanwhile(app, tmp_path, resend):
    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    p, recorded = app._window_profile(), []
    app.history.add = lambda *row: recorded.append(row)
    if resend:  # an OCR change, a saved term or a finished download, while the one-shot runs
        app.worker.answers = False
        app._worker_game = None
        app._send_set_game(p)
    app._one_shots[900] = p.id, {}
    app._region_job, app._region_rect = 900, (0, 0, 10, 10)
    from app.gui.overlay import ResultOverlay

    app.region_overlay = ResultOverlay(app.config.overlay)
    app.worker.used.emit("one_shot", "Windows OCR", DEFAULT)  # Gemini could not be reached
    app.worker.job_done.emit(900, [Segment("text", "Hi.", "Chào.", (0, 0, 9, 9), sentences=(("Hi.", "Chào."),))])
    assert [row[3] for row in recorded] == [DEFAULT]


def test_going_offline_stops_the_worker_also_for_a_game_that_is_not_in_the_window(app, tmp_path):
    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    played = app._window_profile()
    other = Profile("other.exe").with_translator("gemini")
    app.profiles.save(other)
    app._worker_game = None
    app._send_set_game(other)  # the worker is on it, the window is not
    before = len(_set_games(app))
    app.select_translator("local", "", game="other.exe")
    assert [(g["game"], g["provider"]) for g in _set_games(app)[before:]] == [("other.exe", "local")]
    assert app.worker.stopped == [played.id, "other.exe"]
    app.select_translator("claude", "", game="other.exe")  # not usable: nothing changes, nothing is told
    assert app.worker.stopped == [played.id, "other.exe"]
    app._send_set_game(played)
    app.profiles.save(other)
    before = len(_set_games(app))
    app.select_translator("local", "", game="other.exe")  # an older job of it may still run
    assert app.worker.stopped[-1] == "other.exe" and len(_set_games(app)) == before


def test_going_offline_leaves_no_translating_message(app, tmp_path):
    from app.main import TRANSLATING

    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    app._capture_status(TRANSLATING)
    app.select_translator("local", "")
    assert TRANSLATING not in app.window.home.status_label.text()


def test_a_deleted_key_stops_every_job(app, tmp_path):
    from app.secrets import KeyStore

    _key(tmp_path, "gemini")
    app.select_translator("gemini", "")
    app.open_settings()
    page = app._settings_page
    page.show_group("keys")
    page.delete_key.click()
    assert app.worker.stopped == [app._window_profile().id]
    _answer(page, "Xóa khóa")
    assert app.worker.stopped[-1] is None and _set_games(app)[-1]["provider"] == "local"


def test_changing_the_translator_while_live_runs(qtbot, tmp_path):
    app, _, source = _selected_monitor_live(qtbot, tmp_path)
    _key(tmp_path, "gemini")
    first, played = app.live, app._live_game
    app.select_translator("gemini", "")
    assert app.live is not first and app.live.running and not first.running and app._live_game == played
    assert _set_games(app)[-1]["provider"] == "gemini" and _set_games(app)[-1]["game"] == played
    assert app.profiles.get(played).translator() == ("gemini", "")
    recorded = []
    app.history.add = lambda *row: recorded.append(row)
    app.live._on_sentence("Hi.", "Chào.", "text")
    assert (recorded[0][0], recorded[0][3]) == (played, "Gemini")
    app.stop_live()
    source.shutdown()


def test_fallback_model_is_the_last_on_device_choice_when_it_is_ready(app, tmp_path, monkeypatch):
    ready = {DEFAULT, "vinai-en2vi"}
    monkeypatch.setattr(app, "_model_ready", lambda model_id: model_id in ready)
    _key(tmp_path, "gemini")
    app.select_translator("local", "vinai-en2vi")
    app.select_translator("gemini", "")
    assert _set_games(app)[-1]["local_model"] == "vinai-en2vi"
    ready.remove("vinai-en2vi")
    app._worker_game = None
    app._send_set_game(app._window_profile())
    assert _set_games(app)[-1]["local_model"] == ""  # "" = the default model


def test_fallback_model_survives_another_offline_translator(app, tmp_path, monkeypatch):
    from app.translate import assets

    monkeypatch.setattr(app, "_model_ready", lambda model_id: True)
    monkeypatch.setattr(assets, "hy_mt_ready", lambda data_dir, provider="hy-mt": True)
    app.select_translator("local", "vinai-en2vi")
    app.select_translator("hy-mt3", "")
    assert _choice(app) == ("hy-mt3", "")
    assert _set_games(app)[-1]["local_model"] == "vinai-en2vi"


@pytest.mark.parametrize("saved, model", [
    ({"offline": ["local", "vinai-en2vi"]}, "vinai-en2vi"),  # settings of an older build
    ({"offline": ["hy-mt", ""]}, ""),
    ({"offline": ["local", "vinai-en2vi"], "local": ["gemini", "x"]}, "vinai-en2vi"),
    ({"offline": ["hy-mt", ""], "local": ["local", "vinai-en2vi"]}, "vinai-en2vi"),
])
def test_fallback_model_from_saved_settings(app, tmp_path, monkeypatch, saved, model):
    from app.gui.settings_dialog import save_settings

    monkeypatch.setattr(app, "_model_ready", lambda model_id: True)
    save_settings(tmp_path, {"last_translator": saved})
    assert app._fallback_model() == model


def test_tray_home_models_and_settings_show_the_same_choice(app, tmp_path):
    app.selected_capture.source = FakeCaptureBackend().sources[0]
    listed = [{"id": DEFAULT, "version": "1", "files": []}]
    app._models_page.fetch = lambda url, **_: listed
    _key(tmp_path, "claude")
    app.refresh_window()
    app.open_settings()
    settings = app._settings_page
    app.open_models()
    models = app._models_page
    choice = ("claude", "claude-haiku-5-5")
    app.model_actions[choice].trigger()

    def shown():
        checked = [key for key, action in app.model_actions.items() if action.isChecked()]
        return (_choice(app), checked, app.window.home.translator_picker.combo.currentData(),
                [i.provider for i in models.items if i.in_use])

    assert shown() == (choice, [choice], choice, ["claude"])
    models.rows[("local", DEFAULT)].use_button.click()
    local = ("local", DEFAULT)
    assert shown() == (local, [local], local, ["local"])
    app.window.show_page("settings")
    assert settings.translator_picker.combo.currentData() == local
    settings.translator_picker.kinds.buttons["online"].click()
    assert settings.translator_picker.combo.currentData() == choice
    app.open_models()
    assert shown() == (choice, [choice], choice, ["claude"])
    assert "Quản lý model…" in [action.text() for action in app.models_menu.actions()]


def test_a_tray_entry_that_is_not_usable_keeps_its_check_mark_off(app):
    row = next(key for key in app.model_actions if key[0] == "gemini")
    app.model_actions[row].trigger()
    assert not app.model_actions[row].isChecked()
    assert [key for key, action in app.model_actions.items() if action.isChecked()] == [("local", DEFAULT)]
    assert app._settings_page.provider.currentData() == "gemini"


def test_the_open_settings_page_comes_back_with_the_key_when_the_window_was_hidden(app):
    app.open_settings()
    page = app._settings_page
    app.window.close()
    app.select_translator("claude", "")  # from the tray
    assert page.isVisible() and page.key.isVisible() and page.provider.currentData() == "claude"


def test_configure_from_the_model_page_inside_settings_returns_to_the_key(app):
    app.open_settings()
    app.open_models()
    app._models_page.rows[("claude", "")].configure_button.click()
    page = app._settings_page
    assert page.isVisible() and page.provider.currentData() == "claude"


# ---- the worker ---------------------------------------------------------------------------------------------
def _payload(tmp_path, provider, local_model=""):
    return {"game": "g", "glossaries": [], "overrides": {}, "data_dir": str(tmp_path), "provider": provider,
            "local_model": local_model, "llm": {"model": "m1", "url": "", "daily_limit": 50000, "data_dir": str(tmp_path)}}


PARA = Paragraph("text", "Hello there.", ["Hello there."], 26, 78, 526, 109)


class _Client:
    name = "Gemini"

    def __init__(self, model):
        self.model, self.error, self.calls = model, None, 0

    def complete(self, system, user, timeout_s):
        self.calls += 1
        if self.error is not None:
            raise self.error
        sentences = json.loads(user.rsplit("\n", 1)[1])
        return json.dumps({"translations": [f"LLM {s}" for s in sentences]})


def _live(job_id, text):
    return Job(job_id, "live_translate", None, (0, 0), paragraphs=[[replace(PARA, text=text, sentences=[text])]])


def test_both_modes_use_the_same_client_and_model(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.translate import remote

    made = []
    monkeypatch.setattr(remote, "make_client", lambda engine, key, model="", url="", **kw: made.append(_Client(model))
                        or made[-1])
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    payload = _payload(tmp_path, "gemini")
    payload["llm"]["live_model"] = "lite"  # from an older build: means nothing now
    w.submit(Job(1, "set_game", None, (0, 0), payload=payload))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    w.submit(_live(3, "New line."))
    _wait(qtbot, rec, 3)
    assert [client.model for client in made] == ["m1"] and made[0].calls == 2
    assert [e[3] for e in rec.of("used")] == ["Gemini", "Gemini"]


def test_the_reason_follows_the_last_failure_and_ends_with_it(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.translate import remote

    client = _Client("m1")
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini")))
    for job_id, error in enumerate((remote.RemoteError("network", "Gemini", "https://x/?key=SECRET"),
                                    remote.RemoteError("quota", "Gemini"), None,
                                    remote.RemoteError("quota", "Gemini")), 2):
        client.error = error
        w.submit(_live(job_id, f"Line {job_id}."))
        _wait(qtbot, rec, job_id)
    reasons = [e[4] for e in rec.of("fallback")]
    assert reasons == ["không kết nối được", "hết hạn mức / quá nhiều yêu cầu", "hết hạn mức / quá nhiều yêu cầu"]
    assert "SECRET" not in str(rec.events)
    assert rec.of("used")[-1][3] == DEFAULT


def test_a_wrong_key_is_not_tried_again_until_the_game_is_sent_again(qtbot, run_worker, monkeypatch,  # noqa: F811
                                                                     tmp_path):
    from app.translate import remote

    client = _Client("m1")
    client.error = remote.RemoteError("auth", "Gemini")
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini")))
    for job_id in (2, 3, 4):
        w.submit(_live(job_id, f"Line {job_id}."))
        _wait(qtbot, rec, job_id)
    assert client.calls == 1
    assert [e[1:] for e in rec.of("fallback")] == [("live", "Gemini", DEFAULT, "sai khóa API")]
    assert [e[3] for e in rec.of("used")] == [DEFAULT] * 3 and len(rec.of("notice")) == 1
    client.error = None
    w.submit(Job(5, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini")))  # e.g. the same key saved again
    w.submit(_live(6, "Line 6."))
    _wait(qtbot, rec, 6)
    assert client.calls == 2 and rec.of("used")[-1][3] == "Gemini"


def test_an_unusable_reply_is_a_fallback_too(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.translate import remote

    client = _Client("m1")
    client.complete = lambda *a: "no json, and it quotes the game"
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini")))
    w.submit(_live(2, "Line."))
    _wait(qtbot, rec, 2)
    assert [e[1:] for e in rec.of("fallback")] == [("live", "Gemini", DEFAULT, "trả lời không hợp lệ")]
    assert rec.of("used")[-1][3] == DEFAULT


def test_the_daily_limit_is_a_fallback_in_live_too(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.translate import remote

    client = _Client("m1")
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    payload = _payload(tmp_path, "gemini")
    payload["llm"]["daily_limit"] = 5
    w.submit(Job(1, "set_game", None, (0, 0), payload=payload))
    w.submit(_live(2, "Exit."))  # 5 characters: the whole day
    _wait(qtbot, rec, 2)
    w.submit(_live(3, "More."))
    _wait(qtbot, rec, 3)
    assert client.calls == 1 and [e[3] for e in rec.of("used")] == ["Gemini", DEFAULT]
    assert [e[4] for e in rec.of("fallback")] == ["đã tới giới hạn hôm nay"]


def test_the_fallback_uses_the_model_the_app_named(qtbot, run_worker, tmp_path):  # noqa: F811
    w, rec = run_worker(lambda model_id: FakeTranslator(lambda s: "BIG " + s, model_id=model_id))
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini", "opus-mt-big")))  # no key
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    assert [s.translation for s in rec.done(2)] == ["BIG Hello there."]
    assert [e[1:] for e in rec.of("fallback")] == [("one_shot", "Gemini", "opus-mt-big", "chưa có khóa API")]


def test_a_live_batch_names_its_translator_before_its_first_sentence(qtbot, run_worker, tmp_path):  # noqa: F811
    """History writes a row when the sentence is shown: the translator must be known by then."""
    w, rec = run_worker()
    w.partial.connect(lambda i, per: rec.events.append(("partial", i)))
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "local")))
    w.submit(_live(2, "Line."))
    _wait(qtbot, rec, 2)
    names = [e[0] for e in rec.events if e[0] in ("used", "partial")]
    assert names[0] == "used"


# ---- "Ngoại tuyến" means: not one more request -----------------------------------------------------------------
class _Google:
    """Google's requests: the first one waits until the test lets it go."""

    def __init__(self):
        self.started, self.go, self.sent = threading.Event(), threading.Event(), []

    def __call__(self, request, timeout):
        texts = json.loads(request.data)["q"]
        self.sent.append(texts)
        self.started.set()
        assert self.go.wait(5)
        return {"data": {"translations": [{"translatedText": "G " + text} for text in texts]}}


def _paragraphs(count):
    return [replace(PARA, text=f"Line {i}.", sentences=[f"Line {i}."]) for i in range(count)]


def _google_worker(run_worker, monkeypatch, paragraphs):  # noqa: F811
    from app.gui import worker as worker_module
    from app.translate import providers
    from app.translate.google import GoogleTranslate

    google = _Google()
    monkeypatch.setattr(providers, "construct", lambda *a: GoogleTranslate("k", request=google))
    monkeypatch.setattr(worker_module, "_paragraphs", lambda lines, desktop: paragraphs)
    return google, *run_worker()


JOBS = {"live": lambda ps: Job(2, "live_translate", None, (0, 0), paragraphs=[ps]),
        "desktop": lambda ps: Job(2, "fullscreen", IMG, (0, 0), desktop=True),
        "fullscreen": lambda ps: Job(2, "fullscreen", IMG, (0, 0)),
        "region": lambda ps: Job(2, "region", IMG, (0, 0))}


@pytest.mark.parametrize("form, count", [("live", 3), ("desktop", 30), ("fullscreen", 3), ("region", 300)])
def test_going_offline_stops_a_running_job_after_the_request_in_flight(
        qtbot, run_worker, monkeypatch, tmp_path, form, count):  # noqa: F811
    paragraphs = _paragraphs(count)
    google, w, rec = _google_worker(run_worker, monkeypatch, paragraphs)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "google")))
    w.submit(JOBS[form](paragraphs))
    assert google.started.wait(5)
    w.submit(Job(3, "set_game", None, (0, 0), payload=_payload(tmp_path, "local")))
    w.submit(_live(4, "Later."))  # waits in the queue: goes to the new translator
    google.go.set()
    _wait(qtbot, rec, 4)
    assert len(google.sent) == 1
    assert [e[1:] for e in rec.of("job_failed")] == [(2, "superseded")]
    assert [s.translation for s in rec.done(4)[0]] == ["VI Later."]


@pytest.mark.parametrize("form, count", [("live", 3), ("desktop", 30), ("fullscreen", 3)])
def test_the_same_translator_again_does_not_stop_a_job(
        qtbot, run_worker, monkeypatch, tmp_path, form, count):  # noqa: F811
    """An OCR change or a saved term: what the user asked for still comes, whole."""
    paragraphs = _paragraphs(count)
    google, w, rec = _google_worker(run_worker, monkeypatch, paragraphs)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "google")))
    w.submit(JOBS[form](paragraphs))
    assert google.started.wait(5)
    w.submit(Job(3, "set_game", None, (0, 0), payload={**_payload(tmp_path, "google"), "overrides": {"A.": "B."}}))
    w.submit(Job(4, "set_game", None, (0, 0), payload={**_payload(tmp_path, "local"), "game": "another"}))
    google.go.set()
    _wait(qtbot, rec, 4)
    assert not rec.of("job_failed") and len(google.sent) == 3
    done = rec.done(2)[0] if form == "live" else rec.done(2)
    assert [s.translation for s in done] == [f"G Line {i}." for i in range(count)]


@pytest.mark.parametrize("how", ["stop_sending", "stop_all", "live stopped", "app closed"])
def test_other_ways_to_stop_sending(qtbot, run_worker, monkeypatch, tmp_path, how):  # noqa: F811
    paragraphs, active = _paragraphs(3), [True]
    google, w, rec = _google_worker(run_worker, monkeypatch, paragraphs)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "google")))
    w.submit(Job(2, "live_translate", None, (0, 0), paragraphs=[paragraphs], live_active=lambda: active[0]))
    assert google.started.wait(5)
    if how == "live stopped":
        active[0] = False
    else:
        {"stop_sending": lambda: w.stop_sending("g"), "stop_all": w.stop_sending, "app closed": w.shutdown}[how]()
    google.go.set()
    _wait(qtbot, rec, 2)
    assert len(google.sent) == 1 and rec.of("job_failed")[0][1:] == (2, "superseded")


def test_a_choice_made_while_the_screen_is_read_sends_nothing(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.gui import worker as worker_module

    google, w, rec = _google_worker(run_worker, monkeypatch, [])
    google.go.set()

    def read(lines, desktop):
        w.submit(Job(3, "set_game", None, (0, 0), payload=_payload(tmp_path, "local")))
        return _paragraphs(2)

    monkeypatch.setattr(worker_module, "_paragraphs", read)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "google")))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 3)
    assert google.sent == [] and rec.of("job_failed")[0][1:] == (2, "superseded")


def test_going_offline_stops_the_next_llm_request(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.gui import worker as worker_module
    from app.translate import remote

    client, started, go = _Client("m1"), threading.Event(), threading.Event()
    answer = client.complete

    def complete(*a):
        started.set()
        assert go.wait(5)
        return answer(*a)

    client.complete = complete
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    monkeypatch.setattr(worker_module, "_paragraphs", lambda lines, desktop: _paragraphs(30))
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "gemini")))
    w.submit(Job(2, "fullscreen", IMG, (0, 0), desktop=True))
    assert started.wait(5)
    w.submit(Job(3, "set_game", None, (0, 0), payload=_payload(tmp_path, "local")))
    go.set()
    _wait(qtbot, rec, 3)
    assert client.calls == 1 and rec.of("job_failed")[0][1:] == (2, "superseded")


# ---- a set_game that fails -------------------------------------------------------------------------------------
@pytest.mark.parametrize("before, now", [("gemini", "local"), ("local", "gemini")])
def test_a_broken_glossary_leaves_nothing_of_the_game_before(
        qtbot, run_worker, monkeypatch, tmp_path, before, now):  # noqa: F811
    from app.translate import remote

    client, asked = _Client("m1"), []
    answer = client.complete
    client.complete = lambda system, user, timeout_s: asked.append(system + user) or answer(system, user, timeout_s)
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    good, broken = tmp_path / "good.json", tmp_path / "broken.json"
    good.write_text(json.dumps({"entries": [{"source": "Oldtown", "type": "translate", "target": "Phố Cũ"}]}), encoding="utf-8")
    broken.write_text("{", encoding="utf-8")
    first = {**_payload(tmp_path, before), "game": "a", "glossaries": [str(good)],
             "overrides": {"Old line.": "Câu cũ.", "Meet me in Oldtown.": "Sai game."}}
    first["llm"]["notes"] = "OLD NOTES"
    second = {**_payload(tmp_path, now), "game": "b", "glossaries": [str(broken)], "overrides": {"New.": "Mới."}}
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=first))
    w.submit(_live(2, "Old text."))
    _wait(qtbot, rec, 2)
    calls = client.calls
    w.submit(Job(3, "set_game", None, (0, 0), payload=second))
    _wait(qtbot, rec, 3)
    assert rec.of("job_failed")[-1][1] == 3
    w.submit(_live(4, "Meet me in Oldtown."))
    _wait(qtbot, rec, 4)
    w.submit(_live(5, "New."))
    _wait(qtbot, rec, 5)
    (shown,), (own,) = rec.done(4)[0], rec.done(5)[0]
    assert own.translation == "Mới."  # the new game's own corrections still work
    if now == "local":
        assert client.calls == calls and shown.translation == "VI Meet me in Oldtown."
    else:
        assert shown.translation == "LLM Meet me in Oldtown."
        assert not [old for old in ("Phố Cũ", "Câu cũ", "OLD NOTES", "Old text") if old in asked[-1]]


# ---- what counts as "works again" -------------------------------------------------------------------------------
def test_only_a_real_answer_says_the_translator_works_again(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    from app.translate import remote

    client = _Client("m1")
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: client)
    _key(tmp_path, "gemini")
    w, rec = run_worker()
    w.translator_works.connect(lambda name: rec.events.append(("works", name)))
    payload = {**_payload(tmp_path, "gemini"), "overrides": {"Mine.": "Của tôi."}}
    w.submit(Job(1, "set_game", None, (0, 0), payload=payload))
    for job_id, (text, error, works, told) in enumerate([
            ("Known.", None, 1, 0), ("New.", remote.RemoteError("network", "Gemini"), 1, 1),
            ("Known.", None, 1, 1), ("Mine.", None, 1, 1), ("Newer.", remote.RemoteError("network", "Gemini"), 1, 1),
            ("Last.", None, 2, 1), ("More.", None, 2, 1)], 2):
        client.error = error
        w.submit(_live(job_id, text))
        _wait(qtbot, rec, job_id)
        assert (len(rec.of("works")), len(rec.of("fallback"))) == (works, told), text
    assert rec.of("works")[0][1] == "Gemini"


def test_a_screen_that_fails_half_way_names_its_translator_first(qtbot, run_worker, monkeypatch, tmp_path):  # noqa: F811
    """What was translated before the failure goes to the history, too."""
    google, w, rec = _google_worker(run_worker, monkeypatch, _paragraphs(3))
    google.go.set()
    answer = google.__call__
    from app.translate import providers
    from app.translate.google import GoogleTranslate

    def request(req, timeout):
        if google.sent:
            raise OSError
        return answer(req, timeout)

    monkeypatch.setattr(providers, "construct", lambda *a: GoogleTranslate("k", request=request))
    w.submit(Job(1, "set_game", None, (0, 0), payload=_payload(tmp_path, "google")))
    w.submit(Job(2, "fullscreen", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    names = [e[0] for e in rec.events if e[0] in ("used", "job_failed")]
    assert names == ["used", "job_failed"] and rec.of("used")[0][3] == "Google Dịch"
