import json
import os
import queue
from io import BytesIO
from pathlib import Path
from time import monotonic

import pytest

from app.process_lifecycle import HelperProcesses
from app.profiles import Profile
from app.translate import assets
from app.translate.base import ProviderError
from app.translate.firefox import FirefoxTranslate
from app.translate.hy_mt import HyMtTranslate


def test_old_engine_fills_each_mode_and_hy_mt_can_be_saved_for_live():
    old = Profile.from_json({"id": "game.exe", "engine": "gemini"})
    assert old.provider("one_shot") == old.provider("live") == "gemini"
    old.one_shot_provider, old.live_provider = "hy-mt", "firefox"
    restored = Profile.from_json(old.to_json())
    assert restored.provider("one_shot") == "hy-mt" and restored.provider("live") == "firefox"
    restored.live_provider = "hy-mt"
    assert Profile.from_json(restored.to_json()).provider("live") == "hy-mt"


def test_missing_offline_models_report_preparation(monkeypatch, tmp_path):
    monkeypatch.setattr(assets, "firefox_model", lambda path: None)
    monkeypatch.setattr(assets, "hy_mt_model", lambda path: None)
    for translator in (FirefoxTranslate, HyMtTranslate):
        with pytest.raises(ProviderError, match="Quản lý model"):
            translator(tmp_path, HelperProcesses())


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
@pytest.mark.parametrize("engine", ("firefox", "hy-mt"))
def test_prepared_runtime_translates_english_to_vietnamese(engine):
    directory = os.environ.get("SCREENTRANS_TEST_PROVIDER_DIR")
    if not directory:
        pytest.skip("prepared Windows runtime and verified model are required")
    helpers = HelperProcesses()
    try:
        translator = {"firefox": FirefoxTranslate, "hy-mt": HyMtTranslate}[engine](Path(directory), helpers)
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
