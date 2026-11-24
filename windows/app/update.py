"""Nightly auto-update: check the platform tag on GitHub and download the asset, verified.

Design: docs/superpowers/specs/2026-11-24-nightly-auto-update-design.md §2–§3.
"dev" builds never check; network/JSON errors are silent (None); a bad download is
deleted and raises UpdateError, never touching the running app.
"""
import hashlib
import json
import os
import shutil
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO = "ngocanh0202/ScreenTrans"
DAY = 24 * 3600
PLATFORM = "windows"
ASSET_NAME = "ScreenTrans-windows.zip"


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    sha: str
    asset_name: str
    asset_url: str
    size: int
    digest: str | None


def _open(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ScreenTrans"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def _stream(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "ScreenTrans"})
    return urllib.request.urlopen(req, timeout=30)


def _json(url: str, opener) -> dict:
    return json.loads(opener(url).decode("utf-8"))


class UpdateState:
    """Pure UI state machine: idle → available → downloading → ready, errors back to idle.

    Qt code drives this from worker-thread callbacks; rendering stays in the GUI layer.
    """

    def __init__(self) -> None:
        self.phase = "idle"
        self.info: UpdateInfo | None = None
        self.percent = 0
        self.error: str | None = None

    @property
    def can_apply(self) -> bool:
        return self.phase == "ready" and self.info is not None

    def on_found(self, info: UpdateInfo) -> None:
        self.info = info
        self.phase = "available"
        self.percent = 0
        self.error = None

    def on_progress(self, done: int, total: int) -> None:
        self.phase = "downloading"
        self.percent = int(done * 100 / total) if total > 0 else 0

    def on_downloaded(self) -> None:
        self.phase = "ready"
        self.percent = 100

    def on_error(self, message: str) -> None:
        self.phase = "idle"
        self.percent = 0
        self.error = message


def should_check(now: float, last: float) -> bool:
    """At most one update check per 24h (last is an epoch timestamp; 0 = never checked)."""
    return now - last >= DAY


def check_for_update(current_sha: str, opener=_open) -> UpdateInfo | None:
    """The nightly asset when the tag moved past this build, else None."""
    if current_sha == "dev":
        return None
    try:
        ref = _json(f"https://api.github.com/repos/{REPO}/git/refs/tags/nightly-{PLATFORM}", opener)
        sha = ref["object"]["sha"]
        if sha == current_sha:
            return None
        release = _json(f"https://api.github.com/repos/{REPO}/releases/tags/nightly-{PLATFORM}", opener)
        asset = next(a for a in release["assets"] if a["name"] == ASSET_NAME)
        return UpdateInfo(sha, asset["name"], asset["browser_download_url"],
                          int(asset.get("size", 0)), asset.get("digest"))
    except (OSError, ValueError, KeyError, StopIteration):
        return None


def download_update(info: UpdateInfo, dest_dir: Path, progress=lambda done, total: None, opener=_stream) -> Path:
    """Download to <dest_dir>/<asset> via a .part file; verify sha256 (when given) and the zip."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = dest_dir / (info.asset_name + ".part")
    dest = dest_dir / info.asset_name
    digest = hashlib.sha256()
    done = 0
    try:
        with opener(info.asset_url) as r, part.open("wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress(done, info.size)
        if info.digest and digest.hexdigest() != info.digest.split(":", 1)[-1]:
            raise UpdateError("SHA-256 không khớp (file tải hỏng).")
        if info.asset_name.endswith((".zip", ".apk")):
            with part.open("rb") as f:
                if f.read(2) != b"PK":
                    raise UpdateError("File tải không phải zip/APK hợp lệ.")
            with zipfile.ZipFile(part) as z:
                if z.testzip() is not None:
                    raise UpdateError("File zip hỏng (testzip).")
        part.replace(dest)
        return dest
    except Exception as e:
        part.unlink(missing_ok=True)
        dest.unlink(missing_ok=True)
        if isinstance(e, UpdateError):
            raise
        raise UpdateError(str(e)) from e


def prepare_apply(zip_path: Path, install_dir: Path, data_dir: Path) -> Path:
    """Stage the zip and write apply.cmd (the caller starts it, then exits).

    The cmd waits for this process's PID to exit, renames the install dir to
    <install>.old-<timestamp> (a full backup, nothing deleted), moves the staged
    ScreenTrans in, and starts the new exe. On failure it restores the backup and
    writes update-error.txt. Guards: the exe exists, data_dir is not inside the
    install dir (it would be moved away), the install dir is writable.
    """
    zip_path, install_dir, data_dir = Path(zip_path), Path(install_dir), Path(data_dir)
    if not (install_dir / "ScreenTrans.exe").is_file():
        raise UpdateError("Thư mục cài app không có ScreenTrans.exe.")
    if data_dir == install_dir or install_dir in data_dir.parents:
        raise UpdateError("Thư mục dữ liệu nằm trong thư mục cài app; không cập nhật được.")
    try:
        probe = install_dir / ".update-write-test"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        raise UpdateError("Thư mục cài app không ghi được.") from e
    staging = data_dir / "update" / "app"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(staging)
    staged = staging / "ScreenTrans"
    if not (staged / "ScreenTrans.exe").is_file():
        raise UpdateError("Gói cập nhật không có ScreenTrans/ScreenTrans.exe.")
    backup = install_dir.with_name(install_dir.name + ".old-" + time.strftime("%Y%m%d-%H%M"))
    cmd = data_dir / "update" / "apply.cmd"
    cmd.write_text(f"""@echo off
setlocal
set TRIES=0
:wait
timeout /t 1 /nobreak >nul
set /a TRIES+=1
if %TRIES% GTR 60 goto failwait
tasklist /FI "PID eq {os.getpid()}" | find "{os.getpid()}" >nul && goto wait
move "{install_dir}" "{backup}" || goto failold
move "{staged}" "{install_dir}" || goto restore
start "" "{install_dir}\\ScreenTrans.exe"
goto cleanup
:restore
move "{backup}" "{install_dir}"
:failold
echo apply failed> "%~dp0update-error.txt"
goto cleanup
:failwait
echo old process did not exit> "%~dp0update-error.txt"
:cleanup
del "%~f0"
""", encoding="utf-8")
    return cmd
