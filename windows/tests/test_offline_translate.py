import json
import os
import queue
from io import BytesIO
from pathlib import Path
from time import monotonic

import pytest

from app.process_lifecycle import HelperProcesses
from app.profiles import Profile
from app.translate import assets, providers
from app.translate.base import ProviderError
from app.translate.firefox import FirefoxTranslate
from app.translate.hy_mt import HY_MT2, HY_MT3, HyMtTranslate


def test_an_old_engine_is_the_translator_and_hy_mt_can_be_saved():
    old = Profile.from_json({"id": "game.exe", "engine": "gemini"})
    assert old.translator() == ("gemini", "")
    for provider in ("hy-mt", "hy-mt3", "firefox"):
        assert Profile.from_json(old.with_translator(provider).to_json()).translator() == (provider, "")


def test_missing_offline_models_report_preparation(monkeypatch, tmp_path):
    monkeypatch.setattr(assets, "firefox_model", lambda path: None)
    monkeypatch.setattr(assets, "hy_mt_model", lambda path, provider: None)
    for translator in (FirefoxTranslate, HyMtTranslate):
        with pytest.raises(ProviderError, match="trang Model"):
            translator(tmp_path, HelperProcesses())
    with pytest.raises(ProviderError, match="Hy-MT3-1.8B ở trang Model"):
        HyMtTranslate(tmp_path, HelperProcesses(), HY_MT3)


@pytest.mark.parametrize("cause", (None, "timeout", {"id": 99, "results": ["cũ"]}))
def test_firefox_worker_drops_a_crash_timeout_or_old_reply_and_can_retry(cause):
    from types import SimpleNamespace

    fx = FirefoxTranslate.__new__(FirefoxTranslate)
    fx._serial = 0
    fx._process = SimpleNamespace(stdin=BytesIO())
    fx.timeout_s = 0.01
    fx._start = lambda: False
    did_close = []
    fx.close = lambda: did_close.append(True)

    def receive(timeout):
        if cause == "timeout":
            raise queue.Empty
        return cause

    fx._responses = SimpleNamespace(get=receive)
    with pytest.raises(ProviderError, match="thử lại"):
        fx.translate(["Test"])
    assert did_close == [True]
    fx._responses = SimpleNamespace(get=lambda timeout: {"id": 2, "results": ["Thử nghiệm", ""]})
    assert fx.translate(["Test", ""]) == ["Thử nghiệm", ""]


def test_prepared_models_must_have_a_matching_marker_and_nonempty_files(tmp_path):
    (tmp_path / assets.HY_MT.name).write_bytes(b"not a verified install")
    assert not assets._prepared(tmp_path, (assets.HY_MT,))
    (tmp_path / ".verified").write_text(assets.HY_MT.sha256, encoding="ascii")
    (tmp_path / assets.HY_MT.name).write_bytes(b"")
    assert not assets._prepared(tmp_path, (assets.HY_MT,))


def _installed(data_dir, *models):
    """Tiny files in the place of the downloads, with the markers a verified install leaves."""
    server = data_dir / "providers" / "llama-b12359" / "llama-server.exe"
    server.parent.mkdir(parents=True)
    server.write_bytes(b"exe")
    for folder, asset in models:
        directory = data_dir / "providers" / folder
        directory.mkdir()
        (directory / asset.name).write_bytes(b"gguf")
        (directory / ".verified").write_text(asset.sha256, encoding="ascii")


@pytest.mark.parametrize("spec, model_id, version, prompt", [
    (HY_MT2, "hy-mt2-1.8b-q4_k_m", "gguf-dc5f44fc-llama-b12359",  # unchanged: the saved translations stay valid
     "Translate the following segment into Vietnamese, without additional explanation.\n\nHello"),
    (HY_MT3, "hy-mt3-1.8b-q4_k_m", "gguf-bae6e591-llama-b12359",
     "Translate the following text into Vietnamese. Note that you should only output the translated result without any "
     "additional explanation:\n\nHello"),
])
def test_each_hy_mt_version_has_its_own_prompt_and_cache_name(tmp_path, spec, model_id, version, prompt):
    _installed(tmp_path, ("hy-mt2-q4", assets.HY_MT), ("hy-mt3-q4", assets.HY_MT3))
    translator = HyMtTranslate(tmp_path, _Helpers(), spec)
    assert (translator.model_id, translator.model_version) == (model_id, version)
    bodies = []
    translator._request = lambda route, body=None, timeout=1.0: (
        bodies.append(body) or {"choices": [{"message": {"content": "Xin chào"}}]} if body else {"status": "ok"})
    assert translator.translate(["Hello"]) == ["Xin chào"]
    assert bodies[0]["messages"][0]["content"] == prompt and bodies[0]["temperature"] == 0.0
    started = translator._helpers.started[0]
    assert Path(started[started.index("--model") + 1]).parent.name == spec.folder


def test_each_hy_mt_version_is_ready_on_its_own(tmp_path):
    _installed(tmp_path, ("hy-mt3-q4", assets.HY_MT3))
    assert assets.hy_mt_ready(tmp_path, "hy-mt3") and not assets.hy_mt_ready(tmp_path)


@pytest.mark.parametrize("reply", [{"choices": [{"message": {"content": "  "}}]}, {"error": "x"}])
def test_hy_mt3_broken_reply_is_a_failure_that_names_it(tmp_path, reply):
    _installed(tmp_path, ("hy-mt3-q4", assets.HY_MT3))
    translator = HyMtTranslate(tmp_path, _Helpers(), HY_MT3)
    translator._request = lambda route, body=None, timeout=1.0: reply if body else {"status": "ok"}
    with pytest.raises(ProviderError, match="^Hy-MT3-1.8B không trả"):
        translator.translate(["Hello"])
    assert translator._process is None  # closed: the next sentence starts it again


def test_preparing_hy_mt3_keeps_the_runtime_hy_mt2_already_has(monkeypatch, tmp_path):
    _installed(tmp_path, ("hy-mt2-q4", assets.HY_MT))
    fetched = []

    def download(asset, directory, progress):
        fetched.append(asset)
        (directory / asset.name).write_bytes(b"gguf")
        return directory / asset.name

    monkeypatch.setattr(assets, "_download", download)
    assets.prepare("hy-mt3", tmp_path)
    assert fetched == [assets.HY_MT3]
    assert assets.hy_mt_ready(tmp_path, "hy-mt3") and assets.hy_mt_ready(tmp_path)


def test_too_little_disk_space_is_said_before_anything_is_downloaded(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(assets.shutil, "disk_usage", lambda path: SimpleNamespace(free=2_000_000_000))
    monkeypatch.setattr(assets, "_download", lambda *a: pytest.fail("downloaded"))
    with pytest.raises(OSError, match="cần 2,70 GB, còn 2,00 GB"):  # the download and its verified copy
        assets.prepare("hy-mt3", tmp_path)


def test_hy_mt_uses_local_chat_and_preserves_empty_inputs(monkeypatch):
    translator = HyMtTranslate.__new__(HyMtTranslate)
    translator._start = lambda: None
    prompts = []

    def request(route, body, timeout):
        assert route == "/v1/chat/completions"
        prompts.append(body["messages"][0]["content"])
        return {"choices": [{"message": {"content": "Xin chào"}}]}

    translator._request = request
    assert translator.translate(["Hello", "", "Welcome"]) == ["Xin chào", "", "Xin chào"]
    assert len(prompts) == 2 and prompts[0].endswith("\n\nHello")


class _Helpers:
    def __init__(self, fail=None):
        self.started = []
        self.fail = fail

    def start(self, args, **kw):
        from types import SimpleNamespace

        if self.fail:
            raise self.fail
        self.started.append(args)
        return SimpleNamespace(poll=lambda: None)

    def stop(self, process, deadline):
        pass


def _hy_mt(helpers):
    from pathlib import Path

    translator = HyMtTranslate.__new__(HyMtTranslate)
    translator._model, translator._server = Path("model.gguf"), Path("bin/llama-server.exe")
    translator._helpers, translator._process = helpers, None
    translator._request = lambda route, body=None, timeout=1.0: {"status": "ok"}
    return translator


def test_hy_mt_warm_up_starts_the_helper_once():
    helpers = _Helpers()
    translator = _hy_mt(helpers)
    translator.warm_up()
    translator.warm_up()
    assert len(helpers.started) == 1


def test_hy_mt_warm_up_failure_is_a_provider_error():
    translator = _hy_mt(_Helpers(fail=OSError("no exe")))
    with pytest.raises(ProviderError, match="Không nạp được"):
        translator.warm_up()


def test_firefox_warm_up_loads_with_one_sentence_once():
    from types import SimpleNamespace

    fx = FirefoxTranslate.__new__(FirefoxTranslate)
    fx._process = None
    calls = []

    def translate(texts):
        calls.append(texts)
        fx._process = SimpleNamespace(poll=lambda: None)
        return ["Xin chào."]

    fx.translate = translate
    fx.warm_up()
    fx.warm_up()
    assert calls == [["Hello."]]


@pytest.mark.local
@pytest.mark.parametrize("engine", ("firefox", "hy-mt", "hy-mt3"))
def test_prepared_runtime_translates_english_to_vietnamese(engine):
    directory = os.environ.get("SCREENTRANS_TEST_PROVIDER_DIR")
    if not directory:
        pytest.skip("prepared Windows runtime and verified model are required")
    helpers = HelperProcesses()
    try:
        translator = providers.construct(engine, Path(directory), helpers)
        texts = ["Follow the river to the old bridge.", "The northern gate opens at sunset.",
                 "Pick up the blue key by the stairs.", "Hold your position until dawn.",
                 "The wind carries news from the coast.", "Check the map before leaving camp.",
                 "Return to the market after the rain.", "The last train leaves in ten minutes.",
                 "Keep the lantern above the water.", "Wait for the signal near the tower."]
        start = monotonic()
        result = translator.translate(texts)
        assert len(result) == len(texts) and all(vi and vi != en for en, vi in zip(texts, result))
        assert all(any(ord(character) > 127 for character in vi) for vi in result)
        print(json.dumps({"engine": engine, "seconds": monotonic() - start, "sentences": len(result)}))
        translator.live = True
        durations = []
        for text in texts[:5]:
            start = monotonic()
            translated, empty = translator.translate([text, ""])
            durations.append(round((monotonic() - start) * 1000))
            assert empty == "" and translated != text
        print(json.dumps({"engine": engine, "warm_ms": durations}))
        translator.close()
    finally:
        helpers.close(monotonic() + 0.5)
