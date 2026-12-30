"""The reply of llama-server is read piece by piece, so a sentence nobody waits for any more is given up in the middle."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.request import ProxyHandler, build_opener

import pytest

from app.translate.base import ProviderError, Withdrawn
from app.translate.hy_mt import HY_MT3, HyMtTranslate


def _piece(text=None, finish=None):
    delta = {} if text is None else {"content": text}
    return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"


OK = [_piece("Xin "), _piece("chào"), _piece(finish="stop"), "data: [DONE]\n\n"]


class _Server:
    """`pieces`: what it sends; a number waits that many seconds."""

    def __init__(self):
        self.pieces, self.status, self.asked, self.cut = OK, 200, [], threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                outer.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(outer.status)
                self.end_headers()
                try:
                    for piece in outer.pieces:
                        if isinstance(piece, (int, float)):
                            sleep(piece)
                            continue
                        self.wfile.write(piece.encode())
                        self.wfile.flush()
                except OSError:
                    outer.cut.set()

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def served():
    server, closed = _Server(), []
    translator = HyMtTranslate.__new__(HyMtTranslate)
    translator._opener, translator._key = build_opener(ProxyHandler({})), "k"
    translator.spec = HY_MT3
    translator._base = f"http://127.0.0.1:{server.http.server_port}"
    translator._process = SimpleNamespace(poll=lambda: None)
    translator._helpers = SimpleNamespace(stop=lambda *_: closed.append(True))
    yield translator, server, closed
    server.http.shutdown()


def test_the_pieces_are_one_translation(served):
    translator, server, closed = served
    assert translator.translate(["Hello", ""]) == ["Xin chào", ""]
    body, = server.asked
    assert body["stream"] is True and body["temperature"] == 0.0 and not closed


def test_a_sentence_nobody_waits_for_is_given_up_and_the_model_stays(served):
    translator, server, closed = served
    server.pieces = [_piece("a ")] + [0.02, _piece("b ")] * 200 + OK
    seen = []

    def wanted():
        seen.append(True)
        if len(seen) > 4:
            raise Withdrawn

    translator.before_request = wanted
    start = monotonic()
    with pytest.raises(Withdrawn):
        translator.translate(["Hello"])
    assert monotonic() - start < 1 and server.cut.wait(3)
    assert not closed
    translator.before_request, server.pieces = None, OK
    assert translator.translate(["Hello"]) == ["Xin chào"]


@pytest.mark.parametrize("pieces, status", [
    ([_piece("Xin ")], 200),                                                      # broken off
    ([_piece("la "), _piece("la "), _piece(finish="length"), "data: [DONE]\n\n"], 200),  # repeats itself until it is cut off
    ([_piece("  "), _piece(finish="stop")], 200),
    (["data: {\"error\": {\"message\": \"x\"}}\n\n"], 200),
    (["<html>"], 200),
    (["{}"], 500),
])
def test_a_reply_that_is_no_translation_is_a_failure_but_does_not_unload_the_model(served, pieces, status):
    translator, server, closed = served
    server.pieces, server.status = pieces, status
    with pytest.raises(ProviderError, match="^Hy-MT3-1.8B không trả"):
        translator.translate(["Hello"])
    assert not closed


def test_a_sentence_that_never_ends_stops_the_model(served, monkeypatch):
    translator, server, closed = served
    monkeypatch.setattr(HyMtTranslate, "TIMEOUT_S", 0.3)
    server.pieces = [0.05, _piece("a ")] * 200
    start = monotonic()
    with pytest.raises(ProviderError):
        translator.translate(["Hello"])
    assert monotonic() - start < 2 and closed
