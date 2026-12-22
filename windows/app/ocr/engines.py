"""The OCR engines this platform offers (settings window "Bộ OCR"), per game in the profile."""
import importlib.util
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version


DETECTION_MODEL = "PP-OCRv6_det_small.onnx"
RECOGNITION_MODEL = "PP-OCRv6_rec_small.onnx"


@dataclass(frozen=True)
class RapidDetails:
    version: str
    detection: str = DETECTION_MODEL
    recognition: str = RECOGNITION_MODEL

    @property
    def label(self) -> str:
        ver = f" {self.version}" if self.version else ""
        return f"RapidOCR{ver} · PP-OCRv6 Small"


def rapid_details() -> RapidDetails:
    try:
        installed = version("rapidocr")
    except PackageNotFoundError:
        installed = ""
    return RapidDetails(installed)


@dataclass(frozen=True)
class Engine:
    name: str
    label: str
    note: str


WINDOWS = [
    Engine("windows", "Windows OCR", "Nhanh (~30 ms), có sẵn trong Windows. Mặc định."),
    Engine("rapid", rapid_details().label,
           f"Phát hiện: {DETECTION_MODEL}. Nhận dạng: {RECOGNITION_MODEL}. "
           "Chạy trên CPU, chậm hơn Windows OCR (khoảng 5 giây mỗi lượt đọc)."),
]
_IMPORTS = {"rapid": "rapidocr"}


def available(name: str) -> bool:
    if name == "windows":
        return True
    module = _IMPORTS.get(name)
    return module is not None and importlib.util.find_spec(module) is not None


def create(name: str):
    if name == "rapid":
        from app.ocr.rapid import RapidOcr

        return RapidOcr()
    from app.ocr.windows_ocr import WindowsOcr

    return WindowsOcr()


def actual_label(ocr) -> str:
    details = getattr(ocr, "details", None)
    return details.label if isinstance(details, RapidDetails) else "Windows OCR"
