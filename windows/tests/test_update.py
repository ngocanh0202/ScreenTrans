"""Stable release selection and verified updates on Windows."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from app.update import UpdateError, UpdateInfo, UpdateState, check_for_update, download_update, prepare_apply, should_check

REPO = "ngocanh0202/ScreenTrans"
VERSION = "v0.10.0"


LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/{VERSION}/ScreenTrans-windows.zip"


def _responses(**overrides):
    release = {"tag_name": VERSION, "draft": False, "prerelease": False,
               "assets": [{"name": "ScreenTrans-windows.zip", "browser_download_url": DOWNLOAD,
                           "size": 123, "digest": "sha256:abc"}]} | overrides
    return {LATEST: json.dumps(release).encode()}


def _zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ScreenTrans/ScreenTrans.exe", b"exe")
    return buf.getvalue()


def test_dev_build_never_checks():
    called = []
    assert check_for_update("dev", opener=lambda url: called.append(url)) is None
    assert not called


@pytest.mark.parametrize("current", [VERSION, "v0.11.0", "v1.0.0"])
def test_same_or_older_release_does_not_update(current):
    assert check_for_update(current, opener=lambda url: _responses()[url]) is None


def test_new_version_returns_the_windows_asset():
    info = check_for_update("v0.9.9", opener=lambda url: _responses()[url])
    assert info.asset_name == "ScreenTrans-windows.zip"
    assert info.asset_url == DOWNLOAD and info.size == 123 and info.digest == "sha256:abc"
    assert info.version == VERSION


@pytest.mark.parametrize("release", [{"tag_name": "nightly-windows"}, {"draft": True}, {"prerelease": True},
                                     {"tag_name": "v9.0.0-rc.1"}, {"assets": []}])
def test_only_published_stable_release_with_a_windows_asset_can_update(release):
    assert check_for_update("v0.9.0", opener=lambda url: _responses(**release)[url]) is None


def test_network_or_json_errors_are_silent():
    def boom(url):
        raise OSError("down")
    assert check_for_update("v0.9.0", opener=boom) is None
    assert check_for_update("v0.9.0", opener=lambda url: b"{broken") is None


def test_should_check_throttles_24h():
    assert should_check(1_000_000.0, 0.0)
    assert not should_check(1_000_000.0, 1_000_000.0 - 3600)
    assert should_check(1_000_000.0, 1_000_000.0 - 24 * 3600)


def test_download_verifies_and_renames(tmp_path):
    payload = _zip_bytes()
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    info = UpdateInfo(VERSION, "ScreenTrans-windows.zip", "https://dl/zip", len(payload), digest)
    seen = []
    dest = download_update(info, tmp_path, progress=lambda done, total: seen.append((done, total)),
                           opener=lambda url: io.BytesIO(payload))
    assert dest.read_bytes() == payload
    assert seen and seen[-1] == (len(payload), len(payload))


def test_download_digest_mismatch_deletes_and_raises(tmp_path):
    info = UpdateInfo(VERSION, "ScreenTrans-windows.zip", "https://dl/zip", 3, "sha256:" + "0" * 64)
    with pytest.raises(UpdateError):
        download_update(info, tmp_path, opener=lambda url: io.BytesIO(b"abc"))
    assert not list(tmp_path.iterdir())


def test_download_bad_zip_is_rejected(tmp_path):
    info = UpdateInfo(VERSION, "ScreenTrans-windows.zip", "https://dl/zip", 9, None)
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
    plan = prepare_apply(zip_path, install, data)
    staged = data / "update" / "app" / "ScreenTrans"
    assert (staged / "ScreenTrans.exe").read_bytes() == b"new"
    assert (staged / "_internal" / "x.dll").read_bytes() == b"dll"
    text = plan.cmd.read_text(encoding="ascii")
    assert "tasklist" in text and f"PID eq {__import__('os').getpid()}" in text
    assert 'move "%ST_INSTALL%" "%ST_BACKUP%"' in text
    # staged -> install may cross drives (move cannot): robocopy /E, never /MIR (nothing deleted)
    assert r'robocopy.exe" "%ST_STAGED%" "%ST_INSTALL%" /E' in text and "/MIR" not in text
    assert "if errorlevel 8 goto restore" in text
    assert 'start "" "%ST_EXE%"' in text
    assert "update-error.txt" in text
    assert r'"%SystemRoot%\System32\PING.EXE" -n 2 127.0.0.1' in text and "timeout" not in text and r"%SystemRoot%\System32\find.exe" in text
    assert plan.env["ST_INSTALL"] == str(install) and plan.env["ST_STAGED"] == str(staged)
    assert plan.env["ST_EXE"] == str(install / "ScreenTrans.exe")
    assert plan.env["ST_BACKUP"].startswith(str(install) + ".old-")
    assert plan.cmd.read_bytes().count(b"\r\n") == text.count("\n")  # CRLF, as cmd expects


def test_apply_cmd_holds_no_path_so_vietnamese_and_percent_survive(tmp_path):
    """cmd.exe reads a batch file in the OEM code page: a UTF-8 path in it came out garbled."""
    base = tmp_path / "Trò chơi 100%"
    base.mkdir()
    install = _install(base)
    data = base / "Dữ liệu"
    data.mkdir()
    _update_zip(data / "update.zip")
    plan = prepare_apply(data / "update.zip", install, data)
    plan.cmd.read_bytes().decode("ascii")  # pure ASCII
    assert "Trò" not in plan.cmd.read_text(encoding="ascii", errors="replace")
    assert plan.env["ST_INSTALL"] == str(install) and "Trò chơi 100%" in plan.env["ST_EXE"]


def test_prepare_apply_keeps_only_one_backup(tmp_path):
    install = _install(tmp_path)
    for stamp in ("20261101-0101", "20261102-020202"):
        old = tmp_path / f"ScreenTrans.old-{stamp}"
        old.mkdir()
        (old / "ScreenTrans.exe").write_bytes(b"older")
    unrelated = tmp_path / "ScreenTrans.older-notes"
    unrelated.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    _update_zip(data / "update.zip")
    plan = prepare_apply(data / "update.zip", install, data)
    assert not list(tmp_path.glob("ScreenTrans.old-*"))  # the install itself becomes the only backup
    assert unrelated.is_dir() and install.is_dir()
    assert len(Path(plan.env["ST_BACKUP"]).name.split("-")[-1]) == 6  # HHMMSS: two updates a minute apart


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
    s.on_found(UpdateInfo(VERSION, "ScreenTrans-windows.zip", "https://dl/zip", 100, None))
    assert s.phase == "available" and not s.can_apply
    s.on_progress(50, 100)
    assert s.phase == "downloading" and s.percent == 50
    s.on_downloaded()
    assert s.phase == "ready" and s.can_apply


def test_update_state_download_error_can_be_retried():
    s = UpdateState()
    s.on_found(UpdateInfo(VERSION, "ScreenTrans-windows.zip", "https://dl/zip", 100, None))
    s.on_progress(50, 100)
    s.on_error("mất mạng")
    assert s.phase == "available" and not s.can_apply  # the button stays: try again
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


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="runs apply.cmd")
def test_an_applied_update_leaves_only_the_new_app(tmp_path):
    """The user's rule: an update replaces the app; no `.old-*` backup, staged copy or zip is left behind
    (the backup lives only while the files are swapped, to restore the app if copying fails)."""
    import os
    import subprocess

    install = _install(tmp_path)
    (install / "only-in-old.txt").write_text("old")
    data = tmp_path / "data"
    (data / "update").mkdir(parents=True)
    zip_path = data / "update" / "ScreenTrans-windows.zip"
    _update_zip(zip_path)
    plan = prepare_apply(zip_path, install, data)
    text = plan.cmd.read_text(encoding="ascii").replace(f"PID eq {os.getpid()}", "PID eq 4999999")
    plan.cmd.write_text(text.replace(f'"{os.getpid()}"', '"4999999"'), encoding="ascii", newline="\r\n")
    exe = os.path.join(os.environ["SystemRoot"], "System32", "rundll32.exe")  # started, does nothing
    subprocess.run(["cmd", "/c", str(plan.cmd)], env={**os.environ, **plan.env, "ST_EXE": exe}, timeout=60,
                   capture_output=True)
    assert (install / "ScreenTrans.exe").read_bytes() == b"new"
    assert not (install / "only-in-old.txt").exists()
    assert not list(tmp_path.glob("ScreenTrans.old-*"))
    assert not (data / "update" / "app").exists() and not zip_path.exists()
    assert not (data / "update" / "update-error.txt").exists()


def test_startup_removes_what_an_earlier_update_left(tmp_path):
    from app.update import cleanup_after_update

    install = _install(tmp_path)
    old = tmp_path / "ScreenTrans.old-20261222-101010"  # kept by the updater of v0.8.1 and earlier
    old.mkdir()
    unrelated = tmp_path / "ScreenTrans.older-notes"
    unrelated.mkdir()
    update = tmp_path / "data" / "update"
    (update / "app" / "ScreenTrans").mkdir(parents=True)
    for name in ("ScreenTrans-windows.zip", "ScreenTrans-windows.zip.part", "deferred_version", "update-error.txt"):
        (update / name).write_text("x")
    cleanup_after_update(install, tmp_path / "data")
    assert not old.exists() and not (update / "app").exists()
    assert not (update / "ScreenTrans-windows.zip").exists() and not (update / "ScreenTrans-windows.zip.part").exists()
    assert unrelated.is_dir() and install.is_dir()
    assert (update / "deferred_version").exists() and (update / "update-error.txt").exists()  # not the app
