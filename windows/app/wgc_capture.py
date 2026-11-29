"""Framed IPC for the Windows Graphics Capture helper. Call from a background thread."""

from __future__ import annotations

import json
import os
import queue
import struct
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import BinaryIO

from PIL import Image

from app.process_lifecycle import HelperProcesses
from app.screen_session import CaptureSource


VERSION = 1
MAX_HEADER = 1024 * 1024
MAX_IMAGE = 256 * 1024 * 1024
SIZE = struct.Struct("!I")


class ProtocolError(RuntimeError):
    pass


class CaptureError(RuntimeError):
    pass


def write_message(stream: BinaryIO, header: dict, pixels: bytes = b"") -> None:
    payload = json.dumps({**header, "version": VERSION, "size": len(pixels)}, ensure_ascii=False).encode()
    if not 0 < len(payload) <= MAX_HEADER or len(pixels) > MAX_IMAGE:
        raise ProtocolError("Capture message exceeds its size limit")
    stream.write(SIZE.pack(len(payload)))
    stream.write(payload)
    if pixels:
        stream.write(pixels)
    stream.flush()


def read_message(stream: BinaryIO) -> tuple[dict, bytes]:
    prefix = stream.read(SIZE.size)
    if not prefix:
        raise EOFError
    if len(prefix) != SIZE.size:
        raise ProtocolError("Truncated capture message")
    size, = SIZE.unpack(prefix)
    if not 0 < size <= MAX_HEADER:
        raise ProtocolError("Invalid capture metadata size")
    data = stream.read(size)
    try:
        header = json.loads(data)
        if len(data) != size or header["version"] != VERSION:
            raise ValueError("Incompatible capture protocol")
        length = header["size"]
        if type(length) is not int or not 0 <= length <= MAX_IMAGE:
            raise ValueError("Invalid capture frame size")
    except (KeyError, ValueError, TypeError) as error:
        raise ProtocolError("Invalid capture message header") from error
    pixels = stream.read(length) if length else b""
    if len(pixels) != length:
        raise ProtocolError("Truncated capture frame")
    return header, pixels


@dataclass(frozen=True)
class CaptureFrame:
    source_id: str
    geometry_revision: int
    bounds: tuple[int, int, int, int]
    timestamp: float
    image: Image.Image
    covered: tuple[tuple[int, int, int, int], ...] = ()

    @classmethod
    def decode(cls, header: dict, pixels: bytes) -> CaptureFrame:
        try:
            bounds = tuple(header["bounds"])
            _, _, width, height = bounds
            stride = header["stride"]
            covered = tuple(tuple(rect) for rect in header.get("covered", ()))
            if (any(type(part) is not int for part in bounds) or width <= 0 or height <= 0
                    or type(stride) is not int or stride < width * 4 or len(pixels) != stride * height
                    or any(len(rect) != 4 or any(type(part) is not int for part in rect) or min(rect[2:]) <= 0
                           for rect in covered)):
                raise ValueError("Invalid capture geometry")
            image = Image.frombytes("RGB", (width, height), pixels, "raw", "BGRX", stride, 1)
            return cls(str(header["source_id"]), int(header["geometry_revision"]), bounds,
                       float(header["timestamp"]), image, covered)
        except (KeyError, TypeError, ValueError) as error:
            raise ProtocolError("Invalid capture image") from error


class WindowsCaptureBackend:
    def __init__(self, helpers: HelperProcesses) -> None:
        self._helpers = helpers
        self._lock = threading.Lock()
        self._process = None
        self._responses = None
        self._request_id = 0

    def _ensure_process(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        args = ["--capture-worker", str(os.getpid())]
        frozen = getattr(sys, "frozen", False)
        command = [sys.executable, *args] if frozen else [sys.executable, "-m", "app", *args]
        cwd = None if frozen else Path(__file__).resolve().parents[1]
        self._process = self._helpers.start(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=cwd)
        self._responses = queue.Queue()
        threading.Thread(target=self._read_responses, args=(self._process.stdout, self._responses),
                         name="wgc-ipc", daemon=True).start()

    @staticmethod
    def _read_responses(stdout: BinaryIO, responses: queue.Queue) -> None:
        try:
            while True:
                responses.put(read_message(stdout))
        except (EOFError, OSError, ProtocolError) as error:
            responses.put(error)
        finally:
            stdout.close()

    def _request(self, operation: str, timeout: float = 2.0, **fields) -> tuple[dict, bytes]:
        with self._lock:
            self._ensure_process()
            self._request_id += 1
            try:
                write_message(self._process.stdin, {"id": self._request_id, "op": operation, **fields})
                response = self._responses.get(timeout=timeout)
                if isinstance(response, Exception):
                    raise ProtocolError("Windows capture helper stopped") from response
                header, pixels = response
                if header.get("id") != self._request_id:
                    raise ProtocolError("Unexpected capture response")
            except (OSError, queue.Empty, ProtocolError) as error:
                self._helpers.stop(self._process, monotonic() + 0.15)
                self._process.stdin.close()
                self._process = None
                raise CaptureError("Không thể kết nối với bộ chụp Windows.") from error
            if header.get("error"):
                raise CaptureError(header["error"])
            return header, pixels

    def list_sources(self) -> list[CaptureSource]:
        header, _ = self._request("list")
        return [CaptureSource(item["source_id"], item["kind"], item["label"], tuple(item["bounds"]),
                              app_id=item.get("app_id", ""))
                for item in header["sources"]]

    def open(self, token: str) -> str:
        header, _ = self._request("open", token=token, timeout=4)
        return header["source_id"]

    def preview(self, token: str) -> Image.Image | None:
        header, pixels = self._request("preview", token=token, timeout=2.5)
        if not pixels:
            return None
        width, height = header['size_px']
        if not (0 < width <= 384 and 0 < height <= 240 and len(pixels) == width * height * 3):
            raise ProtocolError("Invalid capture preview size")
        return Image.frombytes("RGB", (width, height), pixels)

    def snapshot(self, source_id: str) -> tuple[str, CaptureFrame | None]:
        header, pixels = self._request("snapshot", source_id=source_id, timeout=4)
        return self._decode_frame(header, pixels, source_id)

    def read(self, source_id: str, *, wait: float = 0.0, after: float = 0.0) -> tuple[str, CaptureFrame | None]:
        header, pixels = self._request("read", source_id=source_id, wait=wait, after=after, timeout=wait + 1.0)
        return self._decode_frame(header, pixels, source_id)

    @staticmethod
    def _decode_frame(header, pixels, source_id) -> tuple[str, CaptureFrame | None]:
        frame = CaptureFrame.decode(header, pixels) if pixels else None
        if frame is not None and frame.source_id != source_id:
            raise ProtocolError("Capture frame belongs to a different source")
        return header["status"], frame

    def close(self, source_id: str) -> None:
        if self._process is not None and self._process.poll() is None:
            self._request("close", source_id=source_id)
