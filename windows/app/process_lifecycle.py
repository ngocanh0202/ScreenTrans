"""Manage app-owned helper processes under a common monotonic shutdown deadline."""

from __future__ import annotations

import logging
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path
from time import monotonic


log = logging.getLogger(__name__)


def remaining_ms(deadline: float) -> int:
    return max(0, int((deadline - monotonic()) * 1000))


class HelperProcesses:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processes: set[subprocess.Popen[bytes]] = set()
        self._closed = False

    def start(
        self,
        command: Sequence[str],
        *,
        stdin: int = subprocess.DEVNULL,
        stdout: int = subprocess.DEVNULL,
        stderr: int | None = subprocess.DEVNULL,
        cwd: Path | None = None,
    ) -> subprocess.Popen[bytes]:
        with self._lock:
            if self._closed:
                raise RuntimeError("ScreenTrans is shutting down")
            self._processes = {process for process in self._processes if process.poll() is None}
            process = subprocess.Popen(
                command, stdin=stdin, stdout=stdout, stderr=stderr, cwd=cwd,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._processes.add(process)
            return process

    def stop(self, process: subprocess.Popen[bytes], deadline: float) -> None:
        self._stop_all((process,), deadline)
        with self._lock:
            self._processes.discard(process)

    def close(self, deadline: float) -> None:
        with self._lock:
            self._closed = True
            processes = tuple(self._processes)
            self._processes.clear()
        self._stop_all(processes, deadline)

    @staticmethod
    def _stop_all(processes: tuple[subprocess.Popen[bytes], ...], deadline: float) -> None:
        for process in processes:
            if process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    log.debug("Could not terminate helper %s", process.pid, exc_info=True)
        for process in processes:
            try:
                process.wait(timeout=max(0, deadline - monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:
                    log.warning("Could not stop helper %s", process.pid, exc_info=True)
