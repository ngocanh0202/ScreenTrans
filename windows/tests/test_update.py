"""Nightly update check + verified download (Windows)."""
import hashlib
import io
import json
import zipfile

import pytest

from app.update import UpdateError, UpdateInfo, UpdateState, check_for_update, download_update, prepare_apply, should_check

REPO = "ngocanh0202/ScreenTrans"
SHA = "a" * 40


def _responses(ref_sha=SHA):
    release = {"assets": [{"name": "ScreenTrans-windows.zip", "browser_download_url": "https://dl/zip",
                           "size": 123, "digest": "sha256:abc"}]}
    return {
        f"https://api.github.com/repos/{REPO}/git/refs/tags/nightly-windows":
            json.dumps({"object": {"sha": ref_sha}}).encode(),
        f"https://api.github.com/repos/{REPO}/releases/tags/nightly-windows": json.dumps(release).encode(),
    }


def _zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ScreenTrans/ScreenTrans.exe", b"exe")
    return buf.getvalue()


def test_dev_build_never_checks():
    called = []
    assert check_for_update("dev", opener=lambda url: called.append(url)) is None
    assert not called


def test_same_sha_means_no_update():
    assert check_for_update(SHA, opener=lambda url: _responses()[url]) is None


def test_new_sha_returns_the_windows_asset():
    info = check_for_update("b" * 40, opener=lambda url: _responses()[url])
    assert info.asset_name == "ScreenTrans-windows.zip"
    assert info.asset_url == "https://dl/zip" and info.size == 123 and info.digest == "sha256:abc"
    assert info.sha == SHA


def test_network_or_json_errors_are_silent():
    def boom(url):
        raise OSError("down")
    assert check_for_update("b" * 40, opener=boom) is None
    assert check_for_update("b" * 40, opener=lambda url: b"{broken") is None


def test_should_check_throttles_24h():
    assert should_check(1_000_000.0, 0.0)
    assert not should_check(1_000_000.0, 1_000_000.0 - 3600)
    assert should_check(1_000_000.0, 1_000_000.0 - 24 * 3600)


def test_download_verifies_and_renames(tmp_path):
    payload = _zip_bytes()
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    info = UpdateInfo(SHA, "ScreenTrans-windows.zip", "https://dl/zip", len(payload), digest)
    seen = []
    dest = download_update(info, tmp_path, progress=lambda done, total: seen.append((done, total)),
                           opener=lambda url: io.BytesIO(payload))
    assert dest.read_bytes() == payload
    assert seen and seen[-1] == (len(payload), len(payload))


def test_download_digest_mismatch_deletes_and_raises(tmp_path):
    info = UpdateInfo(SHA, "ScreenTrans-windows.zip", "https://dl/zip", 3, "sha256:" + "0" * 64)
    with pytest.raises(UpdateError):
        download_update(info, tmp_path, opener=lambda url: io.BytesIO(b"abc"))
    assert not list(tmp_path.iterdir())


def test_download_bad_zip_is_rejected(tmp_path):
    info = UpdateInfo(SHA, "ScreenTrans-windows.zip", "https://dl/zip", 3, None)
    with pytest.raises(UpdateError):
        download_update(info, tmp_path, opener=lambda url: io.BytesIO(b"not a zip"))
    assert not list(tmp_path.iterdir())


# ---- apply: guards + apply.cmd (never runs the cmd in tests) ---------------------------------


def _install(tmp_path):
    d = tmp_path / "ScreenTrans"
    d.mkdir()
    (d / "ScreenTrans.exe").write_bytes(b"old")
    return d


def _update_zip(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ScreenTrans/ScreenTrans.exe", b"new")
        z.writestr("ScreenTrans/_internal/x.dll", b"dll")


def test_prepare_apply_stages_and_writes_cmd(tmp_path):
    install = _install(tmp_path)
    data = tmp_path / "data"
    zip_path = data / "update.zip"
    data.mkdir()
    _update_zip(zip_path)
    cmd = prepare_apply(zip_path, install, data)
    staged = data / "update" / "app" / "ScreenTrans"
    assert (staged / "ScreenTrans.exe").read_bytes() == b"new"
    assert (staged / "_internal" / "x.dll").read_bytes() == b"dll"
    text = cmd.read_text(encoding="utf-8")
    assert "tasklist" in text and f"PID eq {__import__('os').getpid()}" in text
    assert f'move "{install}"' in text and ".old-" in text
    assert f'move "{staged}" "{install}"' in text
    assert f'start "" "{install / "ScreenTrans.exe"}"' in text
    assert "update-error.txt" in text


def test_prepare_apply_requires_the_exe(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    with pytest.raises(UpdateError):
        prepare_apply(tmp_path / "z.zip", d, tmp_path / "data")


def test_prepare_apply_refuses_data_dir_inside_install(tmp_path):
    install = _install(tmp_path)
    with pytest.raises(UpdateError):
        prepare_apply(tmp_path / "z.zip", install, install / "data")
    with pytest.raises(UpdateError):
        prepare_apply(tmp_path / "z.zip", install, install)


def test_update_state_flow():
    s = UpdateState()
    assert s.phase == "idle" and not s.can_apply
    s.on_found(UpdateInfo(SHA, "ScreenTrans-windows.zip", "https://dl/zip", 100, None))
    assert s.phase == "available" and not s.can_apply
    s.on_progress(50, 100)
    assert s.phase == "downloading" and s.percent == 50
    s.on_downloaded()
    assert s.phase == "ready" and s.can_apply


def test_update_state_download_error_returns_to_idle():
    s = UpdateState()
    s.on_found(UpdateInfo(SHA, "ScreenTrans-windows.zip", "https://dl/zip", 100, None))
    s.on_progress(50, 100)
    s.on_error("mất mạng")
    assert s.phase == "idle" and not s.can_apply
    assert s.error == "mất mạng"


def test_update_state_progress_without_size_is_zero():
    s = UpdateState()
    s.on_progress(10, 0)
    assert s.percent == 0


def test_prepare_apply_refuses_a_package_without_the_exe(tmp_path):
    install = _install(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    zip_path = data / "update.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("Other/file.txt", b"x")
    with pytest.raises(UpdateError):
        prepare_apply(zip_path, install, data)
