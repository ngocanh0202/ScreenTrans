"""Measure one request per online model using fixed text, independent of the active capture."""

from time import perf_counter

from app.translate.base import ProviderError
from app.translate.google import GoogleTranslate
from app.translate.llm_prompt import REPLY_SCHEMA, build_messages, parse_reply
from app.translate.remote import RemoteError, make_client


SAMPLES = (
    ("Move to archive", "Chuyển vào kho lưu trữ"),
    ("The meeting was moved from Thursday to Friday.", "Cuộc họp được dời từ thứ Năm sang thứ Sáu."),
    ("Hold the fort while I check the accounts.", "Trông coi mọi việc giúp tôi trong lúc tôi kiểm tra sổ sách."),
)
ERRORS = {"auth": "Kiểm tra khóa hoặc quyền dùng model.", "quota": "API báo hết hạn mức.",
          "timeout": "Hết thời gian chờ.", "bad_reply": "Phản hồi sai định dạng."}


def benchmark_models(provider: str, models: tuple[str, ...], key: str, url: str = "") -> list[tuple]:
    texts = [source for source, _ in SAMPLES]
    system, user = build_messages(texts, [], None, {})
    rows = []
    for model in models:
        try:
            if provider == "google":
                translator = GoogleTranslate(key)
                translator.timeout_s = 10
                start = perf_counter()
                outputs = translator.translate(texts)
            else:
                client = make_client(provider, key, model=model, url=url)
                start = perf_counter()
                reply = client.complete(system, user, 10, schema=REPLY_SCHEMA)
                outputs = parse_reply(reply, len(texts))
            elapsed = round((perf_counter() - start) * 1000)
            if not outputs or len(outputs) != len(texts) or not all(text.strip() for text in outputs):
                raise RemoteError("bad_reply", provider)
            rows.append((model, elapsed, outputs, ""))
        except (ProviderError, RemoteError) as error:
            message = str(error) if isinstance(error, ProviderError) else ERRORS.get(error.kind, "API tạm thời không khả dụng.")
            rows.append((model, None, [], message))
        except Exception:
            rows.append((model, None, [], "Không thể gọi API. Kiểm tra kết nối và cấu hình."))
    return rows
