# PyInstaller spec for the ScreenTrans tray app (onedir, no console).
# Build from the repo root:  .venv\Scripts\pyinstaller windows\screentrans.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 (SPECPATH is provided by PyInstaller)

datas = [
    (str(ROOT / "shared" / "glossary"), "shared/glossary"),
    (str(ROOT / "windows" / "config.yaml"), "windows"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "NOTICE.md"), "."),
]
hiddenimports = (
    collect_submodules("winrt")
    + collect_submodules("transformers.models.marian")
    + collect_submodules("transformers.models.mbart")
    + ["sentencepiece", "sacremoses"]
)
binaries = collect_dynamic_libs("ctranslate2")
# RapidOCR (PaddleOCR models on onnxruntime): the "RapidOCR (PaddleOCR)" choice in Bộ OCR. It used to be excluded,
# so the packaged app could never select it. Bundled when installed (windows/requirements-rapidocr.txt).
try:
    _r_datas, _r_bins, _r_hidden = collect_all("rapidocr_onnxruntime")
    datas += _r_datas
    binaries += _r_bins + collect_dynamic_libs("onnxruntime")
    hiddenimports += _r_hidden + collect_submodules("onnxruntime.capi") + ["cv2", "pyclipper", "shapely"]
except Exception:  # not installed: the app offers Windows OCR only
    pass
# Dev-only / unused heavy packages that transformers may try to pull in.
excludes = ["torch", "torchvision", "tensorflow", "jax", "flax", "onnx", "optimum",
            "sacrebleu", "matplotlib", "IPython", "notebook", "pytest"]

a = Analysis(  # noqa: F821
    [str(ROOT / "windows" / "app" / "__main__.py")],
    pathex=[str(ROOT / "windows")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ScreenTrans",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ScreenTrans", upx=False)  # noqa: F821
