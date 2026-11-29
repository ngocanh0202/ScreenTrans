import json
from urllib.error import HTTPError

import pytest

from app.translate.base import ProviderError
from app.translate.google import GoogleTranslate


def test_basic_request_transmits_only_recognized_text_and_language_parameters():
    payloads = []

    def request(req, timeout):
        body = json.loads(req.data)
        assert req.full_url == "https://translation.googleapis.com/language/translate/v2"
        assert req.headers["X-goog-api-key"] == "user-key"
        assert set(body) == {"q", "source", "target", "format"}
        assert (body["source"], body["target"], body["format"]) == ("en", "vi", "text")
        payloads.append(body)
        return {"data": {"translations": [{"translatedText": f"Vi: {s}"} for s in body["q"]]}}

    translator = GoogleTranslate("user-key", request=request)
    for index in range(10):
        assert translator.translate([f"First {index}", "", "Second"]) == [f"Vi: First {index}", "", "Vi: Second"]
    assert len(payloads) == 10


@pytest.mark.parametrize(("status", "expected"), [(403, "khóa"), (429, "hạn mức"), (302, "chuyển hướng")])
def test_http_failures_have_actionable_messages(status, expected):
    def request(req, timeout):
        raise HTTPError(req.full_url, status, "secret text", None, None)

    with pytest.raises(ProviderError, match=expected):
        GoogleTranslate("test", request=request).translate(["Hello"])
