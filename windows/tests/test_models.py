import functools
import hashlib
import http.server
import json
import threading

import pytest

from app.models import ModelDownloadError, ensure_model
from app.translate.base import ModelNotFound


class _CountingHandler(http.server.SimpleHTTPRequestHandler):
    requests: list[str] = []

    def do_GET(self):
        type(self).requests.append(self.path)
        super().do_GET()

    def log_message(self, *args):
        pass


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "srv"
    root.mkdir()
    _CountingHandler.requests = []
    handler = functools.partial(_CountingHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield root, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _publish(root, base, files: dict[str, bytes], sha_override: dict[str, str] | None = None):
    entries = []
    for path, content in files.items():
        dest = root / "m" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        sha = (sha_override or {}).get(path) or hashlib.sha256(content).hexdigest()
        entries.append({"path": path, "url": f"{base}/m/{path}", "sha256": sha, "size": len(content)})
    manifest = {"version": 1, "models": [{
        "id": "tiny", "platform": "windows", "format": "ct2", "version": "1", "license": "apache-2.0", "files": entries}]}
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return f"{base}/manifest.json"


FILES = {"model.bin": b"weights" * 100, "sub/vocab.json": b'{"a": 1}'}


def test_downloads_all_files(server, tmp_path):
    root, base = server
    url = _publish(root, base, FILES)
    model_dir = ensure_model("tiny", url, tmp_path / "data")
    assert model_dir == tmp_path / "data" / "models" / "tiny" / "1"
    assert (model_dir / "model.bin").read_bytes() == FILES["model.bin"]
    assert (model_dir / "sub" / "vocab.json").read_bytes() == FILES["sub/vocab.json"]


def test_second_call_does_not_download_again(server, tmp_path):
    root, base = server
    url = _publish(root, base, FILES)
    ensure_model("tiny", url, tmp_path / "data")
    _CountingHandler.requests = []
    ensure_model("tiny", url, tmp_path / "data")
    assert _CountingHandler.requests == ["/manifest.json"]


def test_sha_mismatch_leaves_no_file(server, tmp_path):
    root, base = server
    url = _publish(root, base, FILES, sha_override={"model.bin": "0" * 64})
    with pytest.raises(ModelDownloadError, match="model.bin"):
        ensure_model("tiny", url, tmp_path / "data")
    leftovers = [p.name for p in (tmp_path / "data").rglob("*") if p.is_file()]
    assert not any(n == "model.bin" or n.endswith(".part") for n in leftovers)


def test_unknown_model_id(server, tmp_path):
    root, base = server
    url = _publish(root, base, FILES)
    with pytest.raises(ModelNotFound):
        ensure_model("nope", url, tmp_path / "data")


def test_network_error_mentions_model_dir(tmp_path):
    with pytest.raises(ModelDownloadError, match="--model-dir"):
        ensure_model("tiny", "http://127.0.0.1:1/manifest.json", tmp_path / "data")


def test_progress_callback(server, tmp_path):
    root, base = server
    url = _publish(root, base, FILES)
    seen = []
    ensure_model("tiny", url, tmp_path / "data", progress=lambda done, total: seen.append((done, total)))
    total = sum(len(v) for v in FILES.values())
    assert seen and seen[-1] == (total, total)


class _TruncatingHandler(_CountingHandler):
    def do_GET(self):
        type(self).requests.append(self.path)
        if self.path.endswith("model.bin"):
            self.send_response(200)
            self.send_header("Content-Length", "100000")
            self.end_headers()
            self.wfile.write(b"x" * 10)
            self.wfile.flush()
            self.close_connection = True
            return
        http.server.SimpleHTTPRequestHandler.do_GET(self)


def test_connection_dropped_mid_file(tmp_path):
    root = tmp_path / "srv"
    root.mkdir()
    handler = functools.partial(_TruncatingHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = _publish(root, f"http://127.0.0.1:{httpd.server_address[1]}", FILES)
        with pytest.raises(ModelDownloadError, match="model.bin"):
            ensure_model("tiny", url, tmp_path / "data")
        assert not [p for p in (tmp_path / "data").rglob("*.part")]
    finally:
        httpd.shutdown()


def test_offline_uses_previously_downloaded_model(server, tmp_path):
    root, base = server
    first = ensure_model("tiny", _publish(root, base, FILES), tmp_path / "data")
    assert ensure_model("tiny", "http://127.0.0.1:1/manifest.json", tmp_path / "data") == first


def test_offline_ignores_incomplete_download(tmp_path):
    partial = tmp_path / "data" / "models" / "tiny" / "1"
    partial.mkdir(parents=True)
    (partial / "model.bin").write_bytes(b"half")
    with pytest.raises(ModelDownloadError):
        ensure_model("tiny", "http://127.0.0.1:1/manifest.json", tmp_path / "data")


def test_a_new_version_replaces_the_old_one_on_disk(server, tmp_path):
    root, base = server
    first = ensure_model("tiny", _publish(root, base, FILES), tmp_path / "data")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["models"][0]["version"] = "2"
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    second = ensure_model("tiny", f"{base}/manifest.json", tmp_path / "data")
    assert second.name == "2" and (second / "model.bin").is_file() and not first.exists()


def test_a_model_only_on_disk_is_used_although_the_manifest_lacks_it(server, tmp_path):
    from app.models import import_folder

    root, base = server
    url = _publish(root, base, FILES)
    src = tmp_path / "my-export"
    src.mkdir()
    (src / "model.bin").write_bytes(b"w")
    local = import_folder(src, tmp_path / "data", "my-private")
    assert (local / "model.bin").read_bytes() == b"w"
    assert ensure_model("my-private", url, tmp_path / "data") == local


def test_installed_lists_complete_versions_and_delete_removes_them(server, tmp_path):
    from app.models import delete_model, installed

    root, base = server
    ensure_model("tiny", _publish(root, base, FILES), tmp_path / "data")
    (tmp_path / "data" / "models" / "half" / "1").mkdir(parents=True)  # never completed
    assert installed(tmp_path / "data") == {"tiny": ["1"]}
    delete_model(tmp_path / "data", "tiny")
    assert installed(tmp_path / "data") == {} and not (tmp_path / "data" / "models" / "tiny").exists()


def test_import_folder_refuses_a_folder_that_is_not_a_model(tmp_path):
    from app.models import import_folder

    (tmp_path / "empty").mkdir()
    with pytest.raises(ModelDownloadError, match="model.bin"):
        import_folder(tmp_path / "empty", tmp_path / "data", "x")


def test_fetch_manifest_lists_this_platform(server, tmp_path):
    from app.models import fetch_manifest

    root, base = server
    url = _publish(root, base, FILES)
    assert [m["id"] for m in fetch_manifest(url)] == ["tiny"]
    assert fetch_manifest(url, platform="android") == []


# ---- private model list: the token goes to huggingface.co only -------------------------------------------------
class _Hops:
    """A fake opener: url -> ("redirect", location) | ("ok", body); records (url, Authorization) per request."""

    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def __call__(self, req, timeout=None):
        import email.message
        import io
        import urllib.error

        self.seen.append((req.full_url, req.get_header("Authorization")))
        kind, value = self.routes[req.full_url]
        if kind == "redirect":
            headers = email.message.Message()
            headers["Location"] = value
            raise urllib.error.HTTPError(req.full_url, 302, "Found", headers, io.BytesIO(b""))
        return io.BytesIO(value)


HF = "https://huggingface.co/me/screentrans-models-private/resolve/main/"


def test_token_sent_to_huggingface_only():
    from app.models import open_url

    hops = _Hops({HF + "manifest.json": ("ok", b"{}"), "https://example.com/x": ("ok", b"x")})
    assert open_url(HF + "manifest.json", token="hf_secret", opener=hops).read() == b"{}"
    open_url("https://example.com/x", token="hf_secret", opener=hops)
    assert hops.seen == [(HF + "manifest.json", "Bearer hf_secret"), ("https://example.com/x", None)]


def test_token_not_sent_after_redirect():
    from app.models import open_url

    cdn = "https://cas-bridge.xethub.hf.co/file?sig=1"
    hops = _Hops({HF + "m/model.bin": ("redirect", cdn), cdn: ("ok", b"weights")})
    assert open_url(HF + "m/model.bin", token="hf_secret", opener=hops).read() == b"weights"
    assert hops.seen == [(HF + "m/model.bin", "Bearer hf_secret"), (cdn, None)]


def test_relative_redirect_on_huggingface_keeps_the_token():
    from app.models import open_url

    hops = _Hops({HF + "a": ("redirect", "/me/screentrans-models-private/resolve/main/b"), HF + "b": ("ok", b"b")})
    assert open_url(HF + "a", token="t", opener=hops).read() == b"b"
    assert hops.seen[-1] == (HF + "b", "Bearer t")


def test_too_many_redirects():
    from app.models import ModelDownloadError, open_url

    hops = _Hops({HF + str(i): ("redirect", HF + str(i + 1)) for i in range(10)})
    with pytest.raises(ModelDownloadError, match="redirect"):
        open_url(HF + "0", token="t", opener=hops)


def test_http_refused_with_token():
    from app.models import ModelDownloadError, open_url

    with pytest.raises(ModelDownloadError, match="https"):
        open_url("http://huggingface.co/x", token="t", opener=_Hops({}))


def test_public_download_never_sends_token(server, tmp_path, monkeypatch):
    """ensure_model for a public model (no token argument) sends no Authorization header at all."""
    import urllib.request

    root, base = server
    url = _publish(root, base, FILES)
    sent = []
    real = urllib.request.OpenerDirector.open

    def spy(self, req, *a, **kw):
        sent.append(req.get_header("Authorization") if isinstance(req, urllib.request.Request) else None)
        return real(self, req, *a, **kw)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", spy)
    ensure_model("tiny", url, tmp_path / "data")
    assert sent and all(h is None for h in sent)


def test_private_manifest_url():
    from app.models import private_manifest_url

    assert private_manifest_url(" me/screentrans-models-private ") == HF + "manifest.json"


def test_redirect_response_is_closed_before_following():
    import email.message
    import io
    import urllib.error

    from app.models import open_url

    bodies = []

    def opener(req, timeout=None):
        if req.full_url.endswith("/a"):
            headers = email.message.Message()
            headers["Location"] = HF + "b"
            fp = io.BytesIO(b"")
            bodies.append(fp)
            raise urllib.error.HTTPError(req.full_url, 302, "Found", headers, fp)
        return io.BytesIO(b"ok")

    assert open_url(HF + "a", token="t", opener=opener).read() == b"ok"
    assert bodies and bodies[0].closed  # the socket of the redirect is released at once
