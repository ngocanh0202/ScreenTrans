"""Verify a packaged ScreenTrans launch and its bundled capture and translation helpers."""

import argparse
import json
import os
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from app.wgc_capture import read_message, write_message


def run(command, timeout, data=None):
    return subprocess.run(command, input=data, capture_output=True, timeout=timeout, check=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="screentrans-selftest-") as tmp:
        report = Path(tmp) / "selftest.txt"
        run([str(exe), "--self-test", str(report)], 45)
        result = report.read_text(encoding="utf-8")
        if not result.startswith("OK") or "ppocr-v6: OK" not in result:
            raise RuntimeError(result)
        print(result.strip())

    request = BytesIO()
    write_message(request, {"id": 1, "op": "list"})
    response = run([str(exe), "--capture-worker", str(os.getpid())], 20, request.getvalue())
    header, _ = read_message(BytesIO(response.stdout))
    if header.get("id") != 1 or not isinstance(header.get("sources"), list) or header.get("error"):
        raise RuntimeError("The packaged capture helper returned an invalid catalog")
    print(f"Windows Graphics Capture helper: OK ({len(header['sources'])} sources)")

    runtime = exe.parent / "_internal" / "runtimes"
    firefox = runtime / "firefox"
    request = json.dumps({"id": 1, "texts": ["Hello world.", ""]}).encode() + b"\n"
    response = run([str(firefox / "node.exe"), str(firefox / "worker.mjs"), str(firefox / "model")], 20, request)
    reply = json.loads(response.stdout)
    if reply.get("id") != 1 or reply.get("results") != ["Xin chào thế giới.", ""]:
        raise RuntimeError("The bundled Firefox runtime failed its known-answer translation")
    print("Firefox Translations EN-VI with packaged model: OK")

    run([str(runtime / "llama" / "llama-server.exe"), "--version"], 15)
    print("llama.cpp CPU runtime: OK")


if __name__ == "__main__":
    main()
