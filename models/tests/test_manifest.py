import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

from models.manifest import build_manifest

SCHEMA = Path(__file__).parents[2] / "shared" / "schemas" / "model-manifest.schema.json"


def _export(tmp_path, name, meta, files):
    d = tmp_path / name
    for path, content in files.items():
        (d / path).parent.mkdir(parents=True, exist_ok=True)
        (d / path).write_bytes(content)
    (d / "screentrans_model.json").write_text(json.dumps(meta), encoding="utf-8")
    return d


def test_build_manifest(tmp_path):
    ct2 = _export(tmp_path, "vinai-ct2", {"id": "vinai-en2vi", "format": "ct2"}, {"model.bin": b"abc"})
    onnx = _export(tmp_path, "opus-onnx", {"id": "opus-mt-en-vi", "format": "onnx"}, {"x/enc.onnx": b"zz"})
    m = build_manifest([ct2, onnx], "https://hf.example/r/resolve/main", "3",
                       {"vinai-en2vi": "agpl-3.0", "opus-mt-en-vi": "apache-2.0"})
    jsonschema.validate(m, json.loads(SCHEMA.read_text(encoding="utf-8")))
    vinai = next(x for x in m["models"] if x["id"] == "vinai-en2vi")
    assert (vinai["platform"], vinai["format"], vinai["version"], vinai["license"]) == ("windows", "ct2", "3", "agpl-3.0")
    f = next(x for x in vinai["files"] if x["path"] == "model.bin")
    assert f == {"path": "model.bin", "url": "https://hf.example/r/resolve/main/vinai-en2vi/ct2/3/model.bin",
                 "sha256": hashlib.sha256(b"abc").hexdigest(), "size": 3}
    opus = next(x for x in m["models"] if x["id"] == "opus-mt-en-vi")
    assert opus["platform"] == "android"
    assert any(x["path"] == "x/enc.onnx" for x in opus["files"])


def test_github_release_asset_urls(tmp_path):
    from models.manifest import github_asset_name, github_asset_url

    ct2 = _export(tmp_path, "vinai-ct2", {"id": "vinai-en2vi", "format": "ct2"},
                  {"model.bin": b"abc", "sub/vocab.json": b"{}"})
    onnx = _export(tmp_path, "opus-onnx", {"id": "opus-mt-en-vi", "format": "onnx"}, {"sub/vocab.json": b"{}"})
    m = build_manifest([ct2, onnx], "", "3", {"vinai-en2vi": "agpl-3.0", "opus-mt-en-vi": "apache-2.0"},
                       asset_url=github_asset_url("ngocanh0202/ScreenTrans"))
    jsonschema.validate(m, json.loads(SCHEMA.read_text(encoding="utf-8")))
    vinai = next(x for x in m["models"] if x["id"] == "vinai-en2vi")
    vocab = next(f for f in vinai["files"] if f["path"] == "sub/vocab.json")
    assert vocab["url"] == ("https://github.com/ngocanh0202/ScreenTrans/releases/download/models-v3/"
                            "vinai-en2vi__ct2__sub__vocab.json")
    urls = [f["url"] for x in m["models"] for f in x["files"]]
    assert len(urls) == len(set(urls))
    assert github_asset_name("opus-mt-en-vi", "onnx", "sub/vocab.json") == "opus-mt-en-vi__onnx__sub__vocab.json"


def test_default_manifest_url_points_to_hugging_face():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[2] / "windows"))
    from app.config import load_config

    url = load_config(None).models.manifest_url
    assert url == "https://huggingface.co/anhbui02/screentrans-models/resolve/main/manifest.json"
    assert load_config(Path(__file__).parents[2] / "windows" / "config.yaml").models.manifest_url == url


def test_an_old_config_with_the_github_url_moves_to_hugging_face(tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).parents[2] / "windows"))
    from app.config import OLD_MANIFEST_URL, load_config

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f'models:\n  manifest_url: "{OLD_MANIFEST_URL}"\n', encoding="utf-8")
    assert "huggingface.co/anhbui02/screentrans-models" in load_config(cfg).models.manifest_url


def test_merge_keeps_other_models_and_replaces_the_same_id_and_platform():
    from models.manifest import merge_manifest

    old = {"version": 1, "models": [{"id": "opus-mt-en-vi", "platform": "windows", "version": "1"},
                                    {"id": "opus-mt-en-vi", "platform": "android", "version": "1"},
                                    {"id": "screentrans-en-vi", "platform": "windows", "version": "a"}]}
    new = {"version": 1, "models": [{"id": "screentrans-en-vi", "platform": "windows", "version": "b"}]}
    got = merge_manifest(old, new)
    assert [(m["id"], m["platform"], m["version"]) for m in got["models"]] == [
        ("opus-mt-en-vi", "windows", "1"), ("opus-mt-en-vi", "android", "1"), ("screentrans-en-vi", "windows", "b")]
    assert merge_manifest(None, new) == new


def test_labels_and_upload(tmp_path):
    from models.manifest import build_manifest, upload

    d = _export(tmp_path, "st-ct2", {"id": "screentrans-en-vi", "format": "ct2"}, {"model.bin": b"x"})
    m = build_manifest([d], "https://huggingface.co/anhbui02/screentrans-models/resolve/main", "2026-11-25",
                       {"screentrans-en-vi": "apache-2.0"})
    jsonschema.validate(m, json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert m["models"][0]["label"].startswith("ScreenTrans")
    calls = []

    class Api:
        def create_repo(self, repo, **kw):
            calls.append(("create", repo, kw.get("exist_ok")))

        def upload_folder(self, **kw):
            calls.append(("upload", kw["repo_id"], kw["folder_path"]))

    upload(tmp_path, "anhbui02/screentrans-models", Api())
    assert calls == [("create", "anhbui02/screentrans-models", True),
                     ("upload", "anhbui02/screentrans-models", str(tmp_path))]


def test_main_with_merge_stages_new_exports_under_their_own_model_id(tmp_path, monkeypatch):
    """A kept manifest entry must not steal the directory of the export being published."""
    import sys

    from models import manifest as mm

    out = tmp_path / "out"
    out.mkdir()
    _export(out, "opus-ct2", {"id": "opus-mt-en-vi", "format": "ct2"}, {"model.bin": b"opus"})
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 1, "models": [{
        "id": "screentrans-en-vi", "platform": "windows", "format": "ct2", "version": "old",
        "license": "apache-2.0",
        "files": [{"path": "model.bin", "url": "https://hf.example/old/model.bin",
                   "sha256": hashlib.sha256(b"old").hexdigest(), "size": 3}],
    }]}), encoding="utf-8")
    stage = tmp_path / "stage"
    monkeypatch.setattr(mm, "OUT", out)
    monkeypatch.setattr(sys, "argv", [
        "models.manifest", "--version", "7", "--stage", str(stage),
        "--base-url", "https://hf.example/resolve/main", "--merge-from", str(old),
    ])

    mm.main()

    assert (stage / "opus-mt-en-vi" / "ct2" / "7" / "model.bin").read_bytes() == b"opus"
    assert not (stage / "screentrans-en-vi").exists()
    published = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
    assert [(m["id"], m["version"]) for m in published["models"]] == [
        ("screentrans-en-vi", "old"), ("opus-mt-en-vi", "7")]


def test_remove_entries_drops_the_model_on_every_platform():
    from models.manifest import remove_entries

    old = {"version": 1, "models": [{"id": "vinai-en2vi", "platform": "windows", "version": "1"},
                                    {"id": "vinai-en2vi", "platform": "android", "version": "1"},
                                    {"id": "opus-mt-en-vi", "platform": "windows", "version": "1"}]}
    got = remove_entries(old, {"vinai-en2vi"})
    assert [(m["id"], m["platform"]) for m in got["models"]] == [("opus-mt-en-vi", "windows")]
    assert remove_entries(None, {"vinai-en2vi"}) == {"version": 1, "models": []}


def test_main_remove_requires_a_merge_source(tmp_path, monkeypatch):
    """Removing from an unreadable/empty base would publish a catalog missing every other model."""
    import sys

    from models import manifest as mm

    out = tmp_path / "out"
    out.mkdir()
    _export(out, "opus-ct2", {"id": "opus-mt-en-vi", "format": "ct2"}, {"model.bin": b"opus"})
    stage = tmp_path / "stage"
    monkeypatch.setattr(mm, "OUT", out)
    monkeypatch.setattr(sys, "argv", [
        "models.manifest", "--version", "7", "--stage", str(stage),
        "--base-url", "https://hf.example/resolve/main", "--remove", "vinai-en2vi",
    ])

    with pytest.raises(SystemExit) as exc:
        mm.main()

    assert "--remove" in str(exc.value) and "--merge-from" in str(exc.value)
    assert not stage.exists()


def test_main_remove_drops_entries_from_the_published_manifest(tmp_path, monkeypatch):
    import sys

    from models import manifest as mm

    out = tmp_path / "out"
    out.mkdir()
    _export(out, "opus-ct2", {"id": "opus-mt-en-vi", "format": "ct2"}, {"model.bin": b"opus"})
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 1, "models": [
        {"id": "vinai-en2vi", "platform": "windows", "format": "ct2", "version": "old", "files": []},
        {"id": "screentrans-en-vi", "platform": "windows", "format": "ct2", "version": "old", "files": []},
    ]}), encoding="utf-8")
    stage = tmp_path / "stage"
    monkeypatch.setattr(mm, "OUT", out)
    monkeypatch.setattr(sys, "argv", [
        "models.manifest", "--version", "7", "--stage", str(stage),
        "--base-url", "https://hf.example/resolve/main", "--merge-from", str(old),
        "--remove", "vinai-en2vi",
    ])

    mm.main()

    published = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
    assert [(m["id"], m["version"]) for m in published["models"]] == [
        ("screentrans-en-vi", "old"), ("opus-mt-en-vi", "7")]
    assert not (stage / "vinai-en2vi").exists()


@pytest.mark.parametrize("contents", [None, "{broken", '{"models": {}}'])
def test_main_refuses_to_publish_without_a_valid_merge_source(tmp_path, monkeypatch, contents):
    """An unreadable merge source must never turn into an empty catalog and be uploaded."""
    import sys

    from models import manifest as mm

    out = tmp_path / "out"
    out.mkdir()
    _export(out, "opus-ct2", {"id": "opus-mt-en-vi", "format": "ct2"}, {"model.bin": b"opus"})
    old = tmp_path / "old.json"
    if contents is not None:
        old.write_text(contents, encoding="utf-8")
    stage = tmp_path / "stage"
    uploads = []
    monkeypatch.setattr(mm, "OUT", out)
    monkeypatch.setattr(mm, "upload", lambda *args: uploads.append(args))
    monkeypatch.setattr(sys, "argv", [
        "models.manifest", "--version", "7", "--stage", str(stage),
        "--base-url", "https://hf.example/resolve/main", "--merge-from", str(old),
        "--upload", "anhbui02/screentrans-models", "--yes",
    ])

    with pytest.raises(SystemExit) as exc:
        mm.main()

    assert "refusing to publish" in str(exc.value)
    assert uploads == []
    assert not stage.exists()


# ---- private model list (docs/superpowers/specs/2026-11-25-private-model-list-design.md) -------------------------
def test_license_and_label_options(tmp_path, monkeypatch):
    import sys

    from models import manifest as mm

    out = tmp_path / "out"
    out.mkdir()
    _export(out, "game-ct2", {"id": "screentrans-reverse1999-v2-3", "format": "ct2"}, {"model.bin": b"g"})
    stage = tmp_path / "stage"
    monkeypatch.setattr(mm, "OUT", out)
    monkeypatch.setattr(sys, "argv", ["models.manifest", "--version", "7", "--stage", str(stage),
                                      "--base-url", "https://hf.example/resolve/main",
                                      "--license", "screentrans-reverse1999-v2-3=private",
                                      "--label", "screentrans-reverse1999-v2-3=Reverse1999 v2.3 (riêng tư)"])
    mm.main()
    entry = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))["models"][0]
    assert (entry["license"], entry["label"]) == ("private", "Reverse1999 v2.3 (riêng tư)")


def test_unknown_license_refused(tmp_path):
    d = _export(tmp_path, "x-ct2", {"id": "screentrans-games", "format": "ct2"}, {"model.bin": b"x"})
    with pytest.raises(SystemExit, match="--license screentrans-games="):
        build_manifest([d], "https://hf.example", "1", {})


class RepositoryNotFoundError(Exception):  # same name as huggingface_hub's
    pass


class _Api:
    def __init__(self, existing_private=None):
        self.calls = []
        self.existing_private = existing_private  # None: the repo does not exist yet

    def repo_info(self, repo, **kw):
        if self.existing_private is None:
            raise RepositoryNotFoundError(repo)
        return type("Info", (), {"private": self.existing_private})()

    def create_repo(self, repo, **kw):
        self.calls.append(("create", repo, kw.get("private", False), kw.get("exist_ok")))
        if self.existing_private is None:
            self.existing_private = kw.get("private", False)

    def upload_folder(self, **kw):
        self.calls.append(("upload", kw["repo_id"]))


def test_private_upload_creates_private_repo(tmp_path):
    from models.manifest import upload

    api = _Api()
    upload(tmp_path, "me/screentrans-models-private", api, private=True)
    assert api.calls == [("create", "me/screentrans-models-private", True, True),
                         ("upload", "me/screentrans-models-private")]
    api = _Api(existing_private=True)
    upload(tmp_path, "me/screentrans-models-private", api, private=True)
    assert api.calls[-1] == ("upload", "me/screentrans-models-private")


def test_private_upload_refuses_public_repo(tmp_path):
    from models.manifest import upload

    api = _Api(existing_private=False)
    with pytest.raises(SystemExit, match="public"):
        upload(tmp_path, "me/screentrans-models", api, private=True)
    assert not any(c[0] == "upload" for c in api.calls)


def test_a_transient_error_never_skips_the_public_repo_check(tmp_path):
    """Only "repository not found" means the repo is new; a timeout / 5xx must stop the upload."""
    from models.manifest import upload

    class Flaky(_Api):
        def repo_info(self, repo, **kw):
            raise TimeoutError("read timed out")

    api = Flaky()
    with pytest.raises(TimeoutError):
        upload(tmp_path, "me/screentrans-models", api, private=True)
    assert api.calls == []


def test_the_repo_must_be_private_after_creation(tmp_path):
    """create_repo(private=True, exist_ok=True) does not make an existing public repo private: check again."""
    from models.manifest import upload

    class RepositoryNotFoundError(Exception):
        pass

    class Racy(_Api):
        def __init__(self):
            super().__init__()
            self.infos = [RepositoryNotFoundError("me/x"), type("Info", (), {"private": False})()]

        def repo_info(self, repo, **kw):
            info = self.infos.pop(0)
            if isinstance(info, Exception):
                raise info
            return info

    api = Racy()
    with pytest.raises(SystemExit, match="public"):
        upload(tmp_path, "me/x", api, private=True)
    assert not any(c[0] == "upload" for c in api.calls)
