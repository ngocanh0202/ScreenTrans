"""The user takes the text back while the request is still connecting: nothing of it leaves the computer.
Every connection of these tests goes to a server on 127.0.0.1, whatever address the client asks for."""
import http.client
import json
import socket
import threading

import pytest
from PIL import Image

from app.cache import TranslationCache
from app.glossary import Glossary
from app.gui.worker import SUPERSEDED, Job, start_worker
from app.ocr.base import Line
from app.pipeline import Pipeline
from app.translate.base import ProviderError, Withdrawn
from app.translate.google import GoogleTranslate
from app.translate.llm import LlmTranslator
from app.translate.remote import make_client
from app.usage import Usage
from fakes import FakeOcr, FakeTranslator

REPLY = json.dumps({"translations": ["Đèn đã sáng."]}, ensure_ascii=False)
BODIES = {
    "kaggle": REPLY,
    "gemini": json.dumps({"candidates": [{"content": {"parts": [{"text": REPLY}]}}]}),
    "openai": json.dumps({"choices": [{"message": {"content": REPLY}}]}),
    "google": json.dumps({"data": {"translations": [{"translatedText": "Đèn đã sáng."}]}}),
    "claude": json.dumps({"id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": "end_turn",
                          "stop_sequence": None, "content": [{"type": "text", "text": REPLY}],
                          "usage": {"input_tokens": 1, "output_tokens": 1}}),
}


class Server:
    """Answers each connection once and keeps every byte it was sent."""

    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.received, self.connections = b"", 0
        self.head, self.body = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n", b"{}"
        self.closed = threading.Condition()
        self.done = 0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            self.connections += 1
            with conn:
                conn.settimeout(5)
                self._answer(conn)
            with self.closed:
                self.done += 1
                self.closed.notify_all()

    def _answer(self, conn):
        data = b""
        try:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                data += chunk
                self.received += chunk
                head, end, body = data.partition(b"\r\n\r\n")
                sizes = [int(h.split(b":")[1]) for h in head.split(b"\r\n") if h.lower().startswith(b"content-length:")]
                if end and len(body) >= sum(sizes):
                    break
            conn.sendall(self.head + b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(self.body) + self.body)
        except OSError:
            pass

    def wait_closed(self, n):
        with self.closed:
            assert self.closed.wait_for(lambda: self.done >= n, 5)


@pytest.fixture
def server(monkeypatch):
    server, real = Server(), socket.create_connection
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.port}")
    server.asked, server.while_connecting = [], lambda: None

    def connect(address, *args, **kwargs):
        server.asked.append(address)
        conn = real(("127.0.0.1", server.port), *args, **kwargs)
        server.while_connecting()  # connected, and the client has not been told yet
        return conn

    monkeypatch.setattr(socket, "create_connection", connect)
    # https without a certificate: the providers' connections speak plainly to the server above
    monkeypatch.setattr(http.client.HTTPSConnection, "connect", http.client.HTTPConnection.connect)
    yield server
    server.listener.close()


class Choice:
    def __init__(self):
        self.wanted = True

    def check(self):
        if not self.wanted:
            raise Withdrawn

    def withdraw(self):
        self.wanted = False


def _translator(engine, tmp_path, notes):
    if engine == "google":
        return GoogleTranslate("invented")
    return LlmTranslator(engine, make_client(engine, "invented", url="http://server.invalid"),
                         FakeTranslator(lambda s: "LOCAL"), Usage(tmp_path), 50_000, notes.append)


@pytest.mark.parametrize("engine", list(BODIES))
def test_text_withdrawn_while_connecting_is_not_sent_and_the_next_one_is(server, tmp_path, engine):
    notes, choice, server.body = [], Choice(), BODIES[engine].encode()
    tr = _translator(engine, tmp_path, notes)
    tr.timeout_s = 30.0  # the first use of the Claude SDK loads much
    tr.before_request, server.while_connecting = choice.check, choice.withdraw
    with pytest.raises(Withdrawn):
        tr.translate(["The lamp is lit."])
    server.wait_closed(1)
    assert server.received == b"" and server.connections == 1
    assert notes == []  # not a failure: no notice, no waiting before the next request
    choice.wanted, server.while_connecting = True, lambda: None
    assert tr.translate(["The lamp is lit."]) == ["Đèn đã sáng."]
    assert b"The lamp is lit." in server.received and b"invented" in server.received


def test_a_check_is_gone_after_its_request(server, tmp_path):
    """Another request of the same thread (the list of models, a measurement) has nothing to do with it."""
    choice, server.body = Choice(), BODIES["kaggle"].encode()
    client = make_client("kaggle", "invented", url="http://server.invalid")
    tr = LlmTranslator("kaggle", client, FakeTranslator(str.upper), Usage(tmp_path), 50_000, lambda text: None)
    tr.before_request, server.while_connecting = choice.check, choice.withdraw
    with pytest.raises(Withdrawn):
        tr.translate(["The lamp is lit."])
    assert all(tr._pool.submit(client.complete, "S", "U", 5.0).result(5) == REPLY for _ in range(4))


def test_two_requests_at_a_time_have_each_their_own_check(server, tmp_path):
    server.body = BODIES["kaggle"].encode()
    client = make_client("kaggle", "invented", url="http://server.invalid")
    both, choices, results = threading.Barrier(2), [Choice(), Choice()], {}
    server.while_connecting = lambda: (both.wait(5), choices[0].withdraw())
    translators = [LlmTranslator("kaggle", client, FakeTranslator(str.upper), Usage(tmp_path / str(i)), 50_000,
                                 lambda text: None) for i in range(2)]

    def run(i):
        translators[i].before_request = choices[i].check
        try:
            results[i] = translators[i].translate([f"Sentence of {i}."])
        except Withdrawn:
            results[i] = "withdrawn"

    threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
    [t.start() for t in threads], [t.join(10) for t in threads]
    assert results == {0: "withdrawn", 1: ["Đèn đã sáng."]}
    assert b"Sentence of 0." not in server.received and b"Sentence of 1." in server.received


def test_a_request_given_up_while_connecting_is_not_sent_after_the_choice_changed(server, tmp_path):
    choice, go, server.body = Choice(), threading.Event(), BODIES["kaggle"].encode()
    tr = _translator("kaggle", tmp_path, [])
    tr.before_request, tr.timeout_s, server.while_connecting = choice.check, 0.1, lambda: go.wait(5)
    assert tr.translate(["The lamp is lit."]) == ["LOCAL"]  # too slow; the thread is still connecting
    choice.withdraw()
    go.set()
    server.wait_closed(1)
    assert server.received == b""


def test_google_is_not_followed_to_another_address(server):
    server.head = b"HTTP/1.1 302 Found\r\nLocation: http://elsewhere.invalid/\r\n"
    with pytest.raises(ProviderError, match="chuyển hướng"):
        GoogleTranslate("invented").translate(["The lamp is lit."])
    assert server.connections == 1


def test_a_redirect_asks_again_before_the_next_server(server, tmp_path):
    choice = Choice()
    server.head = b"HTTP/1.1 302 Found\r\nLocation: http://elsewhere.invalid/\r\n"
    tr = _translator("kaggle", tmp_path, [])
    tr.before_request = choice.check
    server.while_connecting = lambda: choice.withdraw() if len(server.asked) == 2 else None
    with pytest.raises(Withdrawn):
        tr.translate(["The lamp is lit."])
    server.wait_closed(2)
    assert [host for host, _ in server.asked] == ["server.invalid", "elsewhere.invalid"]
    assert server.received.count(b"HTTP/1.1") == 1  # only the first server was asked anything


def test_the_proxy_of_the_computer_is_still_used(server, tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    server.body = BODIES["kaggle"].encode()
    assert _translator("kaggle", tmp_path, []).translate(["The lamp is lit."]) == ["Đèn đã sáng."]
    assert server.asked == [("proxy.invalid", 3128)]
    assert server.received.startswith(b"POST http://server.invalid/translate ")


def test_choosing_offline_while_the_worker_connects_sends_nothing(qtbot, server, tmp_path):
    from app.secrets import KeyStore

    KeyStore(tmp_path).set("kaggle", "invented")
    connecting, go, events = threading.Event(), threading.Event(), []
    server.while_connecting = lambda: (connecting.set(), go.wait(5))

    def game(provider):
        return {"game": "g", "glossaries": [], "overrides": {}, "data_dir": str(tmp_path), "ocr": "windows",
                "provider": provider, "llm": {"data_dir": str(tmp_path), "url": "http://server.invalid"}}

    def factory(progress):
        return Pipeline(FakeOcr([Line("The lamp is lit.", 26, 78, 500, 31)]), FakeTranslator(lambda s: "LOCAL"),
                        Glossary([]), TranslationCache(100, None))

    def connect(w):
        w.job_failed.connect(lambda i, why: events.append((i, why)))
        w.job_done.connect(lambda i, segs: events.append((i, [s.translation for s in segs])))

    thread, w = start_worker(factory, connect=connect)
    try:
        qtbot.waitUntil(lambda: w.is_ready, timeout=5000)
        image = Image.new("RGB", (10, 10))
        w.submit(Job(1, "set_game", None, (0, 0), payload=game("kaggle")))
        w.submit(Job(2, "region", image, (0, 0)))
        qtbot.waitUntil(connecting.is_set, timeout=5000)
        w.submit(Job(3, "set_game", None, (0, 0), payload=game("local")))
        go.set()
        w.submit(Job(4, "region", image, (0, 0)))
        qtbot.waitUntil(lambda: any(i == 4 for i, _ in events), timeout=5000)
    finally:
        thread.quit()
        assert thread.wait(5000)
    server.wait_closed(1)
    assert server.received == b"" and (2, SUPERSEDED) in events and (4, ["LOCAL"]) in events
