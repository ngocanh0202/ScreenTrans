import time
from threading import Event

import pytest
from PIL import Image

from app.cache import TranslationCache
from app.glossary import Glossary
from app.gui.worker import Job, TranslationWorker, start_worker
from app.ocr.base import Line
from app.pipeline import Pipeline
from app.translate.base import ModelNotFound
from fakes import FakeOcr, FakeTranslator

IMG = Image.new("RGB", (10, 10))
LINES = [Line("Druvis Ill", 37, 13, 149, 29), Line("Hello there.", 26, 78, 500, 31),
         Line("Far below.", 26, 300, 300, 31)]


def _factory(delay=0.0, fail=None):
    def factory(progress):
        if fail:
            raise fail
        progress(5, 10)
        tr = FakeTranslator(lambda s: (time.sleep(delay), "VI " + s)[1])
        return Pipeline(FakeOcr(LINES), tr, Glossary([]), TranslationCache(100, None))
    return factory


class Recorder:
    """Collects worker signals; connected before the thread starts (no cross-thread connect races)."""

    def __init__(self):
        self.events = []

    def attach(self, w: TranslationWorker) -> None:
        w.ready.connect(lambda: self.events.append(("ready",)))
        w.failed.connect(lambda msg: self.events.append(("failed", msg)))
        w.so_far.connect(lambda i, segs: self.events.append(("so_far", i, [s.translation for s in segs])))
        w.segment.connect(lambda i, seg: self.events.append(("segment", i, seg.source)))
        w.job_done.connect(lambda i, segs: self.events.append(("done", i, segs)))
        w.job_failed.connect(lambda i, why: self.events.append(("job_failed", i, why)))
        w.job_started.connect(lambda i: self.events.append(("started", i)))
        w.notice.connect(lambda msg: self.events.append(("notice", msg)))
        w.ocr_done.connect(lambda i, per: self.events.append(("ocr_done", i, per)))
        w.stage.connect(lambda text: self.events.append(("stage", text)))
        w.prepared.connect(lambda mode: self.events.append(("prepared", mode)))

    def of(self, kind):
        return [e for e in self.events if e[0] == kind]


@pytest.fixture
def run_worker(qtbot):
    threads = []

    def make(factory=None, **kw):
        rec = Recorder()
        thread, w = start_worker(factory or _factory(**kw), connect=rec.attach)
        threads.append(thread)
        return w, rec

    yield make
    for thread in threads:
        thread.quit()
        assert thread.wait(5000)


def test_ready_then_region_job(qtbot, run_worker):
    w, rec = run_worker()
    w.submit(Job(1, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: bool(rec.of("done")), timeout=5000)
    _, job_id, segments = rec.of("done")[0]
    assert job_id == 1
    assert [s.kind for s in segments] == ["name", "text", "text"]
    assert segments[1].translation == "VI Hello there."


def test_progress_and_ready_signals():
    w = TranslationWorker(_factory())
    events = []
    w.progress.connect(lambda done, total: events.append(("progress", done, total)))
    w.ready.connect(lambda: events.append(("ready",)))
    w.start()
    assert events == [("progress", 5, 10), ("ready",)]


def test_fullscreen_emits_segments_progressively(qtbot, run_worker):
    w, rec = run_worker()
    w.submit(Job(7, "fullscreen", IMG, (0, 0)))
    qtbot.waitUntil(lambda: bool(rec.of("done")), timeout=5000)
    assert rec.of("segment") == [("segment", 7, "Druvis III"), ("segment", 7, "Hello there."),
                                 ("segment", 7, "Far below.")]
    assert rec.events.index(rec.of("segment")[-1]) < rec.events.index(rec.of("done")[0])


def test_only_latest_pending_job_runs(qtbot, run_worker):
    release = Event()

    def held(s):
        assert release.wait(10)
        return "VI " + s

    w, rec = run_worker(lambda progress: Pipeline(FakeOcr(LINES), FakeTranslator(held), Glossary([]),
                                                  TranslationCache(100, None)))
    try:
        qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
        w.submit(Job(1, "region", IMG, (0, 0)))
        qtbot.waitUntil(lambda: ("started", 1) in rec.events, timeout=5000)  # job 1 runs until `release`
        w.submit(Job(2, "region", IMG, (0, 0)))
        w.submit(Job(3, "region", IMG, (0, 0)))
    finally:
        release.set()
    qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")), timeout=10000)
    assert ("job_failed", 2, "superseded") in rec.events
    assert [e[1] for e in rec.of("done")] == [1, 3]


def test_factory_failure_reports_and_fails_jobs(qtbot, run_worker):
    w, rec = run_worker(fail=ModelNotFound("no model here"))
    qtbot.waitUntil(lambda: bool(rec.of("failed")), timeout=5000)
    assert "no model here" in rec.of("failed")[0][1]
    w.submit(Job(4, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: bool(rec.of("job_failed")), timeout=5000)
    assert rec.of("job_failed")[0][1] == 4 and "no model here" in rec.of("job_failed")[0][2]


def test_job_submitted_before_ready_still_runs():
    w = TranslationWorker(_factory())
    done = []
    w.job_done.connect(lambda i, segs: done.append(i))
    w.submit(Job(9, "region", IMG, (0, 0)))
    w.start()
    assert done == [9]


def test_live_ocr_returns_paragraphs_per_image(qtbot, run_worker):
    w, rec = run_worker()
    got = []
    w.ocr_done.connect(lambda i, per: got.append((i, per)))
    w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG, IMG]))
    qtbot.waitUntil(lambda: bool(got), timeout=5000)
    job_id, per = got[0]
    assert job_id == 3 and len(per) == 2
    assert [p.text for p in per[0]] == ["Druvis III", "Hello there.", "Far below."]


def test_live_translate_emits_partials_grouped_per_region(qtbot, run_worker):
    from app.text.postprocess import Paragraph

    w, rec = run_worker()
    parts = []
    w.partial.connect(lambda i, segs: parts.append(segs))
    a = Paragraph("text", "One.", ["One."], 0, 0, 10, 10)
    b = Paragraph("text", "Two.", ["Two."], 0, 20, 10, 30)
    w.submit(Job(4, "live_translate", None, (0, 0), paragraphs=[[a], [b]]))
    qtbot.waitUntil(lambda: bool(rec.of("done")), timeout=5000)
    assert len(parts) >= 2 and all(len(p) == 2 for p in parts)
    final = rec.of("done")[0][2]
    assert [[s.translation for s in g] for g in final] == [["VI One."], ["VI Two."]]


def test_only_the_chosen_hy_mt_stays_loaded(qtbot, run_worker, monkeypatch, tmp_path):
    from app.translate import providers

    closed = []

    def construct(provider, *_):
        tr = FakeTranslator(lambda source: f"{provider} {source}")
        tr.close = lambda: closed.append(provider)
        return tr

    monkeypatch.setattr(providers, "construct", construct)
    w, rec = run_worker()

    def play(job, provider):
        w.submit(Job(job, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path), "provider": provider}))
        w.submit(Job(job + 1, "region", IMG, (0, 0)))
        qtbot.waitUntil(lambda: any(e[1] == job + 1 for e in rec.of("done")), timeout=5000)

    play(1, "hy-mt")
    play(3, "hy-mt")
    assert closed == []  # the same one: it stays loaded for the next game
    play(5, "hy-mt3")
    assert closed == ["hy-mt"]
    play(7, "local")
    assert closed[1:] == ["hy-mt3"] or closed[1:] == ["hy-mt", "hy-mt3"]


@pytest.mark.parametrize("hy_mt", ["hy-mt", "hy-mt3"])
def test_hy_mt_live_runs_one_sentence_at_a_time_and_ends_when_live_stops(qtbot, run_worker, monkeypatch, tmp_path, hy_mt):
    from app.text.postprocess import Paragraph
    from app.translate import providers

    translated = []
    tr = FakeTranslator(lambda source: "VI " + source)
    tr.live = False

    def translate(texts):
        assert tr.live
        translated.extend(texts)
        return ["VI " + text for text in texts]

    tr.translate = translate
    monkeypatch.setattr(providers, "construct", lambda provider, *_: tr if provider == hy_mt else None)
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path),
                                                     "provider": hy_mt}))
    qtbot.waitUntil(lambda: any(e[1] == 1 for e in rec.of("done")))
    first = Paragraph("text", "First.", ["First."], 0, 0, 100, 20)
    second = Paragraph("text", "Second.", ["Second."], 0, 30, 100, 50)
    w.submit(Job(2, "live_translate", None, (0, 0), paragraphs=[[first, second]],
                 live_active=lambda: not translated))
    qtbot.waitUntil(lambda: ("job_failed", 2, "superseded") in rec.events)
    assert translated == ["First."]


def _hy_mt_game(qtbot, run_worker, monkeypatch, tmp_path, tr, provider="hy-mt3"):
    from app.translate import providers

    monkeypatch.setattr(providers, "construct", lambda *_: tr)
    w, rec = run_worker()
    w.submit(Job(1, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path), "provider": provider}))
    qtbot.waitUntil(lambda: any(e[1] == 1 for e in rec.of("done")))
    return w, rec


@pytest.mark.parametrize("desktop", [False, True])
def test_hy_mt_shows_each_sentence_of_a_region_when_it_is_ready(qtbot, run_worker, monkeypatch, tmp_path, desktop):
    w, rec = _hy_mt_game(qtbot, run_worker, monkeypatch, tmp_path, FakeTranslator(lambda s: "HY " + s))
    w.submit(Job(2, "fullscreen" if desktop else "region", IMG, (0, 0), desktop=desktop))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")))
    done = [s.translation for s in rec.of("done")[-1][2] if s.kind == "text"]
    shown = [[t for t in e[2] if t is not None] for e in rec.of("so_far")]
    assert len(done) >= 2 and shown == [done[:i] for i in range(1, len(done) + 1)]  # nothing that is still "…" only


def test_other_translators_show_a_region_at_once(qtbot, run_worker):
    w, rec = run_worker()
    w.submit(Job(1, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: bool(rec.of("done")), timeout=5000)
    assert not rec.of("so_far")


@pytest.mark.parametrize("how", ["again", "other", "closed"])
def test_hy_mt_gives_up_a_sentence_nobody_waits_for(qtbot, run_worker, monkeypatch, tmp_path, how):
    from app.translate.base import Withdrawn

    at_work, tr = Event(), FakeTranslator(lambda s: "HY " + s)
    tr.before_request, tr.close = None, lambda: None
    plain, given_up = tr.translate, []

    def translate(texts):
        at_work.set()
        if given_up:
            return plain(texts)
        for _ in range(300):
            time.sleep(0.01)
            try:
                tr.before_request()
            except Withdrawn:
                given_up.append(True)
                raise
        return plain(texts)

    tr.translate = translate
    w, rec = _hy_mt_game(qtbot, run_worker, monkeypatch, tmp_path, tr)
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(at_work.is_set)
    if how == "again":
        w.submit(Job(3, "region", IMG, (0, 0)))
    elif how == "other":
        w.submit(Job(3, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path), "provider": "local"}))
    else:
        w.shutdown()
    qtbot.waitUntil(lambda: bool(given_up), timeout=2000)
    if how != "closed":
        qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")))
        assert ("job_failed", 2, "superseded") in rec.events


@pytest.mark.parametrize("provider, given_up", [("hy-mt3", True), ("local", False)])
def test_live_text_that_is_gone_is_given_up_by_hy_mt_only(qtbot, run_worker, monkeypatch, tmp_path, provider, given_up):
    from app.text.postprocess import Paragraph

    shown = [True]

    def translate(text):
        shown[0] = False  # the text changes while the first sentence is translated
        return "VI " + text

    w, rec = _hy_mt_game(qtbot, run_worker, monkeypatch, tmp_path, FakeTranslator(translate), provider)
    texts = [Paragraph("text", s, [s], 0, 0, 100, 20) for s in ("First.", "Second.")]
    w.submit(Job(2, "live_translate", None, (0, 0), paragraphs=[texts], live_active=lambda: True,
                 on_screen=lambda: shown[0]))
    qtbot.waitUntil(lambda: ("job_failed", 2, "superseded") in rec.events or any(e[1] == 2 for e in rec.of("done")))
    assert (("job_failed", 2, "superseded") in rec.events) == given_up


def test_live_jobs_never_supersede_user_jobs(qtbot, run_worker):
    allow_translation = Event()

    def translate(text):
        assert allow_translation.wait(10)
        return "VI " + text

    def factory(_progress):
        return Pipeline(FakeOcr(LINES), FakeTranslator(translate), Glossary([]), TranslationCache(100, None))

    w, rec = run_worker(factory=factory)
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "region", IMG, (0, 0)))
    try:
        qtbot.waitUntil(lambda: ("started", 1) in rec.events, timeout=5000)
        w.submit(Job(2, "region", IMG, (0, 0)))
        w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG]))
        w.submit(Job(4, "live_ocr", None, (0, 0), images=[IMG]))
    finally:
        allow_translation.set()
    qtbot.waitUntil(lambda: len(rec.of("done")) == 2, timeout=10000)
    assert [e[1] for e in rec.of("job_failed")] == [3]
    assert sorted(e[1] for e in rec.of("done")) == [1, 2]


def test_live_ocr_keeps_an_empty_slot_for_a_missing_image(qtbot, run_worker):
    w, rec = run_worker()
    got = []
    w.ocr_done.connect(lambda i, per: got.append(per))
    w.submit(Job(5, "live_ocr", None, (0, 0), images=[None, IMG]))
    qtbot.waitUntil(lambda: bool(got), timeout=5000)
    assert got[0][0] is None and len(got[0][1]) == 3


def test_correct_and_set_game_jobs_are_never_superseded_and_apply_to_later_jobs(qtbot, run_worker, tmp_path):
    import json as _json

    w, rec = run_worker(delay=0.2)
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: ("started", 1) in rec.events, timeout=5000)
    w.submit(Job(2, "correct", None, (0, 0), payload={
        "corrections": [["Hello there.", "VI Hello there.", "Chào cậu."]], "terms": [["Arcanist", None]]}))
    gl = tmp_path / "g.json"
    gl.write_text(_json.dumps({"entries": []}), encoding="utf-8")
    w.submit(Job(3, "set_game", None, (0, 0), payload={
        "game": "b.exe", "glossaries": [str(gl)], "overrides": {"Far below.": "Tít dưới."}}))
    w.submit(Job(4, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 4 for e in rec.of("done")), timeout=10000)
    assert rec.of("job_failed") == []
    segs = [e for e in rec.of("done") if e[1] == 4][0][2]
    assert [s.translation for s in segs[1:]] == ["VI Hello there.", "Tít dưới."]  # set_game replaced overrides


def test_correct_job_overrides_the_next_translation(qtbot, run_worker):
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "correct", None, (0, 0), payload={"corrections": [["Hello there.", "x", "Chào cậu."]], "terms": []}))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    segs = [e for e in rec.of("done") if e[1] == 2][0][2]
    assert segs[1].translation == "Chào cậu."


def test_a_correction_for_another_game_changes_nothing_of_this_one(qtbot, tmp_path):
    from app.datalog import CorrectionLogger

    log = CorrectionLogger(tmp_path / "corrections.jsonl", True)
    pipeline = Pipeline(FakeOcr(LINES), FakeTranslator(lambda s: "VI " + s), Glossary([]), TranslationCache(100, None),
                        game="b.exe", corrections=log)
    worker = TranslationWorker(lambda progress: pipeline)
    worker._pipeline = pipeline
    for game in ("a.exe", "b.exe"):
        worker._run(Job(1, "correct", None, (0, 0), payload={
            "game": game, "corrections": [["Hello there.", "x", f"Chào {game}"]], "terms": [[f"Term {game}", None]]}))
        assert pipeline.overrides == ({} if game == "a.exe" else {"Hello there.": "Chào b.exe"})
        assert list(pipeline.glossary.terms_in(["Term a.exe", "Term b.exe"])) == ([] if game == "a.exe" else ["Term b.exe"])
    rows = (tmp_path / "corrections.jsonl").read_text(encoding="utf-8").splitlines()
    assert ['"game": "a.exe"' in rows[0], '"game": "b.exe"' in rows[1]] == [True, True]  # each under its own game


def test_live_translate_does_not_supersede_a_waiting_live_ocr(qtbot, run_worker):
    w, rec = run_worker(delay=0.3)
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: ("started", 1) in rec.events, timeout=5000)
    w.submit(Job(2, "live_ocr", None, (0, 0), images=[IMG]))
    w.submit(Job(3, "live_translate", None, (0, 0), paragraphs=[[]]))
    qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")), timeout=10000)
    assert rec.of("job_failed") == []


def test_set_game_switches_the_ocr_engine_but_live_keeps_the_fast_one(qtbot, run_worker, monkeypatch):
    from app.ocr import engines
    from app.ocr.base import Line

    slow = FakeOcr([Line("Slow engine.", 0, 0, 100, 20)])
    monkeypatch.setattr(engines, "create", lambda name: slow)
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload={"game": "g", "glossaries": [], "overrides": {}, "ocr": "rapid"}))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    assert [s.source for s in [e for e in rec.of("done") if e[1] == 2][0][2]] == ["Slow engine."]
    w.submit(Job(3, "live_ocr", None, (0, 0), images=[IMG]))
    qtbot.waitUntil(lambda: bool(rec.of("ocr_done")), timeout=5000)
    assert "Slow engine." not in [p.text for p in rec.of("ocr_done")[0][2][0]]  # Live: the fast default engine


def test_an_ocr_engine_that_fails_to_load_falls_back_with_a_notice(qtbot, run_worker, monkeypatch):
    from app.ocr import engines

    def boom(name):
        raise RuntimeError("no onnxruntime")

    monkeypatch.setattr(engines, "create", boom)
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload={"game": "g", "glossaries": [], "overrides": {}, "ocr": "rapid"}))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    notes = [e[1] for e in rec.of("notice")]
    assert len(notes) == 1 and "RapidOCR" in notes[0]


@pytest.mark.parametrize("mode", ["region", "fullscreen"])
def test_lazy_ocr_failure_falls_back_on_the_same_capture(qtbot, run_worker, monkeypatch, mode):
    from app.ocr import engines

    calls = []

    def recognize(image):
        calls.append(image)
        raise RuntimeError("could not open model")

    engine = FakeOcr([])
    monkeypatch.setattr(engine, "recognize", recognize)
    monkeypatch.setattr(engines, "create", lambda name: engine)
    worker, recording = run_worker()
    worker.submit(Job(1, "set_game", None, (0, 0), payload={"game": "g", "ocr": "rapid"}))
    worker.submit(Job(2, mode, IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(event[1] == 2 for event in recording.of("done")), timeout=5000)
    worker.submit(Job(3, mode, IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(event[1] == 3 for event in recording.of("done")), timeout=5000)

    assert calls == [IMG]
    assert all("Hello there." in [segment.source for segment in event[2]]
               for event in recording.of("done") if event[1] in (2, 3))
    (notice,) = recording.of("notice")
    assert "PP-OCRv6 Small" in notice[1] and "dùng Windows OCR" in notice[1]


class FakeLlm:
    name = "Gemini"

    def __init__(self, model):
        self.model = model
        self.timeouts = []

    def complete(self, system, user, timeout_s):
        import json

        self.timeouts.append(timeout_s)
        sentences = json.loads(user.rsplit(chr(10), 1)[1])
        return json.dumps({"translations": [f"LLM {s}" for s in sentences]})


def _llm_game(tmp_path, provider="gemini"):
    return {"game": "g", "glossaries": [], "overrides": {}, "provider": provider,
            "llm": {"model": "m1", "url": "", "daily_limit": 50000, "data_dir": str(tmp_path)}}


def test_set_game_switches_the_translation_engine_with_timeouts_per_job(qtbot, run_worker, monkeypatch, tmp_path):
    from app.secrets import KeyStore
    from app.translate import remote

    clients = []
    monkeypatch.setattr(remote, "make_client", lambda engine, key, model="", url="", **kw: clients.append(
        (engine, key, FakeLlm(model))) or clients[-1][2])
    KeyStore(tmp_path).set("gemini", "AIza-1")
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_llm_game(tmp_path)))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    segs = [e for e in rec.of("done") if e[1] == 2][0][2]
    assert [s.translation for s in segs if s.kind == "text"] == ["LLM Hello there.", "LLM Far below."]
    assert clients[0][:2] == ("gemini", "AIza-1") and clients[0][2].timeouts == [6.0]
    from app.text.postprocess import Paragraph

    para = Paragraph("text", "New line.", ["New line."], 0, 0, 100, 20)
    w.submit(Job(3, "live_translate", None, (0, 0), paragraphs=[[para]]))
    qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")), timeout=5000)
    assert clients[0][2].timeouts == [6.0, 2.5]
    w.submit(Job(4, "set_game", None, (0, 0), payload=_llm_game(tmp_path, "local")))
    w.submit(Job(5, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 5 for e in rec.of("done")), timeout=5000)
    segs = [e for e in rec.of("done") if e[1] == 5][0][2]
    assert [s.translation for s in segs if s.kind == "text"][0].startswith("VI ")


def test_a_remote_engine_without_a_key_stays_local_with_one_notice(qtbot, run_worker, tmp_path):
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_llm_game(tmp_path, "claude")))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    segs = [e for e in rec.of("done") if e[1] == 2][0][2]
    assert [s.translation for s in segs if s.kind == "text"][0].startswith("VI ")
    notes = [e[1] for e in rec.of("notice")]
    assert len(notes) == 1 and "Claude" in notes[0] and "key" in notes[0]


def test_set_game_passes_notes_and_corrections_to_the_remote_engine(qtbot, run_worker, monkeypatch, tmp_path):
    from app.secrets import KeyStore
    from app.translate import remote

    clients = []

    class Recording(FakeLlm):
        def __init__(self, model):
            super().__init__(model)
            self.users = []

        def complete(self, system, user, timeout_s):
            self.users.append(user)
            return super().complete(system, user, timeout_s)

    monkeypatch.setattr(remote, "make_client", lambda engine, key, model="", url="", **kw: clients.append(
        Recording(model)) or clients[-1])
    KeyStore(tmp_path).set("gemini", "AIza-1")
    payload = _llm_game(tmp_path)
    payload["llm"]["notes"] = "Vertin: nữ."
    payload["overrides"] = {"You're late.": "Em đến muộn đấy."}
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload=payload))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    user = clients[0].users[0]
    assert "Về game:\nVertin: nữ." in user and "- You're late. → Em đến muộn đấy." in user


def test_an_engine_that_cannot_start_falls_back_with_a_notice(qtbot, run_worker, monkeypatch, tmp_path):
    from app.secrets import KeyStore
    from app.translate import remote

    def boom(*a, **kw):
        raise ImportError("No module named 'anthropic'")

    monkeypatch.setattr(remote, "make_client", boom)
    KeyStore(tmp_path).set("claude", "sk-ant-1")
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_llm_game(tmp_path, "claude")))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    assert not rec.of("job_failed")
    segs = [e for e in rec.of("done") if e[1] == 2][0][2]
    assert [s.translation for s in segs if s.kind == "text"][0].startswith("VI ")
    notes = [e[1] for e in rec.of("notice")]
    assert len(notes) == 1 and "Claude" in notes[0] and "anthropic" not in notes[0]


def test_live_ocr_is_not_held_up_by_a_slow_translation(qtbot):  # review #8
    """Signals go to a QObject on the main thread, like TrayApp (lambdas would run on the busy worker thread)."""
    from PySide6.QtCore import QObject, Slot

    from app.text.postprocess import Paragraph

    class Sink(QObject):
        def __init__(self):
            super().__init__()
            self.events = []

        @Slot(int, object)
        def ocr(self, i, per):
            self.events.append(("ocr_done", i))

        @Slot(int, object)
        def done(self, i, segs):
            self.events.append(("done", i))

        @Slot(int)
        def started(self, i):
            self.events.append(("started", i))

    sink = Sink()

    def connect(w):
        w.ocr_done.connect(sink.ocr)
        w.job_done.connect(sink.done)
        w.job_started.connect(sink.started)

    thread, w = start_worker(_factory(delay=0.4), connect=connect)
    try:
        qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
        paras = [Paragraph("text", f"Line {n}.", [f"Line {n}."], 0, 30 * n, 100, 30 * n + 20) for n in range(3)]
        w.submit(Job(1, "live_translate", None, (0, 0), paragraphs=[paras]))  # ~1.2 s (a slow remote call)
        qtbot.waitUntil(lambda: ("started", 1) in sink.events, timeout=5000)
        w.submit(Job(2, "live_ocr", None, (0, 0), images=[IMG]))
        qtbot.waitUntil(lambda: ("ocr_done", 2) in sink.events, timeout=5000)
        assert ("done", 1) not in sink.events  # the screen was read while the translation still ran
        qtbot.waitUntil(lambda: ("done", 1) in sink.events, timeout=5000)
    finally:
        thread.quit()
        assert thread.wait(5000)


def test_both_modes_share_the_client_with_their_own_time_limits(qtbot, run_worker, monkeypatch, tmp_path):
    from app.secrets import KeyStore
    from app.text.postprocess import Paragraph
    from app.translate import remote

    clients = {}
    monkeypatch.setattr(remote, "make_client", lambda engine, key, model="", url="", **kw: clients.setdefault(
        model, FakeLlm(model)))
    KeyStore(tmp_path).set("gemini", "AIza-1")
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload=_llm_game(tmp_path)))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)
    para = Paragraph("text", "New line.", ["New line."], 0, 0, 100, 20)
    w.submit(Job(3, "live_translate", None, (0, 0), paragraphs=[[para]]))
    qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")), timeout=5000)
    assert list(clients) == ["m1"] and clients["m1"].timeouts == [6.0, 2.5]


def test_ocr_scale_reaches_both_windows_ocr_engines_before_and_after_start():
    from app.ocr.windows_ocr import WindowsOcr

    def factory(progress):
        return Pipeline(WindowsOcr(), FakeTranslator(lambda s: s), Glossary([]), TranslationCache(10, None))

    w = TranslationWorker(factory)
    w.set_ocr_scale(2.0)  # chosen while the model is still loading
    w.start()
    assert w._pipeline.ocr.upscale == 2.0 and w._live_ocr.upscale == 2.0
    assert w._live_ocr is not w._pipeline.ocr  # Live keeps its own instance
    w.set_ocr_scale(1.5)
    assert w._pipeline.ocr.upscale == 1.5 and w._live_ocr.upscale == 1.5


class _WarmTranslator(FakeTranslator):
    lazy = True  # like factory.LazyCt2: the worker's start() must not load it

    def __init__(self, fail=None):
        super().__init__(lambda s: "VI " + s)
        self.warmed = 0
        self.fail = fail

    def warm_up(self):
        if self.fail:
            raise self.fail
        self.warmed += 1


class _ThreadOcr(FakeOcr):
    def __init__(self):
        super().__init__([])
        self.threads = []

    def recognize(self, img):
        import threading

        self.threads.append(threading.current_thread().name)
        return super().recognize(img)


def _warm_factory(translator, ocr):
    return lambda progress: Pipeline(ocr, translator, Glossary([]), TranslationCache(100, None))


@pytest.mark.parametrize("with_context", [True, False])  # no game yet: warm the active translator
def test_prepare_loads_the_translator_and_the_modes_ocr_with_stages(qtbot, run_worker, tmp_path, with_context):
    from app import loading

    fake, ocr = _WarmTranslator(), _ThreadOcr()
    w, rec = run_worker(factory=_warm_factory(fake, ocr))
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    assert fake.warmed == 0  # a lazy model waits for prepare
    if with_context:
        w.submit(Job(1, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path),
                                                         "provider": "local"}))
    w.submit(Job(2, "prepare", None, (0, 0), payload={"mode": "live"}))
    qtbot.waitUntil(lambda: ("prepared", "live") in rec.events, timeout=5000)
    assert [e[1] for e in rec.of("stage")] == [loading.MODEL, loading.OCR, loading.READY]
    assert fake.warmed == 1
    assert ocr.threads == ["live-ocr"]  # Live's own OCR instance is used only on its own thread
    assert any(e[1] == 2 for e in rec.of("done"))


def test_prepare_stops_waiting_for_a_busy_live_ocr_on_shutdown():
    import threading

    release = threading.Event()

    class StuckOcr(FakeOcr):
        def recognize(self, img):
            release.wait(10)
            return []

    w = TranslationWorker(_warm_factory(_WarmTranslator(), StuckOcr([])))
    w.start()
    waiter = threading.Thread(target=w._prepare_live_ocr)
    waiter.start()
    time.sleep(0.2)  # the OCR thread is now stuck warming
    w.shutdown()
    waiter.join(2)
    stopped = not waiter.is_alive()
    release.set()
    assert stopped


def test_prepare_one_shot_warms_the_worker_ocr(qtbot, run_worker):
    fake, ocr = _WarmTranslator(), _ThreadOcr()
    w, rec = run_worker(factory=_warm_factory(fake, ocr))
    w.submit(Job(1, "prepare", None, (0, 0), payload={"mode": "one_shot"}))
    w.submit(Job(2, "prepare", None, (0, 0), payload={"mode": "one_shot"}))  # control jobs: never superseded
    qtbot.waitUntil(lambda: len(rec.of("prepared")) == 2, timeout=5000)
    assert fake.warmed == 2 and len(ocr.threads) == 2 and "live-ocr" not in ocr.threads
    assert not rec.of("job_failed")


def test_prepare_failure_is_a_job_failure(qtbot, run_worker):
    from app import loading

    w, rec = run_worker(factory=_warm_factory(_WarmTranslator(fail=RuntimeError("no disk")), _ThreadOcr()))
    w.submit(Job(1, "prepare", None, (0, 0), payload={"mode": "live"}))
    qtbot.waitUntil(lambda: bool(rec.of("job_failed")), timeout=5000)
    assert rec.of("job_failed") == [("job_failed", 1, "no disk")]
    assert loading.READY not in [e[1] for e in rec.of("stage")] and not rec.of("prepared")


def test_prepare_with_an_online_provider_downloads_nothing(qtbot, run_worker, monkeypatch, tmp_path):
    from app import factory
    from app.config import Config
    from app.secrets import KeyStore
    from app.translate import remote

    resolved = []
    monkeypatch.setattr(factory, "resolve_model_dir", lambda *a: resolved.append(1) or tmp_path)
    monkeypatch.setattr(factory, "Ct2Translator", lambda *a, **k: FakeTranslator(lambda s: s))
    monkeypatch.setattr(remote, "make_client", lambda engine, key, model="", url="", **kw: FakeLlm(model))
    KeyStore(tmp_path).set("gemini", "AIza-1")
    cfg = Config()
    cfg.paths.data_dir = str(tmp_path)
    w, rec = run_worker(factory=_warm_factory(factory.LazyCt2(cfg, None, None), _ThreadOcr()))
    w.submit(Job(1, "set_game", None, (0, 0), payload={
        "game": "g", "data_dir": str(tmp_path), "provider": "gemini",
        "llm": {"model": "m1", "url": "", "daily_limit": 50000, "data_dir": str(tmp_path)}}))
    w.submit(Job(2, "prepare", None, (0, 0), payload={"mode": "live"}))
    qtbot.waitUntil(lambda: ("prepared", "live") in rec.events, timeout=5000)
    assert resolved == []  # neither start() nor prepare loads the local model for an online provider


@pytest.mark.parametrize("provider", ["hy-mt", "firefox"])
def test_prepare_starts_an_on_device_helper_before_ready(qtbot, run_worker, monkeypatch, tmp_path, provider):
    from types import SimpleNamespace

    from app import loading
    from app.translate import providers
    from app.translate.firefox import FirefoxTranslate
    from app.translate.hy_mt import HyMtTranslate

    def helper_started():  # on the worker thread; stage events reach rec later, queued to this thread
        rec.events.append(("helper",))

    if provider == "hy-mt":
        tr = HyMtTranslate.__new__(HyMtTranslate)
        tr._start = helper_started
    else:
        tr = FirefoxTranslate.__new__(FirefoxTranslate)
        tr._process = None

        def translate(texts):
            helper_started()
            tr._process = SimpleNamespace(poll=lambda: None)
            return ["Xin chào."]

        tr.translate = translate
    monkeypatch.setattr(providers, "construct", lambda name, *_: tr if name == provider else None)
    w, rec = run_worker(factory=_warm_factory(_WarmTranslator(), _ThreadOcr()))
    w.submit(Job(1, "set_game", None, (0, 0), payload={"data_dir": str(tmp_path),
                                                     "provider": provider}))
    w.submit(Job(2, "prepare", None, (0, 0), payload={"mode": "live"}))
    qtbot.waitUntil(lambda: ("prepared", "live") in rec.events, timeout=5000)
    assert rec.of("helper") == [("helper",)]
    assert rec.events.index(("helper",)) < rec.events.index(("stage", loading.READY))


def test_lazy_ct2_warm_up_downloads_once(monkeypatch, tmp_path):
    from app import factory
    from app.config import Config

    calls = []
    monkeypatch.setattr(factory, "resolve_model_dir", lambda *a: calls.append(1) or tmp_path)
    monkeypatch.setattr(factory, "Ct2Translator", lambda *a, **k: object())
    cfg = Config()
    cfg.paths.data_dir = str(tmp_path)
    t = factory.LazyCt2(cfg, None, None)
    t.warm_up()
    t.warm_up()
    assert calls == [1]


def test_download_text():
    from app import loading

    assert loading.download_text(120_400_000, 300_000_000) == "Đang tải model dịch… 120/300 MB"


def test_one_shot_shows_the_subtitle_passage_without_translating(qtbot, run_worker):
    """Phụ đề dịch sẵn: the game's subtitles know the text on screen, so the translator is not asked."""
    from app.subtitles import Entry, Index, SubtitleFile

    subs = Index(SubtitleFile("", "", "", [Entry("Hello there. Far below.", "Xin chào. Phía dưới xa.")]))
    w, rec = run_worker()
    qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
    w.submit(Job(1, "set_game", None, (0, 0), payload={"game": "g", "glossaries": [], "overrides": {},
                                                       "subtitles": subs}))
    w.submit(Job(2, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 2 for e in rec.of("done")), timeout=5000)  # (a newer job supersedes)
    w.submit(Job(3, "fullscreen", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 3 for e in rec.of("done")), timeout=5000)
    for job in (2, 3):
        segs = [e for e in rec.of("done") if e[1] == job][0][2]
        assert [(s.kind, s.translation) for s in segs] == [("name", None), ("text", "Xin chào. Phía dưới xa.")]
    assert ("segment", 3, "Hello there.\nFar below.") in rec.events
    assert w._pipeline.translator.calls == []
    w.submit(Job(4, "set_game", None, (0, 0), payload={"game": "h", "glossaries": [], "overrides": {}}))
    w.submit(Job(5, "region", IMG, (0, 0)))
    qtbot.waitUntil(lambda: any(e[1] == 5 for e in rec.of("done")), timeout=5000)
    assert [e for e in rec.of("done") if e[1] == 5][0][2][1].translation == "VI Hello there."  # another game


@pytest.mark.parametrize("before_start", [True, False])
def test_turning_pair_logging_off_and_on_while_running(tmp_path, before_start):
    from app.datalog import PairLogger

    path, texts = tmp_path / "translations.jsonl", iter(["One.", "Two.", "Three."])
    ocr = FakeOcr([])

    def factory(progress):
        return Pipeline(ocr, FakeTranslator(lambda s: "VI " + s), Glossary([]), TranslationCache(100, None),
                        pair_logger=PairLogger(path, True))

    def translate():
        ocr.lines = [Line(next(texts), 26, 78, 500, 31)]
        w._run(Job(1, "region", IMG, (0, 0)))

    def logged():
        return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0

    w = TranslationWorker(factory)
    if before_start:  # the pipeline is still being built
        w.set_save_pairs(False)
        w.start()
    else:
        w.start()
        translate()
        assert logged() == 1
        w.set_save_pairs(False)
    size = logged()
    translate()
    assert logged() == size
    w.set_save_pairs(True)
    translate()
    assert logged() == size + 1
    w.shutdown()
