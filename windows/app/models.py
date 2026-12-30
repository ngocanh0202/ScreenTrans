"""Download translation models listed in the public manifest.json, verified by SHA-256."""
import hashlib
import itertools
import json
import shutil
import threading
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Callable

from app.translate.base import ModelNotFound

CHUNK = 1 << 20
IMPORTED = "local"  # the version of a model added from a folder; "local-2"… while an earlier one is still there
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


def _why(e: OSError) -> str:
    """The reason alone: the text of an OSError also has the full path of its file."""
    return str(e) if isinstance(e, urllib.error.URLError) or not e.strerror else e.strerror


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
            f"Download of {dest.name} failed ({_why(e)}). Try again, or pass --model-dir with a local model."
        ) from e
    if digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise ModelDownloadError(
            f"{dest.name}: SHA-256 mismatch (file corrupted or manifest outdated). Try again later."
        )
    part.replace(dest)


# Over the two below, and over choosing or removing a version. Reentrant: release() may come from the garbage collector.
_guard = threading.RLock()
_loaded: Counter[Path] = Counter()   # version folder -> how many translators have it loaded
_downloads: dict[Path, threading.Lock] = {}  # model folder -> held while its files come


def _model_root(data_dir: Path, model_id: str) -> Path:
    return Path(data_dir) / "models" / model_id


def _download_lock(root: Path) -> threading.Lock:
    with _guard:
        return _downloads.setdefault(root.absolute(), threading.Lock())


def hold_newest(data_dir: Path, model_id: str) -> Path | None:
    """The newest complete version on this computer, to be loaded: it is not removed before release(). None: there is
    none. Neither asks for an update nor waits for one."""
    root = _model_root(data_dir, model_id)
    with _guard:
        newest = _newest_complete(root)
        if newest is None:
            return None
        _loaded[newest.absolute()] += 1
    lock = _download_lock(root)
    if lock.acquire(blocking=False):  # versions an update had to leave, as they were loaded then
        try:
            _remove_versions(root, keep=newest, imported=False)
        finally:
            lock.release()
    return newest


def newest_version(data_dir: Path, model_id: str) -> str:
    """The version hold_newest() would give now, "" when there is none."""
    newest = _newest_complete(_model_root(data_dir, model_id))
    return newest.name if newest is not None else ""


def release(version: Path) -> None:
    """The translator that had this version loaded is gone."""
    version = Path(version).absolute()
    with _guard:
        _loaded[version] -= 1
        if _loaded[version] <= 0:
            del _loaded[version]


def _is_imported(version: Path) -> bool:
    return version.name == IMPORTED or version.name.startswith(IMPORTED + "-")


def _remove_versions(root: Path, keep: Path, imported: bool) -> None:
    """The other versions (disk space) but those that are loaded; the user's own only when `imported`."""
    for old in list(root.iterdir()):
        if not old.is_dir() or old == keep or (_is_imported(old) and not imported):
            continue
        with _guard:
            if old.absolute() in _loaded:
                continue
            try:
                (old / COMPLETE).unlink(missing_ok=True)  # first: what is half removed is never loaded
            except OSError:
                continue
        shutil.rmtree(old, ignore_errors=True)


def ensure_model(
    model_id: str,
    manifest_url: str,
    data_dir: Path,
    platform: str = "windows",
    progress: Callable[[int, int], None] | None = None,
    token: str | None = None,
) -> Path:
    """Download the published version, unless it is here, in place of the others; the newest one here when the list cannot
    be read or does not have the model. For the user's "Tải về" / "Cập nhật", and for a model that is not here at all:
    loading takes hold_newest() first. A second call for the same model waits for the first and finds its files."""
    root = _model_root(data_dir, model_id)
    with _download_lock(root):
        try:
            manifest = _fetch_manifest(manifest_url, token)
        except ModelDownloadError:
            local = _newest_complete(root)
            if local is not None:  # offline: use what is already on disk
                return local
            raise
        entry = next(
            (m for m in manifest.get("models", []) if m["id"] == model_id and m["platform"] == platform), None
        )
        if entry is None:
            local = _newest_complete(root)
            if local is not None:  # a model added from a folder (Settings → Model): not published
                return local
            raise ModelNotFound(f"Model '{model_id}' for {platform} is not in the manifest at {manifest_url}.")
        try:
            return _fetch_version(root, entry, progress, token)
        except OSError as e:
            raise ModelDownloadError(f"Không ghi được file model ({_why(e)}).") from e


def _fetch_version(root: Path, entry: dict, progress: Callable[[int, int], None] | None, token: str | None) -> Path:
    model_dir = root / entry["version"]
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
    _remove_versions(root, keep=model_dir, imported=True)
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
    """A model exported on this PC (e.g. a private fine-tune) copied in as data_dir/models/<id>/local, in
    place of the other versions but those that are loaded."""
    src = Path(src)
    if not (src / "model.bin").is_file():
        raise ModelDownloadError(f"{src.name} is not a CTranslate2 model folder (no model.bin): export it with "
                                 f"python -m models.export ct2 <id> --hf-id <folder>.")
    root = _model_root(data_dir, model_id)
    lock = _download_lock(root)
    if not lock.acquire(blocking=False):  # called by the window: it does not wait
        raise ModelDownloadError("Model này đang được tải. Hãy thử lại khi tải xong.")
    try:
        names = (IMPORTED if n == 1 else f"{IMPORTED}-{n}" for n in itertools.count(1))
        dest = next(root / name for name in names if not (root / name).exists())
        try:
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns(COMPLETE))
            (dest / COMPLETE).write_text(dest.name, encoding="utf-8")
        except OSError:
            shutil.rmtree(dest, ignore_errors=True)
            raise
        _remove_versions(root, keep=dest, imported=True)
    finally:
        lock.release()
    return dest


def _newest_complete(model_root: Path) -> Path | None:
    done = [d for d in model_root.glob("*") if (d / COMPLETE).is_file() and (d / "model.bin").is_file()]
    return max(done, key=lambda d: (d / COMPLETE).stat().st_mtime) if done else None
