"""The loading steps shown while a mode's translator and OCR get ready."""

DOWNLOAD = "Đang tải model dịch… {done}/{total} MB"
MODEL = "Đang nạp model dịch…"
OCR = "Đang khởi động OCR…"
READY = "Sẵn sàng"


def download_text(done: int, total: int) -> str:
    """Bytes downloaded so far, in whole MB."""
    return DOWNLOAD.format(done=round(done / 1e6), total=round(total / 1e6))
