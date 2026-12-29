"""No test may touch the user's real data folder, or leave a history file or its writer thread open.
Nor may the windows it made slow down the tests after it."""
import itertools
import os
import sys

import pytest

from app.history import HistoryStore

# Tests run in the background: Qt draws in memory and opens no window on the desktop. Set QT_QPA_PLATFORM=windows to see them.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":  # the background platform finds no font by itself: texts would have no true width or shape
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))

_ids = itertools.count(1)


@pytest.fixture(autouse=True)
def private_data_dir(tmp_path_factory, monkeypatch):
    # a folder of its own for each test, created only when the test writes to it (`local` tests name their model folders)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.getbasetemp() / f"appdata{next(_ids)}"))
    stores, real = [], HistoryStore.__init__

    def opened(self, *args, **kwargs):
        real(self, *args, **kwargs)
        stores.append(self)

    monkeypatch.setattr(HistoryStore, "__init__", opened)
    yield
    for store in stores:
        store.close()
    assert not [store for store in stores if store._thread.is_alive()]


@pytest.fixture(autouse=True)
def no_event_filter_left(monkeypatch):
    """Every MainWindow filters the events of the whole app and outlives its test: without this each Qt event passes
    through the filters of all earlier windows. Only the filter goes; the window itself may still be in use."""
    module = sys.modules.get("app.gui.main_window")  # not loaded: this test file has no windows, and may have no Qt
    if module is None:
        yield
        return
    windows, real = [], module.MainWindow.__init__

    def opened(self, *args, **kwargs):
        real(self, *args, **kwargs)
        windows.append(self)

    monkeypatch.setattr(module.MainWindow, "__init__", opened)
    yield
    qt_app = module.QApplication.instance()
    for window in windows if qt_app is not None else ():
        try:
            qt_app.removeEventFilter(window)
        except RuntimeError:  # already deleted, and its filter with it
            pass
