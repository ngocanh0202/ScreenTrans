"""Translate with a remote LLM (Phase 5): context of the previous lines, the speaker, the game's glossary.

`translate_ctx` returns None whenever the remote engine cannot be used (failure, back-off, wrong key, daily
limit, unusable reply): the Pipeline then translates those sentences with the local model as usual (with
glossary placeholders) and does not cache them under the remote engine's name.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Callable

from app.translate.base import Translator
from app.translate.context_store import ContextStore
from app.translate.llm_prompt import CONTEXT_MAX, build_messages, parse_reply
from app.translate.remote import Client, RemoteError
from app.usage import Usage

RETRY_AFTER_S = 30.0
REASONS = {"timeout": "quá thời gian", "network": "không kết nối được", "server": "server lỗi",
           "quota": "hết hạn mức / quá nhiều yêu cầu", "bad_reply": "trả lời không hợp lệ"}


class LlmTranslator:
    prefers_batch = True  # Live: all sentences of one OCR in one call

    def __init__(self, engine: str, client: Client, local: Translator, usage: Usage, daily_limit: int,
                 notify: Callable[[str], None], clock: Callable[[], float] = time.monotonic,
                 contexts: ContextStore | None = None, live_client: Client | None = None):
        self.engine, self.client, self.local = engine, client, local
        self.live_client = live_client  # a faster / cheaper model for Live (None: the same model)
        self.live = False               # the worker sets it per job
        self.usage, self.daily_limit = usage, daily_limit
        self._notify, self._clock = notify, clock
        self.timeout_s = 6.0
        self._context: list[tuple[str | None, str]] = []  # (speaker, line)
        self._speaker: str | None = None
        self._contexts = contexts
        self._game: str | None = None
        self._notes = ""
        self._examples: list[tuple[str, str]] = []
        self._blocked = False          # wrong key: never call again (a new translator is made when it changes)
        self._retry_at = 0.0           # after a failure: local until then
        self._failing = False          # one notice per failure spell
        self._limit_day = ""           # one limit notice per day
        self.fallback_reason = ""      # why the last batch used the local model ("": the server translated it)
        # one overall deadline per call (socket timeouts are per step; DNS has none): a late call finishes here
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix=f"llm-{engine}")

    @property
    def model_id(self) -> str:
        """engine:model of the model used now (the cache namespace: Live and one-shot models never mix)."""
        return f"{self.engine}:{self._active().model}"

    def _active(self) -> Client:
        return self.live_client if self.live and self.live_client is not None else self.client

    def set_game(self, game: str | None, notes: str, examples: list[tuple[str, str]]) -> None:
        """The game being translated: its notes, the user's corrections and its saved context. Applying the
        settings again also clears a wrong-key block and the back-off (the problem may be fixed now)."""
        self._game, self._notes, self._examples = game, notes or "", list(examples)
        self._context = self._contexts.load(game) if self._contexts is not None and game else []
        self._blocked, self._retry_at, self._failing = False, 0.0, False
        self.fallback_reason = ""

    def set_examples(self, examples: list[tuple[str, str]]) -> None:
        self._examples = list(examples)

    def available(self) -> bool:
        """Worth trying the remote engine now (not blocked, not backing off, today's limit not reached)."""
        return not self._blocked and self._clock() >= self._retry_at and self.usage.allows(1, self.daily_limit)

    def set_speaker(self, name: str | None) -> None:
        self._speaker = name

    def translate(self, texts: list[str]) -> list[str]:
        out = self.translate_ctx(texts, {})
        return out if out is not None else self.local.translate(texts)

    def translate_ctx(self, texts: list[str], glossary: dict[str, str | None]) -> list[str] | None:
        if not texts:
            return []
        if self._blocked or self._clock() < self._retry_at:
            return None  # fallback_reason still says why
        chars = sum(len(t) for t in texts)
        if not self.usage.allows(chars, self.daily_limit):
            self.fallback_reason = "đã tới giới hạn ký tự hôm nay"
            today = self.usage.today()
            if self._limit_day != today:
                self._limit_day = today
                self._notify(f"{self.client.name}: đã tới giới hạn {self.daily_limit} ký tự hôm nay — "
                             f"dùng model trên máy.")
            return None
        system, user = build_messages(texts, self._context, self._speaker, glossary, self._notes, self._examples)
        game, speaker = self._game, self._speaker  # the reply belongs to this game even if it changes meanwhile
        try:
            self.usage.add(chars)  # before the call: a timed-out request is usually still processed (and billed)
        except OSError:
            pass  # usage.json locked (scanner / indexer): never fail the translation over the counter
        future = self._pool.submit(self._active().complete, system, user, self.timeout_s)
        try:
            reply = future.result(timeout=self.timeout_s)
        except FutureTimeout:
            self._fail(RemoteError("timeout", self.client.name))
            return None
        except RemoteError as e:
            self._fail(e)
            return None
        except Exception:  # anything else (its text may hold the key or the request): never shown
            self._fail(RemoteError("server", self.client.name))
            return None
        out = parse_reply(reply, len(texts))
        if out is None:
            return None  # this batch only: the next one tries the server again
        self._failing = False
        self.fallback_reason = ""
        lines = [(speaker, t) for t in texts]
        if game == self._game:
            self._context = (self._context + lines)[-CONTEXT_MAX:]
            saved = self._context
        else:
            saved = (self._contexts.load(game) if self._contexts is not None and game else []) + lines
        if self._contexts is not None and game:
            self._contexts.save(game, saved)
        return out

    def _fail(self, e: RemoteError) -> None:
        name = self.client.name
        self.fallback_reason = "sai khóa API" if e.kind == "auth" else REASONS.get(e.kind, e.kind)
        if e.kind == "auth":
            self._blocked = True
            self._notify(f"{name}: sai key hoặc hết quyền — mở Cài đặt để sửa. Đang dùng model trên máy.")
            return
        self._retry_at = self._clock() + RETRY_AFTER_S
        if not self._failing:
            self._failing = True
            self._notify(f"{name}: {REASONS.get(e.kind, e.kind)} — dùng model trên máy.")
