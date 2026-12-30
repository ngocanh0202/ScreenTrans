"""Remote LLM clients (Phase 5): Gemini / OpenAI / Custom server over stdlib HTTP, Claude through the official SDK.

Every client turns (system, user) into the model's reply text; errors become RemoteError with a kind and a
message that never contains the key or the request.
"""
import base64
import contextlib
import http.client
import json
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Literal, Protocol

from app.translate.base import Withdrawn
from app.translate.llm_prompt import REPLY_SCHEMA

Kind = Literal["auth", "quota", "timeout", "network", "server", "bad_reply"]
NAMES = {"gemini": "Gemini", "openai": "OpenAI", "claude": "Claude", "kaggle": "Custom server"}
# shown as suggestions in the settings ("Tên model"); any other name of the provider can be typed
SUGGESTED_MODELS = {
    "gemini": ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-neon"],
    "openai": ["gpt-5-mini", "gpt-5-nano", "gpt-5"],
    "claude": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
    "kaggle": [],
}
DEFAULT_MODELS = {"gemini": "gemini-3.8-flash", "openai": "gpt-5-mini", "claude": "claude-opus-5-5", "kaggle": "server"}
MAX_TOKENS = 4096


# Connecting can take seconds. What is asked once it is done and before the first byte goes out, per thread:
_asked = threading.local()


@contextlib.contextmanager
def ask_before_sending(wanted: Callable[[], None]):
    """Every request of this thread asks `wanted` again when it is connected; it may raise Withdrawn, and then nothing
    is sent."""
    _asked.wanted = wanted
    try:
        yield
    finally:
        _asked.wanted = None


def _ask(*_) -> None:
    wanted = getattr(_asked, "wanted", None)
    if wanted is not None:
        wanted()


class _HttpConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        super().connect()
        _ask()


class _HttpsConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        super().connect()
        _ask()


class _HttpHandler(urllib.request.HTTPHandler):
    def do_open(self, http_class, req, **kwargs):
        return super().do_open(_HttpConnection, req, **kwargs)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def do_open(self, http_class, req, **kwargs):
        return super().do_open(_HttpsConnection, req, **kwargs)


def asking_opener(*handlers) -> urllib.request.OpenerDirector:
    """urllib's usual opener (proxies, certificates, redirects), whose connections ask before they send."""
    return urllib.request.build_opener(_HttpHandler, _HttpsHandler, *handlers)


class RemoteError(Exception):
    def __init__(self, kind: Kind, provider: str, detail: str = ""):
        self.kind = kind
        super().__init__(f"{provider}: {kind}" + (f" ({detail})" if detail else ""))


class Client(Protocol):
    """`schema` / `max_tokens` / `images`: a reply other than the translation one (defaults: the translation reply)."""
    name: str
    model: str

    def complete(self, system: str, user: str, timeout_s: float, schema: dict | None = None,
                 max_tokens: int | None = None, images: list[bytes] = ()) -> str: ...


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _openai_content(user: str, images: list[bytes]):
    """OpenAI-style user content: plain text, or text + PNG data-URI images."""
    if not images:
        return user
    return [{"type": "text", "text": user}] + [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + _b64(i)}} for i in images]


def _kind_for_status(status: int) -> Kind:
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "quota"
    if status == 408:
        return "timeout"
    return "server"


class _HttpClient:
    name = ""

    def __init__(self, key: str, model: str, opener: Callable | None):
        self.key, self.model = key, model
        self._open = opener or asking_opener().open

    def _post(self, url: str, headers: dict, body: dict, timeout_s: float) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **headers}, method="POST")
        try:
            raw = self._open(req, timeout=timeout_s).read()
        except urllib.error.HTTPError as e:
            kind = _kind_for_status(e.code)
            if kind == "server":
                try:
                    body = e.read()
                except Exception:
                    body = b""
                kind = self._auth_hint(e.code, body or b"") or kind
            raise RemoteError(kind, self.name, f"HTTP {e.code}") from None
        except (ValueError, UnicodeError):  # the key cannot go in a header: a broken key (message would show it)
            raise RemoteError("auth", self.name) from None
        except http.client.HTTPException:  # truncated / garbled response (flaky tunnel)
            raise RemoteError("network", self.name) from None
        except (socket.timeout, TimeoutError):
            raise RemoteError("timeout", self.name) from None
        except urllib.error.URLError as e:
            kind: Kind = "timeout" if isinstance(e.reason, (socket.timeout, TimeoutError)) else "network"
            raise RemoteError(kind, self.name) from None
        except OSError:
            raise RemoteError("network", self.name) from None
        try:
            return json.loads(raw)
        except ValueError:
            raise RemoteError("bad_reply", self.name) from None

    def _auth_hint(self, status: int, body: bytes) -> Kind | None:
        """Providers that report a wrong key with another status (the body is never shown)."""
        return None

    def _pick(self, data, *path) -> str:
        try:
            for p in path:
                data = data[p]
        except (KeyError, IndexError, TypeError):
            raise RemoteError("bad_reply", self.name) from None
        if not isinstance(data, str):
            raise RemoteError("bad_reply", self.name)
        return data


class GeminiClient(_HttpClient):
    name = "Gemini"

    def _auth_hint(self, status: int, body: bytes) -> Kind | None:
        return "auth" if status == 400 and (b"API_KEY_INVALID" in body or b"API key not valid" in body) else None

    def complete(self, system: str, user: str, timeout_s: float, schema: dict | None = None,
                 max_tokens: int | None = None, images: list[bytes] = ()) -> str:
        parts = [{"inline_data": {"mime_type": "image/png", "data": _b64(i)}} for i in images] + [{"text": user}]
        config = {"responseMimeType": "application/json"}
        if self.model.startswith(("gemini-3.", "gemini-4-")):
            level = "minimal" if self.model == "gemini-3.5-flash-lite" else "low"
            config["thinkingConfig"] = {"thinkingLevel": level}
        elif self.model.startswith("gemini-2.5-flash"):
            config["thinkingConfig"] = {"thinkingBudget": 0}
        if max_tokens:
            config["maxOutputTokens"] = max_tokens
        data = self._post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            {"x-goog-api-key": self.key},
            {"systemInstruction": {"parts": [{"text": system}]},
             "contents": [{"role": "user", "parts": parts}], "generationConfig": config},
            timeout_s)
        return self._pick(data, "candidates", 0, "content", "parts", 0, "text")


class OpenAiClient(_HttpClient):
    name = "OpenAI"

    def complete(self, system: str, user: str, timeout_s: float, schema: dict | None = None,
                 max_tokens: int | None = None, images: list[bytes] = ()) -> str:
        body = {"model": self.model, "response_format": {"type": "json_object"}, "reasoning_effort": "minimal",
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": _openai_content(user, images)}]}
        if max_tokens:
            body["max_completion_tokens"] = max_tokens
        data = self._post("https://api.openai.com/v1/chat/completions", {"Authorization": f"Bearer {self.key}"},
                          body, timeout_s)
        return self._pick(data, "choices", 0, "message", "content")


class KaggleClient(_HttpClient):
    """Our own server (training/kaggle_serve.ipynb): it receives the built prompt and answers
    {"translations": [...]}; the reply is handed back as JSON text so parsing stays shared."""
    name = "Custom server"

    def __init__(self, key: str, model: str, url: str, opener: Callable | None, chat_model: str = ""):
        super().__init__(key, model, opener)
        self.url = url.rstrip("/")
        # an OpenAI-compatible server (LM Studio, llama-server, Ollama, vLLM): its URL contains /v1
        self.openai = "/v1" in urllib.parse.urlparse(self.url).path
        self.chat_model = chat_model

    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def _model(self, timeout_s: float) -> str:
        """The model to ask: the one named in the settings, else the server's first model (GET /models)."""
        if not self.chat_model:
            req = urllib.request.Request(f"{self.url}/models", headers=self._auth(), method="GET")
            try:
                data = json.loads(self._open(req, timeout=timeout_s).read())
                self.chat_model = data["data"][0]["id"]
            except Withdrawn:
                raise
            except Exception:
                raise RemoteError("bad_reply", self.name, "không đọc được danh sách model của server") from None
        return self.chat_model

    def prepare(self, timeout_s: float) -> None:
        """What has to be asked before the text can be sent."""
        if self.url and self.openai:
            self._model(timeout_s)

    def complete(self, system: str, user: str, timeout_s: float, schema: dict | None = None,
                 max_tokens: int | None = None, images: list[bytes] = ()) -> str:
        if not self.url:
            raise RemoteError("network", self.name, "chưa có URL server")
        if self.openai:
            body = {"model": self._model(timeout_s),
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": _openai_content(user, images)}]}
            if max_tokens:
                body["max_tokens"] = max_tokens
            data = self._post(f"{self.url}/chat/completions", self._auth(), body, timeout_s)
            return self._pick(data, "choices", 0, "message", "content")
        if schema is not None:  # a free-form reply: plain text back from training/kaggle_serve.ipynb's /complete
            data = self._post(f"{self.url}/complete", {"Authorization": f"Bearer {self.key}"},
                              {"system": system, "prompt": user, "max_tokens": max_tokens or MAX_TOKENS}, timeout_s)
            return self._pick(data, "text")
        data = self._post(f"{self.url}/translate", {"Authorization": f"Bearer {self.key}"},
                          {"system": system, "prompt": user, "source_lang": "en"}, timeout_s)
        if not isinstance(data, dict) or not isinstance(data.get("translations"), list):
            raise RemoteError("bad_reply", self.name)
        return json.dumps({"translations": data["translations"]}, ensure_ascii=False)


class ClaudeClient:
    name = "Claude"

    def __init__(self, key: str, model: str, http_client=None):
        import anthropic

        self.model = model
        self._anthropic = anthropic
        http_client = http_client or anthropic.DefaultHttpxClient()
        http_client.event_hooks["request"].append(self._ask_when_connected)
        # max_retries: our own fallback handles failures
        self._client = anthropic.Anthropic(api_key=key, max_retries=0, http_client=http_client)

    @staticmethod
    def _ask_when_connected(request) -> None:
        """The SDK's transport tells its steps: the headers are the first thing sent, new connection or kept one."""
        request.extensions["trace"] = lambda step, info: _ask() if step.endswith("send_request_headers.started") else None

    def complete(self, system: str, user: str, timeout_s: float, schema: dict | None = None,
                 max_tokens: int | None = None, images: list[bytes] = ()) -> str:
        a = self._anthropic
        content = user if not images else [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64(i)}}
            for i in images] + [{"type": "text", "text": user}]
        try:
            msg = self._client.beta.messages.create(
                model=self.model, max_tokens=max_tokens or MAX_TOKENS, system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": "low",
                               "format": {"type": "json_schema", "schema": schema or REPLY_SCHEMA}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                timeout=timeout_s)
        except (a.AuthenticationError, a.PermissionDeniedError):
            raise RemoteError("auth", self.name) from None
        except a.RateLimitError:
            raise RemoteError("quota", self.name) from None
        except a.APITimeoutError:
            raise RemoteError("timeout", self.name) from None
        except a.APIConnectionError as e:
            if isinstance(e.__cause__, Withdrawn):  # the SDK takes whatever stops a request for a failed connection
                raise e.__cause__ from None
            raise RemoteError("network", self.name) from None
        except a.APIStatusError as e:
            raise RemoteError(_kind_for_status(e.status_code), self.name, f"HTTP {e.status_code}") from None
        if msg.stop_reason in ("refusal", "max_tokens"):
            raise RemoteError("bad_reply", self.name, msg.stop_reason)
        text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), None)
        if text is None:
            raise RemoteError("bad_reply", self.name)
        return text


def make_client(engine: str, key: str, model: str = "", url: str = "", opener: Callable | None = None,
                http_client=None) -> Client:
    # a pasted key often carries spaces, a newline or zero-width characters; keys never contain them
    key = "".join(ch for ch in (key or "") if not ch.isspace() and ch not in "​‌‍⁠﻿")
    model = (model or "").strip() or DEFAULT_MODELS.get(engine, "")
    if engine == "gemini":
        return GeminiClient(key, model, opener)
    if engine == "openai":
        return OpenAiClient(key, model, opener)
    if engine == "kaggle":  # the server's host names it: each server gets its own cache namespace
        url = url.strip()
        host = urllib.parse.urlparse(url).netloc or "server"
        chat_model = model if model and model != DEFAULT_MODELS["kaggle"] else ""
        return KaggleClient(key, host, url, opener, chat_model)
    if engine == "claude":
        return ClaudeClient(key, model, http_client)
    raise ValueError(f"not a remote engine: {engine}")
