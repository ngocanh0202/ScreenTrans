"""Discover a newer stable release and verify the platform's download.
"dev" builds never check; network/JSON errors are silent (None); a bad download is
deleted and raises UpdateError, never touching the running app.
"""
import hashlib
import json
import os
import re
import shutil
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO = "ngocanh0202/ScreenTrans"
DAY = 24 * 3600
ASSET_NAME = "ScreenTrans-windows.zip"


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    asset_name: str
    asset_url: str
    size: int
    digest: str | None
    notes: str = ""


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
    """Pure UI state machine: idle → available → downloading → ready; a failed download goes back to available
    (the button stays, the user can try again — it used to vanish until the next check a day later).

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
        self.phase = "available" if self.info is not None else "idle"
        self.percent = 0
        self.error = message


def should_check(now: float, last: float) -> bool:
    """At most one update check per 24h (last is an epoch timestamp; 0 = never checked)."""
    return now - last >= DAY


def _version(tag: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag)
    return tuple(map(int, match.groups())) if match else None


def check_for_update(current_version: str, opener=_open) -> UpdateInfo | None:
    """Use the stable release asset only when its version exceeds the installed one."""
    current = _version(current_version)
    if current is None:
        return None
    try:
        release = _json(f"https://api.github.com/repos/{REPO}/releases/latest", opener)
        tag = release["tag_name"]
        version = _version(tag)
        if release["draft"] or release["prerelease"] or version is None or version <= current:
            return None
        asset = next(a for a in release["assets"] if a["name"] == ASSET_NAME)
        url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET_NAME}"
        size = int(asset["size"])
        if asset["browser_download_url"] != url or size <= 0:
            return None
        return UpdateInfo(tag, ASSET_NAME, url, size, asset.get("digest"), release.get("body") or "")
    except (OSError, TypeError, ValueError, KeyError, StopIteration):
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
        if info.size and done != info.size:
            raise UpdateError("Kích thước tệp cập nhật không khớp.")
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


@dataclass(frozen=True)
class ApplyPlan:
    cmd: Path             # apply.cmd: ASCII only, every path comes from `env`
    env: dict[str, str]   # ST_INSTALL / ST_BACKUP / ST_STAGED / ST_STAGING / ST_ZIP / ST_EXE: the cmd's environment


# cmd.exe reads a batch file in the OEM code page, so a path written into it ("C:\\Games\\Trò chơi") came out
# garbled and `move` failed; a "%" in a path was expanded as a variable. The script holds no path at all: they
# arrive as environment variables (Unicode), and %VAR% is expanded once, never again inside the value.
# Tools by full path: a Git / MSYS folder in PATH has its own timeout and find (seen: the wait was skipped).
# The 1 s wait is ping, not timeout.exe: timeout exits at once without a console ("Input redirection is not
# supported"), and the 60-try wait for the old app ran out in moments.
APPLY_CMD = r"""@echo off
setlocal
set TRIES=0
:wait
"%SystemRoot%\System32\PING.EXE" -n 2 127.0.0.1 >nul
set /a TRIES+=1
if %TRIES% GTR 60 goto failwait
"%SystemRoot%\System32\tasklist.exe" /FI "PID eq {pid}" | "%SystemRoot%\System32\find.exe" "{pid}" >nul && goto wait
move "%ST_INSTALL%" "%ST_BACKUP%" || goto failold
rem move cannot cross drives (staging in %%LOCALAPPDATA%%, the app may be on D:); robocopy /E copies, deletes nothing
"%SystemRoot%\System32\robocopy.exe" "%ST_STAGED%" "%ST_INSTALL%" /E /NFL /NDL /NJH /NJS
if errorlevel 8 goto restore
start "" "%ST_EXE%"
rem an update replaces the app: the backup (kept only to restore a failed copy), the staged copy and the zip go
"%SystemRoot%\System32\cmd.exe" /c rmdir /s /q "%ST_BACKUP%"
"%SystemRoot%\System32\cmd.exe" /c rmdir /s /q "%ST_STAGING%"
del /q "%ST_ZIP%" 2>nul
goto cleanup
:restore
move "%ST_BACKUP%" "%ST_INSTALL%"
:failold
echo apply failed> "%~dp0update-error.txt"
goto cleanup
:failwait
echo old process did not exit> "%~dp0update-error.txt"
:cleanup
del "%~f0"
"""


def old_backups(install_dir: Path) -> list[Path]:
    """Earlier `<install>.old-*` backups beside the install folder."""
    install_dir = Path(install_dir)
    return sorted(p for p in install_dir.parent.glob(install_dir.name + ".old-*") if p.is_dir())


def prepare_apply(zip_path: Path, install_dir: Path, data_dir: Path) -> ApplyPlan:
    """Stage the zip and write apply.cmd (the caller starts it with `env`, then exits).

    The cmd waits for this process's PID to exit, renames the install dir to
    <install>.old-<timestamp>, copies the staged ScreenTrans in, starts the new exe and deletes the backup, the
    staged copy and the zip: an update replaces the app, nothing old is kept. The backup exists only during the
    swap: on a failed copy it is moved back and update-error.txt written. Earlier `.old-*` folders (left by the
    updater of v0.8.1 and before) are deleted here and at startup (cleanup_after_update).
    Guards: the exe exists, data_dir is not inside the install dir (it would be moved
    away), the install dir is writable.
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
    for old in old_backups(install_dir):  # the install about to become the backup is newer than all of them
        shutil.rmtree(old, ignore_errors=True)
    backup = install_dir.with_name(install_dir.name + ".old-" + time.strftime("%Y%m%d-%H%M%S"))
    cmd = data_dir / "update" / "apply.cmd"
    cmd.write_text(APPLY_CMD.replace("{pid}", str(os.getpid())), encoding="ascii", newline="\r\n")
    return ApplyPlan(cmd, {"ST_INSTALL": str(install_dir), "ST_BACKUP": str(backup), "ST_STAGED": str(staged),
                           "ST_STAGING": str(staging), "ST_ZIP": str(zip_path),
                           "ST_EXE": str(install_dir / "ScreenTrans.exe")})


def cleanup_after_update(install_dir: Path | None, data_dir: Path) -> None:
    """At startup: delete what an update left (best effort). `<install>.old-*` backups (kept by the updater of
    v0.8.1 and before), the staged copy and downloaded zips (a download always starts over); the small marker
    files (update-error.txt, deferred_version, last_check_*) stay. install_dir None: not a packaged app."""
    update = Path(data_dir) / "update"
    leftovers = [update / "app", *update.glob("*.zip"), *update.glob("*.zip.part")]
    if install_dir is not None:
        leftovers += old_backups(Path(install_dir))
    for path in leftovers:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
