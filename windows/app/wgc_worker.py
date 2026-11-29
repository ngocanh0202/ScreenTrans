"""Windows Graphics Capture in an isolated process using the pinned native binding."""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from ctypes import wintypes as W
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from app.wgc_capture import ProtocolError, read_message, write_message


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("rect", W.RECT), ("work", W.RECT),
                ("flags", W.DWORD), ("device", W.WCHAR * 32)]


def _bounds(rect: W.RECT) -> tuple[int, int, int, int]:
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


@dataclass(frozen=True)
class Target:
    kind: str
    handle: int
    identity: str | int
    label: str
    bounds: tuple[int, int, int, int]
    app_id: str = ""


class Desktop:
    def __init__(self, parent_pid: int) -> None:
        self.parent_pid = parent_pid
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        self.kernel.OpenProcess.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = [W.HANDLE]
        self.kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
        self.user.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        self.user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        self.user.IsWindow.argtypes = self.user.IsIconic.argtypes = self.user.IsWindowVisible.argtypes = [W.HWND]
        self.user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
        self.user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
        self.user.GetMonitorInfoW.argtypes = [W.HMONITOR, ctypes.POINTER(MonitorInfo)]
        self.user.GetWindowDisplayAffinity.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
        self.user.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
        self.dwm.DwmGetWindowAttribute.argtypes = [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD]
        self._window_callback = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    def _monitor(self, handle: int):
        info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
        if not self.user.GetMonitorInfoW(handle, ctypes.byref(info)):
            return None
        return info

    def _window_pid(self, handle: int) -> int:
        pid = W.DWORD()
        self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return pid.value

    def _app_id(self, pid: int) -> str:
        process = self.kernel.OpenProcess(0x1000, False, pid)
        if process:
            try:
                path = ctypes.create_unicode_buffer(2048)
                size = W.DWORD(len(path))
                if self.kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                    return os.path.basename(path.value).casefold()
            finally:
                self.kernel.CloseHandle(process)
        return ""

    def _window_rect(self, handle: int):
        rect = W.RECT()
        if self.dwm.DwmGetWindowAttribute(handle, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
            bounds = _bounds(rect)
            if min(bounds[2:]) > 0:
                return bounds
        return None

    def _cloaked(self, handle: int) -> bool:
        cloaked = W.DWORD()
        self.dwm.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return bool(cloaked.value)

    def _window_title(self, handle: int) -> str:
        title = ctypes.create_unicode_buffer(512)
        self.user.GetWindowTextW(handle, title, len(title))
        return title.value

    def covered(self, target: Target, geometry) -> tuple:
        x, y, width, height = geometry
        covered = set()

        @self._window_callback
        def window(handle, data):
            if target.kind == "window" and handle == target.handle:
                return False
            pid = self._window_pid(handle)
            if pid == self.parent_pid:
                if self._window_title(handle) != "ScreenTrans":
                    return True
            elif target.kind == "monitor" or pid == os.getpid():
                return True
            if (not self.user.IsWindowVisible(handle) or self.user.IsIconic(handle)
                    or self.user.GetWindowLongW(handle, -20) & 0x20 or self._cloaked(handle)):
                return True
            bounds = self._window_rect(handle)
            if bounds is not None:
                left, top = max(x, bounds[0]), max(y, bounds[1])
                right, bottom = min(x + width, bounds[0] + bounds[2]), min(y + height, bounds[1] + bounds[3])
                if left < right and top < bottom:
                    covered.add((left, top, right - left, bottom - top))
            return True

        self.user.EnumWindows(window, 0)
        return tuple(sorted(covered))

    def geometry(self, target: Target):
        if target.kind == "monitor":
            info = self._monitor(target.handle)
            if info is None or info.device != target.identity:
                return "expired", None
            return "ready", _bounds(info.rect)
        if not self.user.IsWindow(target.handle) or self._window_pid(target.handle) != target.identity:
            return "expired", None
        affinity = W.DWORD()
        if self.user.GetWindowDisplayAffinity(target.handle, ctypes.byref(affinity)) and affinity.value:
            return "paused", None
        if self.user.IsIconic(target.handle) or not self.user.IsWindowVisible(target.handle) or self._cloaked(target.handle):
            return "paused", None
        bounds = self._window_rect(target.handle)
        return ("ready", bounds) if bounds else ("paused", None)

    def list(self) -> list[Target]:
        monitors, windows = [], []
        monitor_cb = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)

        @monitor_cb
        def monitor(handle, dc, rect, data):
            info = self._monitor(handle)
            if info is not None and info.device.startswith(r"\\.\DISPLAY"):
                number = info.device.removeprefix(r"\\.\DISPLAY")
                bounds = _bounds(info.rect)
                monitors.append(Target("monitor", handle, info.device,
                                       f"Màn hình {number} · {bounds[2]} × {bounds[3]}", bounds))
            return True

        @self._window_callback
        def window(handle, data):
            pid = self._window_pid(handle)
            if not pid or pid in (self.parent_pid, os.getpid()) or not self.user.IsWindowVisible(handle):
                return True
            title = self._window_title(handle)
            if title and not self._cloaked(handle):
                bounds = self._window_rect(handle)
                if bounds:
                    app_id = self._app_id(pid)
                    windows.append(Target("window", handle, pid, f"{title}  ·  {app_id or f'PID {pid}'}", bounds, app_id))
            return True

        self.user.EnumDisplayMonitors(None, None, monitor, 0)
        self.user.EnumWindows(window, 0)
        used = set()
        result = list(monitors)
        for item in sorted(windows, key=lambda item: item.label.casefold()):
            if item.label in used:
                item = Target(item.kind, item.handle, item.identity, f"{item.label}  ·  {item.handle:X}", item.bounds, item.app_id)
            used.add(item.label)
            result.append(item)
        return result


class Session:
    def __init__(self, desktop: Desktop, target: Target) -> None:
        from windows_capture import WindowsCapture

        self.target = target
        self.desktop = desktop
        self.id = uuid4().hex
        self._changed = threading.Condition()
        self._frame = None
        self._closed = False
        self._last_geometry = None
        self._revision = 0
        args = ({"window_hwnd": target.handle} if target.kind == "window" else
                {"monitor_index": int(str(target.identity).removeprefix(r"\\.\DISPLAY"))})
        capture = WindowsCapture(cursor_capture=None, **args)

        @capture.event
        def on_frame_arrived(frame, control):
            state, geometry = self.desktop.geometry(self.target)
            width, height = frame.width, frame.height
            if state == "ready" and geometry[2:] == (width, height):
                now = monotonic()
                if self._frame is not None and self._frame[0] == geometry and now - self._frame[1] < 0.12:
                    return
                frame_data = frame.frame_buffer.tobytes(order="C")
                if len(frame_data) == width * height * 4:
                    with self._changed:
                        self._frame = (geometry, monotonic(), frame_data)
                        self._changed.notify_all()

        @capture.event
        def on_closed():
            with self._changed:
                self._closed = True
                self._frame = None
                self._changed.notify_all()

        self._control = capture.start_free_threaded()

    def stop(self) -> None:
        if not self._closed:
            self._control.stop()

    def _track_geometry(self, geometry) -> tuple:
        covered = self.desktop.covered(self.target, geometry)
        state = geometry, covered
        if state != self._last_geometry:
            self._revision += 1
            self._last_geometry = state
        return covered

    def snapshot(self):
        """Start a fresh capture so even a static window supplies a frame for this request."""
        status, _ = self.desktop.geometry(self.target)
        if self._closed or status != "ready":
            return {"status": "expired" if self._closed else status}, b""
        fresh = Session(self.desktop, self.target)
        try:
            info, pixels = fresh.read(1.5, 0.0)
        finally:
            fresh.stop()
        with self._changed:
            status, geometry = self.desktop.geometry(self.target)
            if self._closed or status != "ready":
                return {"status": "expired" if self._closed else status}, b""
            if not pixels or info["bounds"] != geometry:
                return {"status": "waiting"}, b""
            covered = self._track_geometry(geometry)
            info.update(source_id=self.id, geometry_revision=self._revision, covered=covered)
            return info, pixels

    def read(self, wait: float, after: float):
        deadline = monotonic() + max(0, min(wait, 2.0))
        with self._changed:
            while True:
                status, geometry = self.desktop.geometry(self.target)
                if self._closed or status == "expired":
                    return {"status": "expired"}, b""
                if status != "ready":
                    self._frame = None
                    return {"status": "paused"}, b""
                if self._frame is not None and self._frame[0][2:] == geometry[2:] and self._frame[1] >= after:
                    _, timestamp, pixels = self._frame
                    covered = self._track_geometry(geometry)
                    return {"status": "ready", "source_id": self.id, "bounds": geometry,
                            "geometry_revision": self._revision, "timestamp": timestamp,
                            "stride": geometry[2] * 4, "covered": covered}, pixels
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return {"status": "waiting"}, b""
                self._changed.wait(remaining)


def _binary_stream(stream, handle_id: int, mode: str):
    if stream is not None:
        return stream.buffer
    import msvcrt

    get_handle = ctypes.windll.kernel32.GetStdHandle
    get_handle.argtypes, get_handle.restype = [W.DWORD], W.HANDLE
    handle = get_handle(handle_id)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError("The capture helper requires a redirected pipe")
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_BINARY), mode)


def run(parent_pid: int) -> int:
    incoming = _binary_stream(sys.stdin, -10, "rb")
    outgoing = _binary_stream(sys.stdout, -11, "wb")
    desktop = Desktop(parent_pid)
    tokens: dict[str, Target] = {}
    tokens_expire = 0.0
    sessions: dict[str, Session] = {}
    try:
        while True:
            request, _ = read_message(incoming)
            op, response, pixels = request.get("op"), {"id": request.get("id")}, b""
            try:
                if op == "list":
                    tokens = {uuid4().hex: item for item in desktop.list()}
                    tokens_expire = monotonic() + 120
                    response["sources"] = [dict(source_id=key, kind=item.kind, label=item.label, bounds=item.bounds)
                                           | {"app_id": item.app_id} for key, item in tokens.items()]
                elif op in ("open", "preview"):
                    token = request.get("token")
                    target = tokens.pop(token, None) if op == "open" else tokens.get(token)
                    if target is None or monotonic() > tokens_expire or desktop.geometry(target)[0] == "expired":
                        raise ValueError("Nguồn đã thay đổi. Hãy làm mới danh sách và chọn lại nguồn.")
                    if op == "preview":
                        from PIL import Image

                        if desktop.geometry(target)[0] != "ready":
                            raise ValueError("Nguồn tạm thời không có ảnh xem trước.")
                        preview = Session(desktop, target)
                        try:
                            info, raw = preview.read(0.65, 0.0)
                            if raw:
                                thumb = Image.frombytes("RGB", info["bounds"][2:], raw, "raw", "BGRX")
                                thumb.thumbnail((384, 240), Image.Resampling.LANCZOS)
                                response["size_px"] = thumb.size
                                pixels = thumb.tobytes()
                        finally:
                            preview.stop()
                    elif len(sessions) >= 2:
                        raise ValueError("Hãy đóng bộ chọn đang mở trước khi chọn nguồn mới.")
                    else:
                        session = Session(desktop, target)
                        sessions[session.id] = session
                        response["source_id"] = session.id
                elif op in ("read", "snapshot"):
                    session = sessions.get(request.get("source_id"))
                    if session is None:
                        status = {"status": "expired"}
                    elif op == "snapshot":
                        status, pixels = session.snapshot()
                    else:
                        status, pixels = session.read(float(request.get("wait", 0)), float(request.get("after", 0)))
                    response.update(status)
                elif op == "close":
                    session = sessions.pop(request.get("source_id"), None)
                    if session is not None:
                        session.stop()
                else:
                    raise ValueError("Lệnh chụp không hợp lệ.")
            except ValueError as error:
                response["error"] = str(error)
            except Exception:
                response["error"] = "Không thể chụp nguồn này bằng Windows Graphics Capture. Hãy thử hoặc chọn lại."
            write_message(outgoing, response, pixels)
    except (EOFError, BrokenPipeError, ProtocolError):
        return 0
    finally:
        for session in sessions.values():
            session.stop()
