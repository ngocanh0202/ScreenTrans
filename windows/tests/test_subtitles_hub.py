"""Sharing subtitles on Hugging Face: the index, download (checked) and upload (one commit)."""
import base64
import gzip
import hashlib
import json

import pytest

from app.subtitles import Entry, SubtitleFile
from app.subtitles.hub import HubError, Listing, download, fetch_index, listing_id, size_text, upload

REPO = "someone/screentrans-subtitles"
HF = "https://huggingface.co"
FILE = SubtitleFile("Reverse: 1999", "reverse1999.exe", "2.3.0", [Entry("Hello there.", "Xin chào.")])


class FakeHttp:
    """Answers by (method, url); records every request."""

    def __init__(self, routes):
        self.routes = routes
        self.seen = []

    def __call__(self, method, url, headers, body):
        self.seen.append((method, url, dict(headers), body))
        answer = self.routes.get((method, url), (404, b"not found"))
        return answer(body) if callable(answer) else answer


def _index(*items):
    return json.dumps({"version": 1, "subtitles": list(items)}).encode()


OTHER = {"id": "other.exe/1.0", "title": "Other", "exe": "other.exe", "version": "1.0",
         "file": "files/other.exe/1.0.json.gz", "size": 2048, "entries": 12, "sha256": "ab", "updated": "2026-12-01"}
INDEX_URL = f"{HF}/datasets/{REPO}/resolve/main/index.json"


def test_the_index_lists_games_and_skips_broken_items():
    http = FakeHttp({("GET", INDEX_URL): (200, _index(OTHER, {"id": 3}, "x"))})
    assert fetch_index(REPO, http) == [Listing("other.exe/1.0", "Other", "other.exe", "1.0",
                                               "files/other.exe/1.0.json.gz", 2048, 12, "ab", "2026-12-01")]
    assert fetch_index(REPO, FakeHttp({})) == []  # a repo without an index yet


def test_download_checks_the_file():
    data = gzip.compress(json.dumps({"format": "screentrans-subtitles", "version": 1,
                                     "entries": [{"en": "Hi there.", "vi": "Chào."}]}).encode())
    listing = Listing("a.exe/1", "A", "a.exe", "1", "files/a.exe/1.json.gz", len(data), 1,
                      hashlib.sha256(data).hexdigest(), "2026-12-22")
    url = f"{HF}/datasets/{REPO}/resolve/main/files/a.exe/1.json.gz"
    assert download(listing, REPO, FakeHttp({("GET", url): (200, data)})).entries == [Entry("Hi there.", "Chào.")]
    with pytest.raises(HubError, match="hỏng"):
        download(listing, REPO, FakeHttp({("GET", url): (200, data + b"x")}))


def _upload_routes(gz_mode="lfs", preupload_status=200):
    def preupload(body):
        files = json.loads(body)["files"]
        return preupload_status, json.dumps({"files": [
            {"path": f["path"], "uploadMode": gz_mode if f["path"].endswith(".gz") else "regular",
             "shouldIgnore": False} for f in files]}).encode()

    def batch(body):
        obj = json.loads(body)["objects"][0]
        return 200, json.dumps({"objects": [{**obj, "actions": {
            "upload": {"href": "https://s3.example/put"},
            "verify": {"href": f"{HF}/datasets/{REPO}.git/info/lfs/objects/verify"}}}]}).encode()

    return {("GET", f"{HF}/api/datasets/{REPO}/revision/main"): (200, b'{"sha": "c0ffee"}'),
            ("GET", f"{HF}/datasets/{REPO}/resolve/c0ffee/index.json"):  # the index of that very commit
                (200, _index(OTHER, {**OTHER, "id": "reverse1999.exe/2.3.0", "title": "Old"})),
            ("POST", f"{HF}/api/datasets/{REPO}/preupload/main"): preupload,
            ("POST", f"{HF}/datasets/{REPO}.git/info/lfs/objects/batch"): batch,
            ("PUT", "https://s3.example/put"): (200, b""),
            ("POST", f"{HF}/datasets/{REPO}.git/info/lfs/objects/verify"): (200, b"{}"),
            ("POST", f"{HF}/api/datasets/{REPO}/commit/main"): (200, b'{"commitOid": "1"}')}


def _commit_lines(http):
    body = next(b for m, u, h, b in http.seen if u.endswith("/commit/main"))
    return [json.loads(line) for line in body.decode().splitlines()]


def test_upload_sends_the_file_and_the_new_index_in_one_commit():
    http = FakeHttp(_upload_routes())
    listing = upload(FILE, REPO, "hf_write", http, today="2026-12-22")
    assert (listing.id, listing.file, listing.entries) == ("reverse1999.exe/2.3.0",
                                                           "files/reverse1999.exe/2.3.0.json.gz", 1)
    put = next(b for m, u, h, b in http.seen if m == "PUT")
    assert hashlib.sha256(put).hexdigest() == listing.sha256 and len(put) == listing.size
    assert gzip.decompress(put).decode("utf-8").count("Xin chào.") == 1
    lines = _commit_lines(http)
    assert lines[0]["key"] == "header" and "Reverse: 1999" in lines[0]["value"]["summary"]
    assert lines[0]["value"]["parentCommit"] == "c0ffee"  # someone else's upload in between: refused, not lost
    assert {"key": "lfsFile", "value": {"path": listing.file, "algo": "sha256", "oid": listing.sha256,
                                        "size": listing.size}} in lines
    index = json.loads(base64.b64decode(next(l["value"]["content"] for l in lines
                                             if l["key"] == "file" and l["value"]["path"] == "index.json")))
    assert [s["id"] for s in index["subtitles"]] == ["other.exe/1.0", "reverse1999.exe/2.3.0"]  # replaced, kept
    assert index["subtitles"][1]["title"] == "Reverse: 1999" and index["subtitles"][1]["updated"] == "2026-12-22"
    hf = [h for m, u, h, b in http.seen if u.startswith(HF) and m == "POST"]
    assert all(h.get("Authorization") == "Bearer hf_write" for h in hf)
    assert "Authorization" not in next(h for m, u, h, b in http.seen if m == "PUT")  # not sent to the storage


def test_a_small_file_goes_in_the_commit_itself():
    http = FakeHttp(_upload_routes(gz_mode="regular"))
    listing = upload(FILE, REPO, "hf_write", http, today="2026-12-22")
    assert not any(m == "PUT" for m, *_ in http.seen)
    content = next(l["value"]["content"] for l in _commit_lines(http) if l["value"].get("path") == listing.file)
    assert hashlib.sha256(base64.b64decode(content)).hexdigest() == listing.sha256


def test_upload_creates_the_repo_the_first_time():
    routes = _upload_routes()
    calls = []

    def preupload(body, inner=routes[("POST", f"{HF}/api/datasets/{REPO}/preupload/main")]):
        calls.append(1)
        return (404, b"Repository not found") if len(calls) == 1 else inner(body)

    routes[("POST", f"{HF}/api/datasets/{REPO}/preupload/main")] = preupload
    routes[("POST", f"{HF}/api/repos/create")] = (200, b"{}")
    routes[("GET", f"{HF}/api/datasets/{REPO}/revision/main")] = (404, b"Repository not found")
    http = FakeHttp(routes)
    upload(FILE, REPO, "hf_write", http, today="2026-12-22")
    create = next(json.loads(b) for m, u, h, b in http.seen if u.endswith("/api/repos/create"))
    assert create == {"name": "screentrans-subtitles", "organization": "someone", "type": "dataset",
                      "visibility": "public"}
    assert any(u.endswith("/commit/main") for m, u, *_ in http.seen)


def test_a_wrong_token_stops_before_anything_is_written():
    http = FakeHttp(_upload_routes(preupload_status=401))
    with pytest.raises(HubError, match="[Tt]oken"):
        upload(FILE, REPO, "bad", http, today="2026-12-22")
    assert not any(u.endswith("/commit/main") or m == "PUT" for m, u, *_ in http.seen)
    with pytest.raises(HubError, match="[Tt]oken"):
        upload(FILE, REPO, "", FakeHttp({}))


def test_a_too_large_file_is_refused(monkeypatch):
    import app.subtitles.hub as hub

    monkeypatch.setattr(hub, "MAX_UPLOAD", 10)
    http = FakeHttp(_upload_routes())
    with pytest.raises(HubError, match="lớn"):
        upload(FILE, REPO, "hf_write", http)
    assert http.seen == []


def test_listing_ids_and_sizes():
    assert listing_id("Game.EXE", "Game", "1.0") == "game.exe/1.0"
    assert listing_id("", "Reverse: 1999", "") == "reverse-1999/latest"
    assert listing_id("", "", "v 2") == "game/v-2"
    assert size_text(512) == "1 KB" and size_text(350_000) == "342 KB" and size_text(1_300_000) == "1,2 MB"


def test_an_upload_racing_another_one_asks_to_try_again():
    routes = _upload_routes()
    routes[("POST", f"{HF}/api/datasets/{REPO}/commit/main")] = (412, b"parent commit is not the head")
    with pytest.raises(HubError, match="thử lại"):
        upload(FILE, REPO, "hf_write", FakeHttp(routes), today="2026-12-22")


def test_an_index_that_cannot_be_read_stops_the_upload():
    routes = _upload_routes()
    routes[("GET", f"{HF}/datasets/{REPO}/resolve/c0ffee/index.json")] = (401, b"")  # not "no index": others' games
    http = FakeHttp(routes)
    with pytest.raises(HubError):
        upload(FILE, REPO, "hf_write", http, today="2026-12-22")
    assert not any(u.endswith("/commit/main") for m, u, *_ in http.seen)


def test_a_missing_repo_answering_401_is_created_when_the_token_works():
    routes = _upload_routes()
    routes[("GET", f"{HF}/api/datasets/{REPO}/revision/main")] = (401, b"")
    routes[("GET", f"{HF}/api/whoami-v2")] = (200, b'{"name": "someone"}')
    routes[("POST", f"{HF}/api/repos/create")] = (200, b"{}")
    http = FakeHttp(routes)
    upload(FILE, REPO, "hf_write", http, today="2026-12-22")
    assert any(u.endswith("/api/repos/create") for m, u, *_ in http.seen)
    assert "parentCommit" not in _commit_lines(http)[0]["value"]
    routes[("GET", f"{HF}/api/whoami-v2")] = (401, b"")  # the token itself is wrong
    http = FakeHttp(routes)
    with pytest.raises(HubError, match="[Tt]oken"):
        upload(FILE, REPO, "bad", http, today="2026-12-22")
    assert not any(u.endswith("/commit/main") or u.endswith("/api/repos/create") for m, u, *_ in http.seen)


def test_ensure_repo_creates_the_repo_only_when_it_is_missing():
    from app.subtitles.hub import ensure_repo

    revision = ("GET", f"{HF}/api/datasets/{REPO}/revision/main")
    create = ("POST", f"{HF}/api/repos/create")
    http = FakeHttp({revision: (200, b'{"sha": "c0ffee"}')})
    assert ensure_repo(REPO, "hf_write", http) is False
    assert not any(u.endswith("/api/repos/create") for m, u, *_ in http.seen)
    http = FakeHttp({create: (200, b"{}")})  # revision: 404
    assert ensure_repo(REPO, "hf_write", http) is True
    assert next(json.loads(b) for m, u, h, b in http.seen if u.endswith("/api/repos/create")) == {
        "name": "screentrans-subtitles", "organization": "someone", "type": "dataset", "visibility": "public"}
    http = FakeHttp({revision: (401, b""), ("GET", f"{HF}/api/whoami-v2"): (200, b"{}"), create: (200, b"{}")})
    assert ensure_repo(REPO, "hf_write", http) is True  # a missing repo may answer 401
    with pytest.raises(HubError, match="[Tt]oken"):
        ensure_repo(REPO, "bad", FakeHttp({revision: (401, b"")}))  # whoami: 404 -> the token is wrong
    with pytest.raises(HubError, match="[Tt]oken"):
        ensure_repo(REPO, "", FakeHttp({}))


def test_the_command_line_checks_the_default_repo(monkeypatch, capsys):
    from app.subtitles import hub

    seen = []
    monkeypatch.setattr(hub, "ensure_repo", lambda repo, token: seen.append((repo, token)) or True)
    monkeypatch.setenv("HF_TOKEN", "hf_ci")
    assert hub.main(["ensure-repo"]) == 0
    assert seen == [(hub.DEFAULT_REPO, "hf_ci")] and "created" in capsys.readouterr().out
    monkeypatch.setattr(hub, "ensure_repo", lambda repo, token: (_ for _ in ()).throw(HubError("Token sai.")))
    assert hub.main(["ensure-repo", "me/subs"]) == 1
    assert "Token sai." in capsys.readouterr().err
