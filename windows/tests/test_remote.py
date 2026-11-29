"""Remote LLM clients: request shape and error mapping, with fake transports (no network)."""
import io
import json
import socket
import urllib.error

import httpx2
import pytest

from app.translate.remote import DEFAULT_MODELS, RemoteError, make_client

KEY = "sk-SECRET-123"


class Opener:
    """urllib stand-in: records the request, answers with (status, body) or raises."""

    def __init__(self, status=200, body=b"", exc=None):
        self.status, self.body, self.exc = status, body, exc
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append((req, timeout))
        if self.exc is not None:
            raise self.exc
        if self.status >= 400:
            raise urllib.error.HTTPError(req.full_url, self.status, "err", {}, io.BytesIO(self.body))
        return io.BytesIO(self.body)


def gemini_ok(text):
    return json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode()


def openai_ok(text):
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


REPLY = '{"translations": ["Chào."]}'
OK = {"gemini": gemini_ok(REPLY), "openai": openai_ok(REPLY),
      "kaggle": json.dumps({"translations": ["Chào."]}).encode()}


def client(engine, opener, key=KEY):
    return make_client(engine, key, url="https://abc.ngrok.app", opener=opener)


def test_model_comparison_measures_each_model_with_the_same_fixed_text(monkeypatch):
    from app.translate import benchmark

    translated = [target for _, target in benchmark.SAMPLES]
    fast = Opener(body=openai_ok(json.dumps({"translations": translated})))
    unavailable = Opener(status=429)
    endpoints = {"gpt-5-nano": fast, "gpt-5": unavailable}
    monkeypatch.setattr(benchmark, "make_client",
                        lambda name, key, model, url: make_client(name, key, model=model, opener=endpoints[model]))

    result = benchmark.benchmark_models("openai", tuple(endpoints), KEY)

    assert result[0][0] == "gpt-5-nano" and result[0][1] >= 0 and result[0][2:] == (translated, "")
    assert result[1] == ("gpt-5", None, [], "API báo hết hạn mức.")
    for endpoint in endpoints.values():
        assert len(endpoint.requests) == 1
        user = json.loads(endpoint.requests[0][0].data)["messages"][1]["content"]
        assert json.loads(user.split("\n")[-1]) == [source for source, _ in benchmark.SAMPLES]


@pytest.mark.parametrize("engine", ["gemini", "openai", "kaggle"])
def test_http_clients_return_the_reply_text(engine):
    op = Opener(body=OK[engine])
    out = client(engine, op).complete("SYS", 'Dịch các câu sau:\n["Hi."]', 6.0)
    assert json.loads(out)["translations"] == ["Chào."]
    req, timeout = op.requests[0]
    assert timeout == 6.0 and req.get_method() == "POST"


def test_gemini_request_shape():
    op = Opener(body=OK["gemini"])
    make_client("gemini", KEY, opener=op).complete("SYS", "USER", 2.5)
    req = op.requests[0][0]
    assert req.full_url == f"https://generativelanguage.googleapis.com/v1beta/models/{DEFAULT_MODELS['gemini']}:generateContent"
    assert req.get_header("X-goog-api-key") == KEY
    body = json.loads(req.data)
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert body["contents"][0]["parts"][0]["text"] == "USER"
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_openai_request_shape_and_stripped_key():  # RF2
    op = Opener(body=OK["openai"])
    make_client("openai", "  sk-x\n", model="my-model", opener=op).complete("SYS", "USER", 2.5)
    req = op.requests[0][0]
    assert req.full_url == "https://api.openai.com/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer sk-x"
    body = json.loads(req.data)
    assert body["model"] == "my-model" and body["response_format"] == {"type": "json_object"}
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]


def test_custom_server_client_reports_its_display_name():
    assert make_client("kaggle", "tok", url="https://abc.ngrok.app/").name == "Custom server"


def test_kaggle_request_carries_the_sentences_and_token():
    op = Opener(body=OK["kaggle"])
    make_client("kaggle", "tok", url="https://abc.ngrok.app/", opener=op).complete("SYS", 'Dịch các câu sau:\n["Hi."]', 6)
    req = op.requests[0][0]
    assert req.full_url == "https://abc.ngrok.app/translate"
    assert req.get_header("Authorization") == "Bearer tok"
    body = json.loads(req.data)
    assert body["system"] == "SYS" and body["prompt"] == 'Dịch các câu sau:\n["Hi."]' and body["source_lang"] == "en"


@pytest.mark.parametrize("engine", ["gemini", "openai", "kaggle"])
@pytest.mark.parametrize("status,kind", [(401, "auth"), (403, "auth"), (429, "quota"), (500, "server"), (503, "server")])
def test_http_errors_map_to_kinds(engine, status, kind):
    with pytest.raises(RemoteError) as e:
        client(engine, Opener(status=status, body=f'{{"error": "bad key {KEY}"}}'.encode())).complete("S", "U", 1)
    assert e.value.kind == kind
    assert KEY not in str(e.value)  # RF5


@pytest.mark.parametrize("exc,kind", [(socket.timeout("timed out"), "timeout"), (TimeoutError(), "timeout"),
                                      (urllib.error.URLError(socket.timeout()), "timeout"),
                                      (urllib.error.URLError(f"no route {KEY}"), "network")])
def test_transport_errors_map_to_kinds(exc, kind):
    with pytest.raises(RemoteError) as e:
        client("openai", Opener(exc=exc)).complete("S", "U", 1)
    assert e.value.kind == kind and KEY not in str(e.value)


@pytest.mark.parametrize("engine", ["gemini", "openai"])
def test_garbage_body_is_a_bad_reply(engine):
    with pytest.raises(RemoteError) as e:
        client(engine, Opener(body=b"<html>oops</html>")).complete("S", "U", 1)
    assert e.value.kind == "bad_reply"


def test_unknown_engine_is_rejected():
    with pytest.raises(ValueError):
        make_client("local", KEY)


# ---- Claude (official SDK, fake transport) ----------------------------------------------------------------
def claude(handler, model=""):
    return make_client("claude", KEY, model=model, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))


def message(text, stop="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


def test_claude_request_and_reply():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, json=message(REPLY))

    assert claude(handler).complete("SYS", "USER", 6.0) == REPLY
    req = seen[0]
    body = json.loads(req.content)
    assert req.url.path == "/v1/messages"
    assert KEY in (req.headers.get("x-api-key", ""), req.headers.get("authorization", "").removeprefix("Bearer "))
    assert body["model"] == "claude-opus-5-5" == DEFAULT_MODELS["claude"]
    assert body["system"] == "SYS" and body["messages"] == [{"role": "user", "content": "USER"}]
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]


@pytest.mark.parametrize("status,kind", [(401, "auth"), (403, "auth"), (429, "quota"), (500, "server"), (529, "server")])
def test_claude_errors_map_to_kinds(status, kind):
    def handler(request):
        return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": f"bad {KEY}"}})

    with pytest.raises(RemoteError) as e:
        claude(handler).complete("S", "U", 1)
    assert e.value.kind == kind and KEY not in str(e.value)


def test_claude_timeout_and_refusal():
    def slow(request):
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(RemoteError) as e:
        claude(slow).complete("S", "U", 1)
    assert e.value.kind == "timeout"

    def refuse(request):
        return httpx2.Response(200, json=message("", stop="refusal"))

    with pytest.raises(RemoteError) as e:
        claude(refuse).complete("S", "U", 1)
    assert e.value.kind == "bad_reply"


# ---- final review fixes ------------------------------------------------------------------------------------
@pytest.mark.parametrize("exc", [ValueError(f"Invalid header value b'Bearer {KEY}\nsk-OTHER'"),
                                 UnicodeEncodeError("latin-1", KEY, 0, 1, "bad"),
                                 __import__("http.client").client.IncompleteRead(b"partial")])
def test_header_and_protocol_errors_become_remote_errors_without_the_key(exc):  # review C1
    with pytest.raises(RemoteError) as e:
        client("kaggle", Opener(exc=exc)).complete("S", "U", 1)
    assert KEY not in str(e.value) and e.value.__cause__ is None


def test_inner_whitespace_and_zero_width_characters_are_removed_from_keys():  # review C1
    op = Opener(body=OK["openai"])
    make_client("openai", " sk-​ab\ncd  ", opener=op).complete("S", "U", 1)
    assert op.requests[0][0].get_header("Authorization") == "Bearer sk-abcd"


def test_gemini_invalid_key_400_is_an_auth_error():  # review I4
    body = json.dumps({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                                 "status": "INVALID_ARGUMENT",
                                 "details": [{"reason": "API_KEY_INVALID"}]}}).encode()
    with pytest.raises(RemoteError) as e:
        client("gemini", Opener(status=400, body=body)).complete("S", "U", 1)
    assert e.value.kind == "auth"
    with pytest.raises(RemoteError) as e:  # another 400 stays a server-side problem
        client("gemini", Opener(status=400, body=b'{"error": {"status": "INVALID_ARGUMENT"}}')).complete("S", "U", 1)
    assert e.value.kind == "server"


def test_requests_limit_reasoning_for_live_latency():
    op = Opener(body=OK["gemini"])
    make_client("gemini", KEY, opener=op).complete("S", "U", 1)
    assert json.loads(op.requests[0][0].data)["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    op = Opener(body=OK["gemini"])
    make_client("gemini", KEY, model="gemini-2.5-flash-lite", opener=op).complete("S", "U", 1)
    assert json.loads(op.requests[0][0].data)["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
    op = Opener(body=OK["openai"])
    make_client("openai", KEY, opener=op).complete("S", "U", 1)
    assert json.loads(op.requests[0][0].data)["reasoning_effort"] == "minimal"


# ---- game-context analyser: schema / max_tokens / images; Custom server OpenAI-compatible -----------------------
SCHEMA = {"type": "object", "properties": {"notes": {"type": "string"}}, "required": ["notes"]}
PNG = b"\x89PNG fake"


class Router:
    """url -> body; records (method, url, headers, json body)."""

    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def __call__(self, req, timeout):
        body = json.loads(req.data) if req.data else None
        self.seen.append((req.get_method(), req.full_url, dict(req.header_items()), body))
        return io.BytesIO(self.routes[req.full_url])


def test_claude_schema_max_tokens_and_images():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=message('{"notes": "x"}'))

    c = claude(handler)
    c.complete("S", "U", 1, schema=SCHEMA, max_tokens=16_000, images=[PNG])
    body = seen[0]
    assert body["output_config"]["format"]["schema"] == SCHEMA and body["max_tokens"] == 16_000
    content = body["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png"
    assert content[-1] == {"type": "text", "text": "U"}
    c.complete("S", "U", 1)  # defaults unchanged
    assert seen[1]["output_config"]["format"]["schema"]["required"] == ["translations"]
    assert seen[1]["messages"] == [{"role": "user", "content": "U"}]


def test_gemini_and_openai_images_and_max_tokens():
    import base64

    g = Opener(body=gemini_ok("{}"))
    make_client("gemini", KEY, opener=g).complete("S", "U", 1, schema=SCHEMA, max_tokens=900, images=[PNG])
    body = json.loads(g.requests[0][0].data)
    parts = body["contents"][0]["parts"]
    assert parts[0]["inline_data"] == {"mime_type": "image/png", "data": base64.b64encode(PNG).decode()}
    assert parts[-1] == {"text": "U"} and body["generationConfig"]["maxOutputTokens"] == 900
    o = Opener(body=openai_ok("{}"))
    make_client("openai", KEY, opener=o).complete("S", "U", 1, max_tokens=900, images=[PNG])
    body = json.loads(o.requests[0][0].data)
    content = body["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "U"}
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert body["max_completion_tokens"] == 900


def test_custom_server_openai_compatible_v1():
    from app.translate.remote import supports_analysis, supports_images

    base = "http://127.0.0.1:1234/v1"
    r = Router({base + "/models": json.dumps({"data": [{"id": "qwen3-vl-2b"}]}).encode(),
                base + "/chat/completions": openai_ok(REPLY)})
    c = make_client("kaggle", "lm-key", url=base, opener=r)
    assert json.loads(c.complete("SYS", "USER", 5))["translations"] == ["Chào."]
    method, url, headers, body = r.seen[-1]
    assert (method, url) == ("POST", base + "/chat/completions") and body["model"] == "qwen3-vl-2b"
    assert headers.get("Authorization") == "Bearer lm-key"
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    c.complete("S", "U", 5, images=[PNG])
    assert r.seen[-1][3]["messages"][1]["content"][1]["type"] == "image_url"
    assert supports_analysis(c) and supports_images(c)
    named = make_client("kaggle", "", model="my-model", url=base + "/", opener=Router({base + "/chat/completions": openai_ok("{}")}))
    named.complete("S", "U", 5)
    assert named._open.seen[-1][3]["model"] == "my-model" and "Authorization" not in named._open.seen[-1][2]


def test_old_custom_server_translate_and_complete():
    from app.translate.remote import supports_analysis, supports_images

    url = "https://abc.ngrok.app"
    r = Router({url + "/translate": json.dumps({"translations": ["Chào."]}).encode(),
                url + "/complete": json.dumps({"text": '{"notes": "x"}'}).encode()})
    c = make_client("kaggle", KEY, url=url, opener=r)
    assert json.loads(c.complete("S", "U", 5))["translations"] == ["Chào."]
    assert c.complete("S", "U", 5, schema=SCHEMA, max_tokens=4000) == '{"notes": "x"}'
    assert r.seen[-1][1] == url + "/complete" and r.seen[-1][3]["max_tokens"] == 4000
    assert supports_analysis(c) and not supports_images(c)
