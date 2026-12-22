# PyInstaller spec for the ScreenTrans tray app (onedir, no console).
# Build from the repo root:  .venv\Scripts\pyinstaller windows\screentrans.spec --noconfirm
from importlib.util import find_spec
from pathlib import Path
from shutil import which

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent  # noqa: F821 (SPECPATH is provided by PyInstaller)

datas = [
    (str(ROOT / "shared" / "glossary"), "shared/glossary"),
    (str(ROOT / "windows" / "app" / "gui" / "assets"), "app/gui/assets"),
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
hiddenimports += collect_submodules("windows_capture")
if find_spec("rapidocr") is not None:
    package_data, package_binaries, package_imports = collect_all("rapidocr")
    datas += package_data + copy_metadata("rapidocr")
    binaries += package_binaries + collect_dynamic_libs("onnxruntime")
    hiddenimports += package_imports + collect_submodules("onnxruntime.capi") + ["cv2", "pyclipper", "shapely"]

# Reproducible CPU runtimes are prepared by the release workflow before invoking PyInstaller.
runtime_dir = ROOT / "windows" / "build" / "translation"
bergamot_dir = ROOT / "windows" / "native" / "bergamot"
node = which("node.exe")
if node and (bergamot_dir / "node_modules" / "@browsermt").is_dir() and (runtime_dir / "firefox" / "model").is_dir():
    datas.extend((str(bergamot_dir / name), "runtimes/firefox")
                 for name in ("worker.mjs", "node-worker.mjs", "package-lock.json"))
    datas.append((str(bergamot_dir / "node_modules" / "@browsermt"), "runtimes/firefox/node_modules/@browsermt"))
    datas.append((str(runtime_dir / "firefox" / "model"), "runtimes/firefox/model"))
    binaries.append((node, "runtimes/firefox"))
    node_license = Path(node).with_name("LICENSE")
    if node_license.is_file():
        datas.append((str(node_license), "runtimes/firefox"))
llama_dir = runtime_dir / "llama"
if (llama_dir / "llama-server.exe").is_file():
    for path in llama_dir.iterdir():
        if path.suffix.lower() == ".dll" or (path.name.startswith("llama-server") and path.suffix.lower() == ".exe"):
            binaries.append((str(path), "runtimes/llama"))
        elif path.name.upper().startswith(("LICENSE", "COPYING")):
            datas.append((str(path), "runtimes/llama"))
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
    icon=str(ROOT / "windows" / "app" / "gui" / "assets" / "brand" / "app.ico"),  # scripts/make_app_icon.py
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ScreenTrans", upx=False)  # noqa: F821
