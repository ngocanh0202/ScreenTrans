"""Install the pinned EN→VI model assets used by ScreenTrans's offline providers."""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    sha256: str
    compressed: str = ""
    size: int = 0  # bytes, for those checked against the free disk space


MOZILLA = "https://firefox-settings-attachments.cdn.mozilla.net/main-workspace/translations-models-v2/"
FIREFOX = (
    Asset("vocab.envi.spm", MOZILLA + "068c956e-df98-4a92-afd3-c9558a5112c0.zst",
          "f92b1bc63a78b5d6df7393bcd82116300adfc281f6dfc2b404f60f343828300f", "zst"),
    Asset("lex.50.50.envi.s2t.bin", MOZILLA + "8c1496df-6214-415f-8fff-fc909b09f2d8.zst",
          "bbd8db580c380045eec351fd6a20ad0205853418fff56dbd2cc45c4c70bf4b95", "zst"),
    Asset("model.envi.intgemm.alphas.bin", MOZILLA + "b2fdb03b-d12f-47ad-b433-6a226e79e06d.zst",
          "4a48edf88d1c31af324f610c5d58540e231c6eb724ba77be77b9772d8dd969cc", "zst"),
)
HY_MT = Asset("Hy-MT2-1.8B-Q4_K_M.gguf",
              "https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/resolve/main/Hy-MT2-1.8B-Q4_K_M.gguf",
              "dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699", size=1_130_000_000)
HY_MT3 = Asset("Hy-MT3-1.8B-Q4_K_M.gguf",
               "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q4_K_M.gguf",
               "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942", size=1_348_432_160)
HY_MT_MODELS = {"hy-mt": ("hy-mt2-q4", HY_MT), "hy-mt3": ("hy-mt3-q4", HY_MT3)}  # provider: (folder, model)
LLAMA = Asset("llama-b12359-bin-win-cpu-x64.zip",
              "https://github.com/ggml-org/llama.cpp/releases/download/b12359/llama-b12359-bin-win-cpu-x64.zip",
              "837c1655e87df3b66989f4be33a792a1399c785bf259038dc75c900096683e69")


def _root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    return Path(bundled) / "runtimes" if bundled else Path(__file__).resolve().parents[2] / "build" / "translation"


def firefox_worker() -> tuple[Path | None, Path]:
    if getattr(sys, "frozen", False):
        path = _root() / "firefox"
        return path / "node.exe", path / "worker.mjs"
    node = shutil.which("node.exe") or shutil.which("node")
    return Path(node) if node else None, Path(__file__).resolve().parents[2] / "native" / "bergamot" / "worker.mjs"


def _prepared(directory: Path, assets) -> bool:
    marker = directory / ".verified"
    try:
        return marker.read_text(encoding="ascii") == ":".join(asset.sha256 for asset in assets) and all(
            (directory / asset.name).stat().st_size > 0 for asset in assets)
    except OSError:
        return False


def firefox_model(data_dir: Path) -> Path | None:
    installed = Path(data_dir) / "providers" / "firefox-3.0"
    packaged = _root() / "firefox" / "model"
    return next((path for path in (packaged, installed) if _prepared(path, FIREFOX)), None)


def hy_mt_model(data_dir: Path, provider: str = "hy-mt") -> Path | None:
    folder, asset = HY_MT_MODELS[provider]
    directory = Path(data_dir) / "providers" / folder
    return directory / asset.name if _prepared(directory, (asset,)) else None


def llama_server(data_dir: Path) -> Path | None:
    return next((path for path in (_root() / "llama" / "llama-server.exe",
                                  Path(data_dir) / "providers" / "llama-b12359" / "llama-server.exe")
                 if path.is_file()), None)


def hy_mt_ready(data_dir: Path, provider: str = "hy-mt") -> bool:
    return hy_mt_model(data_dir, provider) is not None and llama_server(data_dir) is not None


def need_space(directory: Path, size: int) -> None:
    """Raise when `size` more bytes do not fit on the disk of `directory` (it may not exist yet)."""
    from app.translate.catalog import size_text

    while not directory.exists():
        directory = directory.parent
    free = shutil.disk_usage(directory).free
    if free < size:
        raise OSError(f"Ổ đĩa không đủ chỗ: cần {size_text(size)}, còn {size_text(free)}.")


def _download(asset: Asset, directory: Path, progress) -> Path:
    target = directory / (asset.name + ".download")
    digest = hashlib.sha256()
    size = 0
    with urlopen(asset.url, timeout=25) as response, target.open("wb") as stream:
        total = int(response.headers.get("Content-Length") or 0)
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            stream.write(chunk)
            size += len(chunk)
            if progress:
                progress(size, total)
    if digest.hexdigest() != asset.sha256:
        raise OSError(f"Mã SHA-256 không khớp cho {asset.name}. Hãy thử tải lại.")
    if asset.compressed == "zst":
        import zstandard

        output = directory / asset.name
        with target.open("rb") as src, output.open("wb") as dst:
            zstandard.ZstdDecompressor().copy_stream(src, dst)
        target.unlink()
        return output
    return target


def _install_models(directory: Path, assets, progress) -> None:
    if _prepared(directory, assets):
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="prepare-", dir=directory.parent) as staging:
        downloaded = [(asset, _download(asset, Path(staging), progress)) for asset in assets]
        directory.mkdir(parents=True, exist_ok=True)
        for asset, path in downloaded:
            _publish(path, directory / asset.name)
        marker = directory / ".verified.tmp"
        marker.write_text(":".join(asset.sha256 for asset in assets), encoding="ascii")
        marker.replace(directory / ".verified")


def _publish(source: Path, target: Path) -> None:
    # A Windows move can retain the staging directory's private access attributes.
    pending = target.with_suffix(target.suffix + ".install")
    shutil.copyfile(source, pending)
    pending.replace(target)


def install_llama(directory: Path, progress=None) -> None:
    if (directory / "llama-server.exe").is_file():
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="prepare-llama-", dir=directory.parent) as staging:
        staging = Path(staging)
        archive = _download(LLAMA, staging, progress)
        with ZipFile(archive) as zipfile:
            for entry in zipfile.infolist():
                name = Path(entry.filename).name
                if not entry.is_dir() and name.lower().endswith((".exe", ".dll", ".txt")):
                    with zipfile.open(entry) as src, (staging / name).open("wb") as dst:
                        shutil.copyfileobj(src, dst)
        if not (staging / "llama-server.exe").is_file():
            raise OSError("Bộ chạy tải về thiếu llama-server.exe")
        directory.mkdir(parents=True, exist_ok=True)
        for file in staging.iterdir():
            if file.is_file() and file != archive and file.name != "llama-server.exe":
                _publish(file, directory / file.name)
        _publish(staging / "llama-server.exe", directory / "llama-server.exe")


def prepare(provider: str, data_dir: Path, progress=None) -> None:
    data_dir = Path(data_dir)
    if provider == "firefox":
        if firefox_model(data_dir) is None:
            _install_models(data_dir / "providers" / "firefox-3.0", FIREFOX, progress)
    elif provider in HY_MT_MODELS:
        folder, model = HY_MT_MODELS[provider]
        if hy_mt_model(data_dir, provider) is None:
            need_space(data_dir, 2 * model.size)  # the download, then its verified copy (_publish)
        if llama_server(data_dir) is None:
            install_llama(data_dir / "providers" / "llama-b12359", progress)
        _install_models(data_dir / "providers" / folder, (model,), progress)
    else:
        raise ValueError("Bộ dịch này không dùng gói tải về.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("firefox", *HY_MT_MODELS, "bundle"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "bundle":
        _install_models(args.directory / "firefox" / "model", FIREFOX, None)
        install_llama(args.directory / "llama")
    else:
        prepare(args.action, args.directory)
