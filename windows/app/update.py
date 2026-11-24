"""Nightly auto-update: check the platform tag on GitHub and download the asset, verified.

Design: docs/superpowers/specs/2026-11-24-nightly-auto-update-design.md §2–§3.
"dev" builds never check; network/JSON errors are silent (None); a bad download is
deleted and raises UpdateError, never touching the running app.
"""
import hashlib
import json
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
