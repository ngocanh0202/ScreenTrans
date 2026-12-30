"""Google Cloud Translation Basic v2. The interface accepts OCR text only."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request

from app.translate.base import ProviderError
from app.translate.remote import ask_before_sending, asking_opener


URL = "https://translation.googleapis.com/language/translate/v2"
MAX_BYTES = 100_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(request: Request, timeout: float) -> dict:
    with asking_opener(NoRedirect()).open(request, timeout=timeout) as response:
        return json.load(response)


def _body(texts: list[str]) -> bytes:
    return json.dumps({"q": texts, "source": "en", "target": "vi", "format": "text"},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class GoogleTranslate:
    model_id = "google-cloud-translation-basic"
    model_version = "v2-nmt-en-vi"
    send_plain_text = True

    def __init__(self, key: str, request=_post):
        if not key.strip():
            raise ProviderError("Hãy nhập khóa Google Dịch trong Cài đặt.")
        self._key = key.strip()
        self._request = request
        self.timeout_s = 6.0
        self.live = False
        self.before_request = lambda: None  # may raise Withdrawn: one translate() can take several requests

    def translate(self, texts: list[str]) -> list[str]:
        results = [""] * len(texts)
        batch = []
        characters = 0
        for index, text in enumerate(texts):
            if not text.strip():
                continue
            if batch and (len(batch) == 128 or characters + len(text) > 5000):
                self._fill(batch, results)
                batch, characters = [], 0
            batch.append((index, text))
            characters += len(text)
        if batch:
            self._fill(batch, results)
        return results

    def _fill(self, batch, results) -> None:
        data = _body([text for _, text in batch])
        if len(data) > MAX_BYTES:
            if len(batch) == 1:
                raise ProviderError("Đoạn OCR quá dài cho Google Dịch. Hãy chọn vùng nhỏ hơn.")
            middle = len(batch) // 2
            self._fill(batch[:middle], results)
            self._fill(batch[middle:], results)
            return
        self.before_request()
        request = Request(URL, data=data, headers={"Content-Type": "application/json", "X-Goog-Api-Key": self._key})
        try:
            with ask_before_sending(self.before_request):
                response = self._request(request, self.timeout_s)
            translations = [item["translatedText"] for item in response["data"]["translations"]]
            if len(translations) != len(batch) or any(not isinstance(s, str) for s in translations):
                raise ValueError("invalid response")
        except HTTPError as error:
            if error.code in (400, 401, 403):
                message = "Kiểm tra khóa Google Dịch, API Cloud Translation và thiết lập thanh toán của dự án."
            elif error.code == 429:
                message = "Google Dịch đã hết hạn mức. Hãy thử lại sau hoặc đổi bộ dịch."
            elif 300 <= error.code < 400:
                message = "Google Dịch trả về chuyển hướng. Hãy thử lại hoặc đổi bộ dịch."
            else:
                message = "Google Dịch tạm thời không khả dụng. Hãy thử lại."
            raise ProviderError(message) from None
        except (URLError, TimeoutError, OSError):
            raise ProviderError("Không kết nối được Google Dịch. Hãy kiểm tra mạng hoặc đổi bộ dịch.") from None
        except (ValueError, TypeError, KeyError):
            raise ProviderError("Phản hồi Google Dịch không hợp lệ. Hãy thử lại.") from None
        for (index, _), text in zip(batch, translations):
            results[index] = text
