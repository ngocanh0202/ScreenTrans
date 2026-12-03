import sys
import types

import numpy

from app import wgc_worker


class _Control:
    def stop(self):
        pass


class _FakeCapture:
    handlers: dict = {}

    def __init__(self, **kw):
        pass

    def event(self, fn):
        _FakeCapture.handlers[fn.__name__] = fn
        return fn

    def start_free_threaded(self):
        return _Control()


class _Desktop:
    def geometry(self, target):
        return "ready", (0, 0, 4, 2)

    def covered(self, target, geometry):
        return ()


class _Frame:
    width = 4
    height = 2

    def __init__(self, value):
        self.frame_buffer = numpy.full((2, 4, 4), value, numpy.uint8)


def _session(monkeypatch):
    fake = types.ModuleType("windows_capture")
    fake.WindowsCapture = _FakeCapture
    monkeypatch.setitem(sys.modules, "windows_capture", fake)
    target = wgc_worker.Target("monitor", 1, r"\\.\DISPLAY1", "m", (0, 0, 4, 2))
    session = wgc_worker.Session(_Desktop(), target)
    handler = _FakeCapture.handlers["on_frame_arrived"]
    return session, lambda value: handler(_Frame(value), None)


def test_the_last_frame_of_a_burst_is_kept(monkeypatch):
    session, fire = _session(monkeypatch)
    fire(value=10)
    fire(value=20)  # arrives < 0.12 s later (text still typing)
    fire(value=30)  # the final frame; the screen is still afterwards
    info, pixels = session.read(0.0, 0.0)
    assert info["status"] == "ready"
    assert pixels[:4] == bytes([30, 30, 30, 30])
