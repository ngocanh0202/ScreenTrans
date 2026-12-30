"""Translate with a remote LLM (Phase 5): context of the previous lines, the speaker, the game's glossary.

`translate_ctx` returns None whenever the remote engine cannot be used (failure, back-off, wrong key, daily
limit, unusable reply): the Pipeline then translates those sentences with the local model as usual (with
glossary placeholders) and does not cache them under the remote engine's name.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Callable

from app.translate.base import Translator, Withdrawn
from app.translate.context_store import ContextStore
from app.translate.llm_prompt import CONTEXT_MAX, build_messages, parse_reply
from app.translate.providers import DAILY_LIMIT, WRONG_KEY
from app.translate.remote import Client, RemoteError, ask_before_sending
from app.usage import Usage

RETRY_AFTER_S = 30.0
REASONS = {"timeout": "quá thời gian", "network": "không kết nối được", "server": "server lỗi",
           "quota": "hết hạn mức / quá nhiều yêu cầu", "bad_reply": "trả lời không hợp lệ"}


class LlmTranslator:
    prefers_batch = True  # Live: all sentences of one OCR in one call

    def __init__(self, engine: str, client: Client, local: Translator, usage: Usage, daily_limit: int,
                 notify: Callable[[str], None], clock: Callable[[], float] = time.monotonic,
                 contexts: ContextStore | None = None):
        self.engine, self.client, self.local = engine, client, local
        self.usage, self.daily_limit = usage, daily_limit
        self._notify, self._clock = notify, clock
        self.timeout_s = 6.0
        self._context: list[tuple[str | None, str]] = []  # (speaker, line)
        self._speaker: str | None = None
        self._contexts = contexts
        self._game: str | None = None
        self._notes = ""
        self._examples: list[tuple[str, str]] = []
        self._blocked = False          # wrong key: never call again until unblock()
        self._retry_at = 0.0           # after a failure: local until then
        self._failing = False          # one notice per failure spell
        self._limit_day = ""           # one limit notice per day
        self.fallback_reason = ""      # why the last batch used the local model ("": the server translated it)
        self.answered = False          # the server translated something since set_game (a cached line says nothing)
        self.before_request = lambda: None  # may raise Withdrawn: asked before each request
        # one overall deadline per call (socket timeouts are per step; DNS has none): a late call finishes here
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix=f"llm-{engine}")

    @property
    def model_id(self) -> str:
        """engine:model, the cache namespace."""
        return f"{self.engine}:{self.client.model}"

    def set_game(self, game: str | None, notes: str, examples: list[tuple[str, str]]) -> None:
        """The game being translated: its notes, the user's corrections and its saved context. Also clears the
        back-off, not a wrong-key block: the worker calls this before every job."""
        self._game, self._notes, self._examples = game, notes or "", list(examples)
        self._context = self._contexts.load(game) if self._contexts is not None and game else []
        self._retry_at, self._failing = 0.0, False
        self.fallback_reason, self.answered = WRONG_KEY if self._blocked else "", False

    def unblock(self) -> None:
        """The game was sent to the worker again (a choice, a saved key, another game): the key may be right now."""
        self._blocked = False

    def set_examples(self, examples: list[tuple[str, str]]) -> None:
        self._examples = list(examples)

    def available(self) -> bool:
        """Worth trying the remote engine now (not blocked, not backing off, today's limit not reached)."""
        return not self._blocked and self._clock() >= self._retry_at and self._within_limit(1)

    def _within_limit(self, chars: int) -> bool:
        if self.usage.allows(chars, self.daily_limit):
            return True
        # what is left may still do for a shorter text: then the next one is sent
        self.fallback_reason = ("phần còn lại của giới hạn hôm nay không đủ" if self.usage.allows(1, self.daily_limit)
                                else DAILY_LIMIT)
        today = self.usage.today()
        if self._limit_day != today:
            self._limit_day = today
            self._notify(f"{self.client.name}: đã tới giới hạn {self.daily_limit} ký tự hôm nay — "
                         f"dùng model trên máy.")
        return False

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
        if not self._within_limit(chars):
            return None
        system, user = build_messages(texts, self._context, self._speaker, glossary, self._notes, self._examples)
        wanted, timeout_s = self.before_request, self.timeout_s
        wanted()
        game, speaker = self._game, self._speaker  # the reply belongs to this game even if it changes meanwhile
        try:
            self.usage.add(chars)  # before the call: a timed-out request is usually still processed (and billed)
        except OSError:
            pass  # usage.json locked (scanner / indexer): never fail the translation over the counter

        def send() -> str:
            prepare = getattr(self.client, "prepare", None)
            if prepare is not None:
                prepare(timeout_s)
            wanted()  # time has passed: the user may have changed the translator
            with ask_before_sending(wanted):  # and once more when it is connected
                return self.client.complete(system, user, timeout_s)

        future = self._pool.submit(send)
        try:
            reply = future.result(timeout=timeout_s)
        except Withdrawn:
            raise
        except FutureTimeout:
            future.cancel()  # still waiting for a thread: it must not be sent later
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
            self.fallback_reason = REASONS["bad_reply"]
            return None  # this batch only: the next one tries the server again
        self._failing = False
        self.fallback_reason, self.answered = "", True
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
        self.fallback_reason = WRONG_KEY if e.kind == "auth" else REASONS.get(e.kind, e.kind)
        if e.kind == "auth":
            self._blocked = True
            self._notify(f"{name}: sai key hoặc hết quyền — mở Cài đặt để sửa. Đang dùng model trên máy.")
            return
        self._retry_at = self._clock() + RETRY_AFTER_S
        if not self._failing:
            self._failing = True
            self._notify(f"{name}: {REASONS.get(e.kind, e.kind)} — dùng model trên máy.")
