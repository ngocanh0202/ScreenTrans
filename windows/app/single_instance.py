"""One ScreenTrans per Windows user: starting the exe again shows the running app's window instead of a second
app (a second tray icon, hotkeys registered twice, two Live loops fighting over the screen)."""
import getpass
import hashlib
from typing import Callable

from PySide6.QtNetwork import QLocalServer, QLocalSocket


def instance_name() -> str:
    """A per-user pipe name (named pipes are machine-wide on Windows)."""
    try:
        user = getpass.getuser()
    except Exception:  # no user name in the environment
        user = "default"
    return "ScreenTrans-" + hashlib.sha1(user.encode("utf-8")).hexdigest()[:12]


def signal_running(name: str, timeout_ms: int = 500) -> bool:
    """True if another instance is listening on `name`; it is asked to show its window."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return False
    try:  # we were just started by the user, so we may let the running app take the foreground
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:  # not Windows
        pass
    sock.write(b"show\n")
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


def listen(name: str, on_show: Callable[[], None]) -> QLocalServer:
    """Listen for later starts; each one calls on_show (on the GUI thread). Keep the returned server alive."""
    server = QLocalServer()
    QLocalServer.removeServer(name)  # a stale socket file after a crash (no-op for Windows pipes)
    server.listen(name)

    def accept() -> None:
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            conn.disconnected.connect(conn.deleteLater)
            on_show()

    server.newConnection.connect(accept)
    return server
