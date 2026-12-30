"""TrayApp: one OCR per mode and one translator for both, saved in the game's profile, and what is really in use."""
import json

import pytest

from test_app import FakeCaptureBackend, _app


@pytest.fixture
def app(qtbot, tmp_path, monkeypatch):
    from app.ocr import engines

    monkeypatch.setattr(engines, "available", lambda name: name in ("windows", "rapid"))
    app, factory, _, _, _ = _app(qtbot, tmp_path=tmp_path, capture_backend=FakeCaptureBackend())
    factory.workers[0].ready.emit()
    yield app
    app.selected_capture.shutdown()


def _pick_source(app):
    """A chosen source: the model page then names what its game uses (spec decision 2)."""
    app.selected_capture.source = FakeCaptureBackend().sources[0]


def _set_games(app):
    return [job.payload for job in app.worker.all_jobs if job.mode == "set_game"]


def _settings(tmp_path):
    path = tmp_path / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_an_ocr_choice_is_per_mode_and_a_translator_choice_for_both(app, tmp_path):
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("claude", "sk-1")
    before = _settings(tmp_path)
    app.select_translator("claude", "")
    app.select_ocr("live", "rapid")
    p = app._window_profile()
    assert p.translator() == ("claude", "")
    assert (p.ocr_for("one_shot"), p.ocr_for("live")) == ("auto", "rapid")
    assert _settings(tmp_path).get("model") == before.get("model") and _settings(tmp_path).get("llm") == before.get("llm")
    payload = _set_games(app)[-1]
    assert payload["provider"] == "claude"
    assert payload["ocr_modes"] == {"one_shot": "auto", "live": "rapid"}
    state = app._window_state()
    assert (state.one_shot_ocr, state.live_ocr) == ("windows", "rapid")


def test_a_model_whose_files_are_gone_is_replaced_by_the_default_until_it_is_back(app, monkeypatch):
    _pick_source(app)
    ready = set()
    monkeypatch.setattr(app, "_model_ready", lambda model_id: model_id == app.config.translator.model or model_id in ready)
    other = next(m for m in ("vinai-en2vi", "opus-mt-en-vi") if m != app.config.translator.model)
    app.profiles.save(app._window_profile().with_translator("local", other))
    app._worker_game = None
    app._send_set_game(app._window_profile())
    assert _set_games(app)[-1]["local_model"] == ""  # the default model meanwhile
    status = app.translator_status()
    assert (status.kind, status.name, status.fallback, status.reason) == (
        "offline", other, app.config.translator.model, "chưa tải xong")
    ready.add(other)
    app._worker_game = None
    app._send_set_game(app._window_profile())
    assert _set_games(app)[-1]["local_model"] == other and app.translator_status().fallback == ""
    item = next(i for i in app._window_state().translators if i.provider == "local" and i.model == other)
    assert "Đang dùng" in item.status


def test_a_model_not_on_this_computer_is_never_downloaded_by_choosing_it(app, monkeypatch):
    monkeypatch.setattr(app, "_model_ready", lambda model_id: model_id == app.config.translator.model)
    opened = []
    monkeypatch.setattr(app, "open_models", lambda select=None: opened.append(select))
    other = next(m for m in ("vinai-en2vi", "opus-mt-en-vi") if m != app.config.translator.model)
    app.select_translator("local", other)
    assert app._window_profile().translator() == ("local", "") and opened == [("local", other)]
    assert not app._downloads


def test_in_use_shows_fallback_reason(app):
    worker = app.worker
    app.select_ocr("live", "rapid")
    worker.used.emit("live", "Windows OCR", "opus-mt-en-vi")
    worker.fallback.emit("live", "RapidOCR · PP-OCRv6 Small", "Windows OCR", "no onnxruntime")
    state = app._window_state()
    assert state.in_use_ocr["live"].startswith("Windows OCR — ") and "no onnxruntime" in state.in_use_ocr["live"]
    assert state.translator_status.fallback == ""  # the OCR's fallback says nothing about the translator
    assert state.in_use_ocr["one_shot"] == "Windows OCR"  # nothing read yet: the choice


def test_hy_mt_not_ready_is_shown_not_silent(app, monkeypatch):
    from app.translate import assets

    monkeypatch.setattr(assets, "hy_mt_ready", lambda data_dir, provider="hy-mt": False)
    app.profiles.save(app._window_profile().with_translator("hy-mt"))
    app._worker_game = None
    app._send_set_game(app._window_profile())
    assert _set_games(app)[-1]["provider"] == "local"
    assert app.translator_status().reason == "chưa tải xong"
    assert app.translator_status().note.endswith("Tencent Hy-MT2-1.8B: chưa tải xong.")


def test_cloud_without_key_opens_its_settings(app):
    app.select_translator("gemini", "")
    page = app._settings_page
    assert app._window_profile().translator() == ("local", "")
    assert page.isVisible() and page.current_group() == "keys" and page.provider.currentData() == "gemini"


def test_old_profile_keeps_its_engine(app, tmp_path):
    _pick_source(app)
    p = app._window_profile()
    path = tmp_path / "profiles" / f"{p.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": p.id, "name": "Mặc định", "engine": "claude"}), encoding="utf-8")
    p = app._window_profile()
    assert p.translator() == ("claude", "")
    item = next(i for i in app._window_state().translators if i.provider == "claude")
    assert "Đang dùng" in item.status


def test_models_page_chooses_for_the_game_and_names_the_games_using_a_model(app, tmp_path):
    _pick_source(app)
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("claude", "sk-1")
    app.open_models()
    page = app._models_page
    page.rows[("claude", "")].use_button.click()
    assert app._window_profile().translator() == ("claude", "")
    assert page.rows[("claude", "")].use_button.text() == "Đang dùng"
    assert {("hy-mt", ""), ("firefox", "")} <= set(page.rows)
    p = app._window_profile().with_translator("local", "vinai-en2vi")
    app.profiles.save(p)
    assert page._games_using("vinai-en2vi") == [p.name or p.id]


def test_hy_mt3_is_listed_before_hy_mt2_with_its_size(app):
    rows = [row for row in app._catalog(app._window_profile()) if row.provider.startswith("hy-mt")]
    assert [(row.provider, row.label, row.status) for row in rows] == [
        ("hy-mt3", "Tencent Hy-MT3-1.8B", "Chưa tải · 1,35 GB"), ("hy-mt", "Tencent Hy-MT2-1.8B", "Chưa tải · 1,13 GB")]


def test_model_page_without_source_names_nothing_in_use(app):
    inputs = app._catalog_inputs(app._window_profile())
    assert inputs["has_source"] is False
    assert inputs["choices"] is None  # spec decision 2: no "Đang dùng" before a source is chosen


def test_a_finished_firefox_download_is_sent_to_the_worker(app, monkeypatch):
    from app.translate import assets

    ready = []
    monkeypatch.setattr(assets, "firefox_model", lambda data_dir: "model" if ready else None)
    app.profiles.save(app._window_profile().with_translator("firefox"))  # chosen before; its files are gone
    app._worker_game = None
    app._send_set_game(app._window_profile())
    assert _set_games(app)[-1]["provider"] == "local"  # still downloading: the default model
    ready.append(True)
    app._on_download_done("firefox/", "")
    assert _set_games(app)[-1]["provider"] == "firefox"


def test_a_finished_download_never_switches_the_translator(app):
    sent = len(_set_games(app))
    app._on_download_done("hy-mt/", "")
    assert app._window_profile().translator() == ("local", "") and len(_set_games(app)) == sent


def test_a_fallback_reason_only_while_it_applies(app):
    worker = app.worker
    worker.used.emit("live", "Windows OCR", "opus-mt-en-vi")
    worker.fallback.emit("live", "RapidOCR · PP-OCRv6 Small", "Windows OCR", "no onnxruntime")
    assert app._window_state().in_use_ocr["live"] == "Windows OCR"  # Live chose Windows OCR: nothing fell back
    app.select_ocr("live", "rapid")
    worker.fallback.emit("live", "RapidOCR · PP-OCRv6 Small", "Windows OCR", "no onnxruntime")
    worker.used.emit("live", "RapidOCR · PP-OCRv6 Small", "opus-mt-en-vi")  # it loads after a restart
    assert app._window_state().in_use_ocr["live"] == "RapidOCR · PP-OCRv6 Small"  # no stale error


def test_another_game_forgets_what_the_last_one_used(app):
    from app.profiles import Profile

    app.worker.used.emit("one_shot", "Windows OCR", "Gemini")
    app.worker.fallback.emit("one_shot", "Gemini", "opus-mt-en-vi", "chưa có khóa API")
    app._send_set_game(Profile("other.exe"))
    assert app._ocr_used["one_shot"] == ""
    assert not app._ocr_fallback and app._translator_fallback is None


def test_a_cloud_choice_without_key_resolves_to_the_local_model(app):
    p = app._window_profile().with_translator("gemini")
    assert app._resolve(p) == ("local", "", "chưa có khóa API")


def test_a_cloud_model_is_kept_for_the_game_unless_it_is_the_app_wide_one(app, tmp_path):
    from app.secrets import KeyStore
    from app.translate.remote import DEFAULT_MODELS

    KeyStore(tmp_path).set("claude", "sk-1")
    app.select_translator("claude", "claude-sonnet-5-5")
    assert app._window_profile().translator()[1] == "claude-sonnet-5-5"
    state = app._window_state()
    assert state.translator == ("claude", "claude-sonnet-5-5")
    assert state.translator in [(i.provider, i.model) for i in state.translators]
    app.select_translator("claude", DEFAULT_MODELS["claude"])
    assert app._window_profile().translator()[1] == ""  # follows the app-wide model (spec decision 1)
