"""Sharing subtitles on Hugging Face (spec section "Hugging Face"): a public dataset repo with index.json and one
gzip file per game version. Anyone downloads; only the Windows app uploads, with a write token, in one commit.

`http(method, url, headers, body) -> (status, body)` is injected (tests use a fake); the default uses urllib.
API calls follow huggingface_hub's own client: preupload, LFS batch (basic transfer) + verify, NDJSON commit."""
import base64
import gzip
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Callable

from app.subtitles.format import SubtitleError, SubtitleFile, dumps, parse

DEFAULT_REPO = "anhbui02/screentrans-subtitles"
HF = "https://huggingface.co"
MAX_UPLOAD = 20 * 1024 * 1024    # compressed; larger files need the multipart LFS transfer
MAX_DOWNLOAD = 50 * 1024 * 1024
LFS_HEADERS = {"Accept": "application/vnd.git-lfs+json", "Content-Type": "application/vnd.git-lfs+json"}

Http = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


class HubError(Exception):
    """Something went wrong talking to Hugging Face; the message is for the user."""


@dataclass(frozen=True)
class Listing:
    id: str
    title: str
    exe: str
    version: str
    file: str      # path in the repo
    size: int      # bytes of the .json.gz
    entries: int
    sha256: str    # of the .json.gz
    updated: str   # YYYY-MM-DD


def urllib_http(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read(MAX_DOWNLOAD + 1)
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, OSError):
        raise HubError("Không kết nối được Hugging Face. Kiểm tra mạng rồi thử lại.") from None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", text.strip().lower()).strip("-.")


def listing_id(exe: str, title: str, version: str) -> str:
    return f"{_slug(exe) or _slug(title) or 'game'}/{_slug(version) or 'latest'}"


def size_text(n: int) -> str:
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")


def _resolve(repo: str, path: str, revision: str = "main") -> str:
    return f"{HF}/datasets/{repo}/resolve/{revision}/{path}"


def _auth(token: str | None) -> dict:
    return {"Authorization": f"Bearer {token}"} if token else {}


def _check(status: int, what: str) -> None:
    if 200 <= status < 300:
        return
    if status in (401, 403):
        raise HubError("Token Hugging Face không đúng hoặc không có quyền ghi vào repo này.")
    raise HubError(f"Hugging Face trả lỗi {status} khi {what}.")


def _listing(item) -> Listing | None:
    if not isinstance(item, dict):
        return None
    try:
        values = {k: item[k] for k in ("id", "title", "exe", "version", "file", "size", "entries", "sha256",
                                       "updated")}
    except KeyError:
        return None
    ints = ("size", "entries")
    if any(not isinstance(values[k], int) or isinstance(values[k], bool) for k in ints) or \
            any(not isinstance(values[k], str) for k in values if k not in ints):
        return None
    return Listing(**values)


def fetch_index(repo: str, http: Http = urllib_http, token: str | None = None, revision: str = "main",
                strict: bool = False) -> list[Listing]:
    """The repo's subtitles; [] when the repo has none yet. strict (an upload rewriting the index): only a 404
    means "no index"; anything else unreadable stops, so other people's games are never dropped from it."""
    status, body = http("GET", _resolve(repo, "index.json", revision), _auth(token), None)
    if status == 404 or (status == 401 and not strict):  # no repo / no index yet (401: a missing repo, no token)
        return []
    _check(status, "đọc danh sách phụ đề")
    try:
        data = json.loads(body)
    except ValueError:
        raise HubError("Danh sách phụ đề trên Hugging Face bị hỏng.") from None
    items = data.get("subtitles") if isinstance(data, dict) else None
    return [x for x in map(_listing, items if isinstance(items, list) else []) if x is not None]


def download(listing: Listing, repo: str, http: Http = urllib_http) -> SubtitleFile:
    status, data = http("GET", _resolve(repo, listing.file), {}, None)
    if status == 404:
        raise HubError("File phụ đề không còn trên Hugging Face.")
    _check(status, "tải phụ đề")
    if len(data) > MAX_DOWNLOAD or hashlib.sha256(data).hexdigest() != listing.sha256:
        raise HubError("File tải về bị hỏng (sai mã kiểm tra). Thử tải lại.")
    try:
        text = gzip.decompress(data).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError):
        raise HubError("File tải về bị hỏng (không giải nén được).") from None
    return parse(text)


def pack(f: SubtitleFile) -> bytes:
    return gzip.compress(dumps(f).encode("utf-8"), mtime=0)


def _post_json(http: Http, url: str, token: str, payload: dict, headers: dict | None = None) -> tuple[int, bytes]:
    return http("POST", url, {**_auth(token), "Content-Type": "application/json", **(headers or {})},
                json.dumps(payload).encode())


def _create_repo(http: Http, repo: str, token: str) -> None:
    org, _, name = repo.rpartition("/")
    status, _ = _post_json(http, f"{HF}/api/repos/create", token,
                           {"name": name, "organization": org or None, "type": "dataset", "visibility": "public"})
    if status != 409:  # 409: it exists already
        _check(status, "tạo repo")


def _upload_modes(http: Http, repo: str, token: str, files: dict[str, bytes]) -> dict[str, str]:
    url = f"{HF}/api/datasets/{repo}/preupload/main"
    payload = {"files": [{"path": path, "size": len(data), "sample": base64.b64encode(data[:512]).decode("ascii")}
                         for path, data in files.items()]}
    status, body = _post_json(http, url, token, payload)
    if status == 404:  # the first upload: make the repo
        _create_repo(http, repo, token)
        status, body = _post_json(http, url, token, payload)
    _check(status, "chuẩn bị tải lên")
    try:
        return {f["path"]: f["uploadMode"] for f in json.loads(body)["files"]}
    except (ValueError, KeyError, TypeError):
        raise HubError("Hugging Face trả lời không đúng định dạng.") from None


def _upload_lfs(http: Http, repo: str, token: str, data: bytes, sha: str) -> None:
    status, body = _post_json(http, f"{HF}/datasets/{repo}.git/info/lfs/objects/batch", token, {
        "operation": "upload", "transfers": ["basic"], "objects": [{"oid": sha, "size": len(data)}],
        "hash_algo": "sha256", "ref": {"name": "main"}}, LFS_HEADERS)
    _check(status, "tải file lên")
    try:
        obj = json.loads(body)["objects"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        raise HubError("Hugging Face trả lời không đúng định dạng.") from None
    if "error" in obj:
        raise HubError(f"Hugging Face từ chối file: {obj['error'].get('message', '')}".strip())
    actions = obj.get("actions") or {}
    if "upload" in actions:  # absent: the same file is there already
        up = actions["upload"]
        status, _ = http("PUT", up["href"], {k: str(v) for k, v in (up.get("header") or {}).items()}, data)
        _check(status, "tải file lên")
    if "verify" in actions:
        status, _ = _post_json(http, actions["verify"]["href"], token, {"oid": sha, "size": len(data)})
        _check(status, "kiểm tra file đã tải lên")


def _head_or_create(http: Http, repo: str, token: str) -> str | None:
    """The commit main is at, or None when the repo did not exist and was made (public dataset)."""
    status, body = http("GET", f"{HF}/api/datasets/{repo}/revision/main", _auth(token), None)
    if status == 401:  # a missing repo may answer 401 too: it is missing if the token itself works
        whoami, _ = http("GET", f"{HF}/api/whoami-v2", _auth(token), None)
        _check(whoami, "kiểm tra token")
    if status in (401, 404):
        _create_repo(http, repo, token)
        return None
    _check(status, "đọc repo")
    try:
        return json.loads(body)["sha"]
    except (ValueError, KeyError, TypeError):
        raise HubError("Hugging Face trả lời không đúng định dạng.") from None


def ensure_repo(repo: str, token: str, http: Http = urllib_http) -> bool:
    """Make the subtitles repo if it is missing (CI: .github/workflows/subtitles-repo.yml); True when it was made."""
    if not token:
        raise HubError("Chưa có token ghi Hugging Face.")
    return _head_or_create(http, repo, token) is None


def upload(f: SubtitleFile, repo: str, token: str, http: Http = urllib_http, today: str | None = None) -> Listing:
    """Put the file in the repo and list it in index.json (replacing the same game version), in one commit."""
    if not token:
        raise HubError("Chưa có token ghi Hugging Face.")
    data = pack(f)
    if len(data) > MAX_UPLOAD:
        raise HubError(f"File phụ đề quá lớn ({size_text(len(data))} sau khi nén, tối đa {size_text(MAX_UPLOAD)}).")
    lid = listing_id(f.exe, f.title, f.version)
    listing = Listing(lid, f.title or f.exe, f.exe, f.version, f"files/{lid}.json.gz", len(data), len(f.entries),
                      hashlib.sha256(data).hexdigest(), today or date.today().isoformat())
    # the index of the current commit, and that commit as the parent: an upload by someone else in between makes
    # this commit fail instead of silently dropping their game from the index
    parent = _head_or_create(http, repo, token)
    current = fetch_index(repo, http, token, parent, strict=True) if parent else []
    listings = [x for x in current if x.id != lid] + [listing]
    listings.sort(key=lambda x: (x.title.lower(), x.version, x.id))
    index = json.dumps({"version": 1, "subtitles": [asdict(x) for x in listings]}, ensure_ascii=False,
                       indent=1).encode("utf-8")
    files = {listing.file: data, "index.json": index}
    modes = _upload_modes(http, repo, token, files)
    header = {"summary": f"Phụ đề: {listing.title} {f.version}".strip(), "description": ""}
    if parent:
        header["parentCommit"] = parent
    lines = [{"key": "header", "value": header}]
    for path, content in files.items():
        if modes.get(path) == "lfs":
            sha = hashlib.sha256(content).hexdigest()
            _upload_lfs(http, repo, token, content, sha)
            lines.append({"key": "lfsFile", "value": {"path": path, "algo": "sha256", "oid": sha,
                                                      "size": len(content)}})
        else:
            lines.append({"key": "file", "value": {"content": base64.b64encode(content).decode("ascii"),
                                                   "path": path, "encoding": "base64"}})
    body = b"".join(json.dumps(line, ensure_ascii=False).encode("utf-8") + b"\n" for line in lines)
    status, _ = http("POST", f"{HF}/api/datasets/{repo}/commit/main",
                     {**_auth(token), "Content-Type": "application/x-ndjson"}, body)
    if status in (409, 412):
        raise HubError("Có người vừa tải phụ đề lên cùng lúc. Hãy thử lại.")
    _check(status, "lưu lên repo")
    return listing


__all__ = ["DEFAULT_REPO", "HubError", "Listing", "SubtitleError", "download", "ensure_repo", "fetch_index",
           "listing_id", "pack", "size_text", "upload", "urllib_http"]


def main(argv: list[str] | None = None) -> int:
    """python -m app.subtitles.hub ensure-repo [REPO]: make the repo if missing (token: HF_TOKEN)."""
    import argparse
    import os
    import sys

    parser = argparse.ArgumentParser(prog="python -m app.subtitles.hub")
    commands = parser.add_subparsers(dest="command", required=True)
    ensure = commands.add_parser("ensure-repo", help="create the subtitles dataset repo if it does not exist")
    ensure.add_argument("repo", nargs="?", default=DEFAULT_REPO)
    args = parser.parse_args(argv)
    try:
        created = ensure_repo(args.repo, os.environ.get("HF_TOKEN", ""))
    except HubError as e:
        print(f"{args.repo}: {e}", file=sys.stderr)
        return 1
    print(f"{args.repo}: {'created (public dataset)' if created else 'exists'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
