"""No test may touch the user's real data folder, or leave a history file or its writer thread open."""
import itertools

import pytest

from app.history import HistoryStore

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
