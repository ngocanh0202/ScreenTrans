"""TrayApp: one choice of OCR and translator per mode, saved in the game's profile, and the in-use line."""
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
    """A chosen source: the model page then names what each mode of its game uses (spec decision 2)."""
    app.selected_capture.source = FakeCaptureBackend().sources[0]


def _set_games(app):
    return [job.payload for job in app.worker.all_jobs if job.mode == "set_game"]


def _settings(tmp_path):
    path = tmp_path / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_live_choice_does_not_change_one_shot(app, tmp_path):
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("claude", "sk-1")
    before = _settings(tmp_path)
    app._select_home_translation("live", "claude", "")
    app.select_ocr("live", "rapid")
    p = app._window_profile()
    assert (p.provider("one_shot"), p.provider("live")) == ("local", "claude")
    assert (p.ocr_for("one_shot"), p.ocr_for("live")) == ("auto", "rapid")
    assert _settings(tmp_path).get("model") == before.get("model") and _settings(tmp_path).get("llm") == before.get("llm")
    payload = _set_games(app)[-1]
    assert payload["providers"] == {"one_shot": "local", "live": "claude"}
    assert payload["ocr_modes"] == {"one_shot": "auto", "live": "rapid"}
    state = app._window_state()
    assert (state.one_shot_ocr, state.live_ocr) == ("windows", "rapid")


def test_choosing_a_missing_model_downloads_and_keeps_the_choice(app, monkeypatch):
    monkeypatch.setattr(app, "_model_ready", lambda model_id: model_id == app.config.translator.model)
    started = []
    monkeypatch.setattr(app, "_download_translator", lambda provider, model: started.append((provider, model)))
    other = next(m for m in ("vinai-en2vi", "opus-mt-en-vi") if m != app.config.translator.model)
    app._select_home_translation("live", "local", other)
    p = app._window_profile()
    assert (p.provider("live"), p.model_for("live")) == ("local", other)
    assert started == [("local", other)]
    assert _set_games(app)[-1]["local_models"]["live"] == ""  # the default model while it downloads
    assert "chưa tải xong" in app._window_state().in_use_translator["live"]


def test_a_finished_download_switches_to_the_chosen_model(app, qtbot, monkeypatch):
    _pick_source(app)
    ready = set()
    monkeypatch.setattr(app, "_model_ready", lambda model_id: model_id == app.config.translator.model or model_id in ready)
    other = next(m for m in ("vinai-en2vi", "opus-mt-en-vi") if m != app.config.translator.model)
    monkeypatch.setattr(app, "_fetch", lambda provider, model, progress: (progress(40, 100), ready.add(model)))
    app._select_home_translation("live", "local", other)
    qtbot.waitUntil(lambda: _set_games(app)[-1]["local_models"]["live"] == other, timeout=5000)
    item = next(i for i in app._window_state().catalog if i.provider == "local" and i.model == other)
    assert "Đang dùng cho Live" in item.status


def test_in_use_shows_fallback_reason(app):
    worker = app.worker
    app.select_ocr("live", "rapid")
    worker.used.emit("live", "Windows OCR", "opus-mt-en-vi")
    worker.fallback.emit("live", "RapidOCR · PP-OCRv6 Small", "Windows OCR", "no onnxruntime")
    state = app._window_state()
    assert state.in_use_ocr["live"].startswith("Windows OCR — ") and "no onnxruntime" in state.in_use_ocr["live"]
    assert state.in_use_translator["live"] == "opus-mt-en-vi"
    assert state.in_use_ocr["one_shot"] == "Windows OCR"  # nothing read yet: the choice


def test_hy_mt_not_ready_is_shown_not_silent(app, monkeypatch):
    from app.translate import assets

    monkeypatch.setattr(assets, "hy_mt_ready", lambda data_dir: False)
    monkeypatch.setattr(app, "_download_translator", lambda provider, model: None)
    app._select_home_translation("live", "hy-mt", "")
    assert _set_games(app)[-1]["providers"]["live"] == "local"
    assert "Hy-MT chưa tải xong" in app._window_state().in_use_translator["live"]


def test_cloud_without_key_opens_its_settings(app):
    shown = []

    class FakeSettings:
        def __init__(self, values):
            shown.append(values)

        def exec(self):
            return False

    app._settings_factory = FakeSettings
    app._select_home_translation("one_shot", "gemini", "")
    assert app._window_profile().provider("one_shot") == "gemini"
    assert [v.one_shot_provider for v in shown] == ["gemini"]


def test_old_profile_keeps_its_engines(app, tmp_path):
    _pick_source(app)
    p = app._window_profile()
    path = tmp_path / "profiles" / f"{p.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": p.id, "name": "Mặc định", "engine": "claude"}), encoding="utf-8")
    p = app._window_profile()
    assert (p.provider("one_shot"), p.provider("live")) == ("claude", "claude")
    item = next(i for i in app._window_state().catalog if i.provider == "claude")
    assert "Đang dùng cho cả hai" in item.status


def test_models_page_chooses_for_the_game_and_names_the_games_using_a_model(app, tmp_path):
    _pick_source(app)
    from app.secrets import KeyStore

    got = {}

    class FakeModels:
        def __init__(self, data_dir, url, active, on_use, **kw):
            got.update(kw, on_use=on_use)

        def exec(self):
            return 0

    KeyStore(tmp_path).set("claude", "sk-1")
    app._models_factory = FakeModels
    app.open_models()
    got["on_use"]("live", "claude", "")
    assert app._window_profile().provider("live") == "claude"
    inputs = got["catalog_inputs"]()
    assert inputs["choices"]["live"] == ("claude", "") and [o.provider for o in inputs["offline"]] == ["hy-mt", "firefox"]
    p = app._window_profile().with_choice("one_shot", provider="local", model="vinai-en2vi")
    app.profiles.save(p)
    assert got["games_using"]("vinai-en2vi") == [p.name or p.id]


def test_model_page_without_source_names_no_mode_in_use(app):
    inputs = app._catalog_inputs(app._window_profile())
    assert inputs["has_source"] is False
    assert inputs["choices"] is None  # spec decision 2: no "Đang dùng cho…" before a source is chosen


def test_a_finished_firefox_download_is_sent_to_the_worker(app, monkeypatch):
    from app.translate import assets

    ready = []
    monkeypatch.setattr(assets, "firefox_model", lambda data_dir: "model" if ready else None)
    monkeypatch.setattr(app, "_download_translator", lambda provider, model: None)
    app._select_home_translation("one_shot", "firefox", "")
    assert _set_games(app)[-1]["providers"]["one_shot"] == "local"  # still downloading: the default model
    ready.append(True)
    app._on_provider_prepared("firefox", "")
    assert _set_games(app)[-1]["providers"]["one_shot"] == "firefox"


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
    app.worker.fallback.emit("one_shot", "Gemini", "opus-mt-en-vi", "Chưa có khóa API")
    app._send_set_game(Profile("other.exe"))
    assert app._in_use["one_shot"] == {"ocr": "", "translator": ""}
    assert not app._fell_back


def test_a_cloud_choice_without_key_resolves_to_the_local_model(app):
    p = app._window_profile().with_choice("live", provider="gemini")
    assert app._resolve(p, "live") == ("local", "", "Chưa có khóa API")


def test_a_cloud_model_is_kept_per_mode_unless_it_is_the_app_wide_one(app, tmp_path):
    from app.secrets import KeyStore
    from app.translate.remote import DEFAULT_MODELS

    KeyStore(tmp_path).set("claude", "sk-1")
    app._select_home_translation("live", "claude", "claude-sonnet-5-5")
    assert app._window_profile().model_for("live") == "claude-sonnet-5-5"
    state = app._window_state()
    assert state.translator_choice["live"] == ("claude", "claude-sonnet-5-5")
    assert "claude-sonnet-5-5" in state.cloud_models["claude"]
    app._select_home_translation("live", "claude", DEFAULT_MODELS["claude"])
    assert app._window_profile().model_for("live") == ""  # follows the app-wide model (spec decision 1)
