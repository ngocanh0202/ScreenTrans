"""Offline Firefox EN→VI weights with a persistent Bergamot WebAssembly worker."""

import json
import queue
import subprocess
import threading
from time import monotonic

from app.translate import assets
from app.translate.base import ProviderError


class FirefoxTranslate:
    model_id = "firefox-translations-en-vi"
    model_version = "mozilla-3.0-bergamot-wasm-0.4.9"

    def __init__(self, data_dir, helpers):
        self._model = assets.firefox_model(data_dir)
        self._node, self._script = assets.firefox_worker()
        if self._model is None:
            raise ProviderError("Hãy chuẩn bị mô hình Firefox Translations trong Cài đặt.")
        if self._node is None or not self._node.is_file() or not self._script.is_file():
            raise ProviderError("Thiếu bộ chạy Firefox Translations. Hãy dùng bản Windows đầy đủ.")
        self._helpers = helpers
        self._process = None
        self._responses = None
        self._serial = 0
        self.timeout_s = 6.0
        self.live = False

    @staticmethod
    def _receive(stream, responses) -> None:
        try:
            for line in stream:
                responses.put(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            stream.close()
            responses.put(None)

    def _start(self) -> bool:
        if self._process is not None and self._process.poll() is None:
            return False
        self.close()
        self._responses = queue.Queue()
        self._process = self._helpers.start(
            [str(self._node), str(self._script), str(self._model)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        threading.Thread(target=self._receive, args=(self._process.stdout, self._responses),
                         name="bergamot-stdout", daemon=True).start()
        return True

    def warm_up(self) -> None:
        """Start the worker and load the model now with one short sentence; a second call does nothing."""
        if self._process is None or self._process.poll() is not None:
            self.translate(["Hello."])

    def translate(self, texts: list[str]) -> list[str]:
        if not any(text.strip() for text in texts):
            return [""] * len(texts)
        self._serial += 1
        try:
            cold = self._start()
            self._process.stdin.write(json.dumps({"id": self._serial, "texts": texts}, ensure_ascii=False).encode() + b"\n")
            self._process.stdin.flush()
            result = self._responses.get(timeout=max(15, self.timeout_s) if cold else self.timeout_s)
            if not isinstance(result, dict) or result.get("id") != self._serial or "error" in result:
                raise ValueError("invalid result")
            results = result.get("results")
            if not isinstance(results, list) or len(results) != len(texts) or not all(isinstance(s, str) for s in results):
                raise ValueError("invalid batch")
            return results
        except (OSError, ValueError, queue.Empty, RuntimeError):
            self.close()
            raise ProviderError("Firefox Translations không trả bản dịch. Hãy thử lại hoặc chuẩn bị lại mô hình.") from None

    def close(self) -> None:
        if self._process is not None:
            self._helpers.stop(self._process, monotonic() + 0.2)
            self._process.stdin.close()
            self._process = None
