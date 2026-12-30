"""Hy-MT2 / Hy-MT3 on a CPU-only, app-owned llama-server bound to loopback."""

import json
import os
import socket
from dataclasses import dataclass
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from app.translate import assets
from app.translate.base import ProviderError
from app.translate.google import NoRedirect


@dataclass(frozen=True)
class HyMtSpec:
    """One version of the model. `model_id`, `model_version` name its saved translations, which its `prompt` made:
    another prompt needs another version."""
    provider: str
    name: str
    model_id: str
    model_version: str
    prompt: str  # as its model card says; the text comes after it

    @property
    def folder(self) -> str:
        return assets.HY_MT_MODELS[self.provider][0]


HY_MT2 = HyMtSpec("hy-mt", "Hy-MT2-1.8B", "hy-mt2-1.8b-q4_k_m", "gguf-dc5f44fc-llama-b12359",
                  "Translate the following segment into Vietnamese, without additional explanation.\n\n")
HY_MT3 = HyMtSpec("hy-mt3", "Hy-MT3-1.8B", "hy-mt3-1.8b-q4_k_m", "gguf-bae6e591-llama-b12359",
                  "Translate the following text into Vietnamese. Note that you should only output the translated result "
                  "without any additional explanation:\n\n")


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class HyMtTranslate:
    spec = HY_MT2
    live = False

    def __init__(self, data_dir, helpers, spec: HyMtSpec = HY_MT2):
        self.spec = spec
        self._model = assets.hy_mt_model(data_dir, spec.provider)
        self._server = assets.llama_server(data_dir)
        if self._model is None or self._server is None:
            raise ProviderError(f"Hãy tải {spec.name} ở trang Model.")
        self._helpers = helpers
        self._process = None
        self._base = ""
        self._key = ""
        self._opener = build_opener(ProxyHandler({}), NoRedirect())

    @property
    def model_id(self) -> str:
        return self.spec.model_id

    @property
    def model_version(self) -> str:
        return self.spec.model_version

    def _request(self, route: str, body=None, timeout=1.0):
        payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        request = Request(self._base + route, data=payload,
                          headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        with self._opener.open(request, timeout=timeout) as response:
            return json.load(response)

    def _start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        port = _free_port()
        self._key = uuid4().hex
        self._base = f"http://127.0.0.1:{port}"
        args = [str(self._server), "--host", "127.0.0.1", "--port", str(port), "--api-key", self._key,
                "--model", str(self._model), "--n-gpu-layers", "0", "--threads", str(min(4, os.cpu_count() or 1)),
                "--ctx-size", "2048", "--parallel", "1", "--no-webui"]
        self._process = self._helpers.start(args, cwd=self._server.parent)
        deadline = monotonic() + 45.0
        while monotonic() < deadline and self._process.poll() is None:
            try:
                if self._request("/health").get("status") == "ok":
                    return
            except (URLError, OSError, ValueError):
                pass
            sleep(0.15)
        self.close()
        raise ProviderError(f"Không nạp được {self.spec.name}. Hãy thử lại hoặc kiểm tra mô hình đã cài.")

    def warm_up(self) -> None:
        """Start the helper and load the model now, as the first translation would; a second call does nothing."""
        try:
            self._start()
        except ProviderError:
            raise
        except (OSError, RuntimeError):
            self.close()
            raise ProviderError(f"Không nạp được {self.spec.name}. Hãy thử lại hoặc kiểm tra mô hình đã cài.") from None

    def translate(self, texts: list[str]) -> list[str]:
        if not any(text.strip() for text in texts):
            return [""] * len(texts)
        try:
            self._start()
            results = []
            for text in texts:
                if not text.strip():
                    results.append("")
                    continue
                body = {"messages": [{"role": "user", "content": self.spec.prompt + text}], "temperature": 0.0,
                        "max_tokens": 768, "stream": False}
                reply = self._request("/v1/chat/completions", body=body, timeout=15.0 if self.live else 45.0)
                content = reply["choices"][0]["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("empty translation")
                results.append(content.strip())
            return results
        except ProviderError:
            raise
        except (OSError, HTTPError, KeyError, IndexError, ValueError, RuntimeError):
            self.close()
            raise ProviderError(f"{self.spec.name} không trả bản dịch. Hãy thử vùng nhỏ hơn hoặc chọn bộ dịch khác.") from None

    def close(self) -> None:
        if self._process is not None:
            self._helpers.stop(self._process, monotonic() + 0.2)
            self._process = None
