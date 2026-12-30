"""The APK must hold every file llama.cpp needs to run Hy-MT3 (android/gradle/llama.gradle.kts), and not grow by more than 20 MB."""
import re
import sys
import zipfile

LIMIT = 20_000_000
FOLDER = "lib/arm64-v8a/"
NEEDED = {f"lib{name}.so" for name in ("llama-server", "llama-server-impl", "llama-common", "mtmd", "llama", "ggml", "ggml-base")}


def check(apk: str) -> str:
    """What is wrong with it, "" for nothing."""
    with zipfile.ZipFile(apk) as z:
        ours = {i.filename[len(FOLDER):]: i.compress_size for i in z.infolist()
                if re.fullmatch(FOLDER + r"lib(llama|ggml|mtmd)[^/]*\.so", i.filename)}
    print(f"llama.cpp: {len(ours)} files, {sum(ours.values()) / 1e6:.1f} MB in the APK")
    if missing := NEEDED - ours.keys():
        return f"missing: {', '.join(sorted(missing))}"
    if not any(name.startswith("libggml-cpu-android_") for name in ours):
        return "missing: libggml-cpu-android_*"
    if sum(ours.values()) > LIMIT:
        return "llama.cpp takes more than 20 MB of the APK"
    return ""


if __name__ == "__main__":
    if problem := check(sys.argv[1]):
        sys.exit(f"::error::{problem}")
