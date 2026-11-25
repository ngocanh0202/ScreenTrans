"""Download translation models listed in the public manifest.json, verified by SHA-256."""
import hashlib
import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from app.translate.base import ModelNotFound

CHUNK = 1 << 20
COMPLETE = ".complete"  # written once every file of a model version is downloaded and verified


class ModelDownloadError(Exception):
    pass


HF_HOST = "huggingface.co"
MAX_REDIRECTS = 5


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects come back as HTTPError: open_url follows them itself, deciding the token per hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_opener():
    return urllib.request.build_opener(_NoRedirect).open


def private_manifest_url(repo: str) -> str:
    """The manifest of a private model list (docs/superpowers/specs/2026-11-25-private-model-list-design.md)."""
    return f"https://{HF_HOST}/{repo.strip().strip('/')}/resolve/main/manifest.json"


def open_url(url: str, token: str | None = None, timeout: float = 60, opener=None):
    """GET `url` following redirects by hand: `Authorization: Bearer <token>` is sent only on https hops to
    huggingface.co, never to the CDN a private file redirects to (urllib would forward it)."""
    import urllib.parse

    if token and urllib.parse.urlsplit(url).scheme != "https":
        raise ModelDownloadError(f"Refusing to send the Hugging Face token over plain http ({url}): https only.")
    open_ = opener or _default_opener()
    for _ in range(MAX_REDIRECTS + 1):
        parts = urllib.parse.urlsplit(url)
        req = urllib.request.Request(url)
        if token and parts.scheme == "https" and parts.hostname == HF_HOST:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            return open_(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308) or not e.headers.get("Location"):
                raise
            url = urllib.parse.urljoin(url, e.headers["Location"])
            e.close()  # release the redirect's connection before the next hop
    raise ModelDownloadError(f"Too many redirects while downloading {url}.")


def _fetch_manifest(url: str, token: str | None = None) -> dict:
    try:
        with open_url(url, token, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except ModelDownloadError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ModelDownloadError(
            f"Cannot read the model manifest at {url} ({e}). Check the network, or pass --model-dir "
            f"with a locally exported model."
        ) from e


def _download(url: str, dest: Path, sha256: str, on_bytes: Callable[[int], None], token: str | None = None) -> None:
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    try:
        with open_url(url, token, timeout=60) as r, part.open("wb") as f:
            while chunk := r.read(CHUNK):
                f.write(chunk)
                digest.update(chunk)
                on_bytes(len(chunk))
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise ModelDownloadError(
            f"Download of {dest.name} failed ({e}). Try again, or pass --model-dir with a local model."
        ) from e
    if digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise ModelDownloadError(
            f"{dest.name}: SHA-256 mismatch (file corrupted or manifest outdated). Try again later."
        )
    part.replace(dest)


def ensure_model(
    model_id: str,
    manifest_url: str,
    data_dir: Path,
    platform: str = "windows",
    progress: Callable[[int, int], None] | None = None,
    token: str | None = None,
) -> Path:
    try:
        manifest = _fetch_manifest(manifest_url, token)
    except ModelDownloadError:
        local = _newest_complete(Path(data_dir) / "models" / model_id)
        if local is not None:  # offline: use what is already on disk
            return local
        raise
    entry = next(
        (m for m in manifest.get("models", []) if m["id"] == model_id and m["platform"] == platform), None
    )
    if entry is None:
        local = _newest_complete(Path(data_dir) / "models" / model_id)
        if local is not None:  # a model added from a folder (Settings → Model): not published
            return local
        raise ModelNotFound(f"Model '{model_id}' for {platform} is not in the manifest at {manifest_url}.")
    model_dir = Path(data_dir) / "models" / model_id / entry["version"]
    missing = [
        f for f in entry["files"]
        if not (model_dir / f["path"]).is_file() or (model_dir / f["path"]).stat().st_size != f["size"]
    ]
    total = sum(f["size"] for f in missing)
    done = 0

    def on_bytes(n: int) -> None:
        nonlocal done
        done += n
        if progress is not None:
            progress(done, total)

    for f in missing:
        _download(f["url"], model_dir / f["path"], f["sha256"], on_bytes, token)
    (model_dir / COMPLETE).write_text(entry["version"], encoding="utf-8")
    for old in model_dir.parent.iterdir():  # a new version replaces the old ones (disk space)
        if old.is_dir() and old != model_dir:
            shutil.rmtree(old, ignore_errors=True)
    return model_dir


def fetch_manifest(manifest_url: str, platform: str = "windows", token: str | None = None) -> list[dict]:
    """The manifest's models for this platform (raises ModelDownloadError offline / on a bad token)."""
    return [m for m in _fetch_manifest(manifest_url, token).get("models", []) if m.get("platform") == platform]


def installed(data_dir: Path) -> dict[str, list[str]]:
    """Models on disk: id -> its completely downloaded versions."""
    root = Path(data_dir) / "models"
    out: dict[str, list[str]] = {}
    for d in sorted(root.glob("*/*")) if root.is_dir() else []:
        if (d / COMPLETE).is_file():
            out.setdefault(d.parent.name, []).append(d.name)
    return out


def delete_model(data_dir: Path, model_id: str) -> None:
    shutil.rmtree(Path(data_dir) / "models" / model_id, ignore_errors=True)


def import_folder(src: Path, data_dir: Path, model_id: str) -> Path:
    """A model exported on this PC (e.g. a private fine-tune) copied in as data_dir/models/<id>/local."""
    src = Path(src)
    if not (src / "model.bin").is_file():
        raise ModelDownloadError(f"{src} is not a CTranslate2 model folder (no model.bin): export it with "
                                 f"python -m models.export ct2 <id> --hf-id <folder>.")
    dest = Path(data_dir) / "models" / model_id / "local"
    shutil.rmtree(dest.parent, ignore_errors=True)
    shutil.copytree(src, dest)
    (dest / COMPLETE).write_text("local", encoding="utf-8")
    return dest


def _newest_complete(model_root: Path) -> Path | None:
    done = [d for d in model_root.glob("*") if (d / COMPLETE).is_file()] if model_root.is_dir() else []
    return max(done, key=lambda d: (d / COMPLETE).stat().st_mtime) if done else None
