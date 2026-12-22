"""The worker reads and translates per mode (one-shot / Live) and reports what it really used."""
import pytest
from PIL import Image

from app.cache import TranslationCache
from app.glossary import Glossary
from app.gui.worker import Job, start_worker
from app.ocr.base import Line
from app.pipeline import Pipeline
from app.text.postprocess import Paragraph
from fakes import FakeOcr, FakeTranslator

IMG = Image.new("RGB", (10, 10))
LINES = [Line("Hello there.", 26, 78, 500, 31)]
RAPID_LINES = [Line("Rapid line.", 26, 78, 500, 31)]


def _factory(progress):
    return Pipeline(FakeOcr(LINES), FakeTranslator(lambda s: "VI " + s, model_id="opus-mt-en-vi"),
                    Glossary([]), TranslationCache(100, None))


class Recorder:
    def __init__(self):
        self.events = []

    def attach(self, w) -> None:
        w.job_done.connect(lambda i, segs: self.events.append(("done", i, segs)))
        w.job_failed.connect(lambda i, why: self.events.append(("job_failed", i, why)))
        w.ocr_done.connect(lambda i, per: self.events.append(("ocr_done", i, per)))
        w.notice.connect(lambda msg: self.events.append(("notice", msg)))
        w.used.connect(lambda mode, ocr, tr: self.events.append(("used", mode, ocr, tr)))
        w.fallback.connect(lambda mode, wanted, got, why: self.events.append(("fallback", mode, wanted, got, why)))

    def of(self, kind):
        return [e for e in self.events if e[0] == kind]

    def done(self, job_id):
        return next(e[2] for e in self.events if e[0] in ("done", "ocr_done") and e[1] == job_id)


@pytest.fixture
def run_worker(qtbot):
    threads = []

    def make(local_factory=None):
        rec = Recorder()

        def connect(w):
            rec.attach(w)
            if local_factory is not None:
                w.local_factory = local_factory

        thread, w = start_worker(_factory, connect=connect)
        threads.append(thread)
        qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
        return w, rec

    yield make
    for thread in threads:
        thread.quit()
        assert thread.wait(5000)


def _game(tmp_path, *, ocr_modes=None, providers=None, local_models=None):
    return {"game": "g", "glossaries": [], "overrides": {}, "data_dir": str(tmp_path), "ocr": "windows",
            "ocr_modes": ocr_modes or {"one_shot": "windows", "live": "windows"},
            "providers": providers or {"one_shot": "local", "live": "local"},
            "local_models": local_models or {"one_shot": "", "live": ""}, "llm": {"data_dir": str(tmp_path)}}


def _wait(qtbot, rec, job_id):
    qtbot.waitUntil(lambda: any(e[0] in ("done", "ocr_done", "job_failed") and e[1] == job_id for e in rec.events),
                    timeout=5000)


def _texts(per_region):
    return [p.text for p in per_region[0]]


def test_live_reads_with_the_live_ocr(qtbot, run_worker, monkeypatch, tmp_path):
    from app.ocr import engines

    monkeypatch.setattr(engines, "create", lambda name: FakeOcr(RAPID_LINES))
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, ocr_modes={"one_shot": "windows",
                                                                                  "live": "rapid"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG]))
    _wait(qtbot, rec, 3)
    assert [s.source for s in rec.done(2)] == ["Hello there."]   # one-shot: Windows OCR
    assert _texts(rec.done(3)) == ["Rapid line."]                # Live: the engine chosen for Live


def test_one_shot_reads_with_its_own_ocr_while_live_keeps_windows(qtbot, run_worker, monkeypatch, tmp_path):
    from app.ocr import engines

    monkeypatch.setattr(engines, "create", lambda name: FakeOcr(RAPID_LINES))
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, ocr_modes={"one_shot": "rapid",
                                                                                  "live": "windows"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG]))
    _wait(qtbot, rec, 3)
    assert [s.source for s in rec.done(2)] == ["Rapid line."]
    assert _texts(rec.done(3)) == ["Hello there."]


@pytest.mark.parametrize("broken", ["load", "read"])
def test_live_ocr_load_failure_falls_back_once(qtbot, run_worker, monkeypatch, tmp_path, broken):
    from app.ocr import engines

    def create(name):
        if broken == "load":
            raise RuntimeError("no onnxruntime")
        engine = FakeOcr([])
        engine.recognize = lambda image: (_ for _ in ()).throw(RuntimeError("no onnxruntime"))
        return engine

    monkeypatch.setattr(engines, "create", create)
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, ocr_modes={"one_shot": "windows",
                                                                                  "live": "rapid"})))
    _wait(qtbot, rec, 1)
    for job_id in (2, 3):
        w.submit(Job(job_id, "live_ocr", None, (0, 0), images=[IMG]))
        _wait(qtbot, rec, job_id)
        assert _texts(rec.done(job_id)) == ["Hello there."]  # read again with Windows OCR, same capture
    (fallback,) = rec.of("fallback")
    assert fallback[1] == "live" and "PP-OCRv6 Small" in fallback[2] and fallback[3] == "Windows OCR"
    assert "no onnxruntime" in fallback[4]
    assert len(rec.of("notice")) == 1


def test_one_shot_ocr_failure_is_reported_as_a_fallback(qtbot, run_worker, monkeypatch, tmp_path):
    from app.ocr import engines

    monkeypatch.setattr(engines, "create", lambda name: (_ for _ in ()).throw(RuntimeError("no onnxruntime")))
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, ocr_modes={"one_shot": "rapid",
                                                                                  "live": "windows"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    (fallback,) = rec.of("fallback")
    assert fallback[1] == "one_shot" and "PP-OCRv6 Small" in fallback[2] and fallback[3] == "Windows OCR"


def test_modes_use_their_own_local_model(qtbot, run_worker, tmp_path):
    made = []

    def local_factory(model_id):
        made.append(model_id)
        return FakeTranslator(lambda s: "BIG " + s, model_id=model_id)

    w, rec = run_worker(local_factory)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, local_models={"one_shot": "",
                                                                                     "live": "opus-mt-big"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    para = Paragraph("text", "Hello there.", ["Hello there."], 26, 78, 526, 109)
    w.submit(Job(3, "live_translate", None, (0, 0), paragraphs=[[para]]))
    _wait(qtbot, rec, 3)
    w.submit(Job(4, "live_translate", None, (0, 0), paragraphs=[[para]]))
    _wait(qtbot, rec, 4)
    w.submit(Job(5, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 5)
    assert [s.translation for s in rec.done(2)] == ["VI Hello there."]
    assert [s.translation for s in rec.done(3)[0]] == ["BIG Hello there."]  # not the one-shot model's cached line
    assert [s.translation for s in rec.done(5)] == ["VI Hello there."]
    assert made == ["opus-mt-big"]  # loaded once


def test_used_reports_each_mode(qtbot, run_worker, tmp_path):
    w, rec = run_worker(lambda model_id: FakeTranslator(lambda s: "BIG " + s, model_id=model_id))
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, local_models={"one_shot": "",
                                                                                     "live": "opus-mt-big"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG]))
    _wait(qtbot, rec, 3)
    para = Paragraph("text", "Hello there.", ["Hello there."], 26, 78, 526, 109)
    w.submit(Job(4, "live_translate", None, (0, 0), paragraphs=[[para]]))
    _wait(qtbot, rec, 4)
    used = [e[1:] for e in rec.of("used")]
    assert used[0] == ("one_shot", "Windows OCR", "opus-mt-en-vi")
    assert used[1][:2] == ("live", "Windows OCR")
    assert used[-1] == ("live", "Windows OCR", "opus-mt-big")


def test_a_provider_without_a_key_is_reported_as_a_fallback(qtbot, run_worker, tmp_path):
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, providers={"one_shot": "gemini",
                                                                                  "live": "local"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    w.submit(Job(3, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 3)
    assert [e[1:] for e in rec.of("fallback")] == [("one_shot", "Gemini", "opus-mt-en-vi", "Chưa có khóa API")]
    assert rec.of("used")[-1][1:] == ("one_shot", "Windows OCR", "opus-mt-en-vi")


def test_local_translator_loads_the_model_it_is_given(monkeypatch, tmp_path):
    from app import factory
    from app.config import Config

    asked = []
    monkeypatch.setattr(factory, "ensure_model", lambda model_id, *a, **k: asked.append(model_id) or tmp_path)
    monkeypatch.setattr(factory, "Ct2Translator", lambda *a, **k: FakeTranslator(lambda s: s))
    cfg = Config()
    cfg.paths.data_dir = str(tmp_path)
    cfg.translator.model_dir = str(tmp_path / "default-model")  # the default model's folder: not this one's
    translator = factory.local_translator(cfg, "opus-mt-big", None)
    translator.warm_up()
    assert translator.model_id == "opus-mt-big" and asked == ["opus-mt-big"]


def test_a_new_game_reports_a_fallback_again():
    from app.gui.worker import TranslationWorker

    w = TranslationWorker.__new__(TranslationWorker)
    w._fell_back = set()
    sent = []

    class _Signal:
        def emit(self, *args):
            sent.append(args)

    w.fallback = _Signal()
    assert w._report_fallback("live", "Gemini", "opus-mt-en-vi", "timeout")
    assert not w._report_fallback("live", "Gemini", "opus-mt-en-vi", "timeout")
    w._forget_fallbacks()  # set_game: the user may have fixed it; say it again if it happens again
    assert w._report_fallback("live", "Gemini", "opus-mt-en-vi", "timeout")
    assert len(sent) == 2


def test_a_failing_cloud_translator_is_reported_as_a_fallback(qtbot, run_worker, tmp_path, monkeypatch):
    from app.secrets import KeyStore
    from app.translate import remote

    class Down:
        name, model = "Gemini", "gemini-2.5-flash"

        def complete(self, system, user, timeout_s):
            raise remote.RemoteError("network", "Gemini")

    KeyStore(tmp_path).set("gemini", "k")
    monkeypatch.setattr(remote, "make_client", lambda *a, **kw: Down())
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload=_game(tmp_path, providers={"one_shot": "gemini",
                                                                                  "live": "local"})))
    w.submit(Job(2, "region", IMG, (0, 0)))
    _wait(qtbot, rec, 2)
    fell = [e[1:] for e in rec.of("fallback")]
    assert len(fell) == 1 and fell[0][:3] == ("one_shot", "Gemini", "opus-mt-en-vi")
    assert rec.of("used")[-1][1:] == ("one_shot", "Windows OCR", "opus-mt-en-vi")  # not "Gemini"
