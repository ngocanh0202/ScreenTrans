"""Export the app's reviewed translations as training data, one folder per game and version (Phase 6).

    .venv\\Scripts\\python -m training.export_app_data --out D:\\my-data --game-version v2.3 ^
        --game-name reverse1999.exe=Reverse1999

Writes <out>/<game>/<version>/corrections.tsv (your fixes from corrections.jsonl) and auto.tsv (the analyser's
context translations you approved: data_dir/analysis/*.overrides.json). Upload <out> as a private Kaggle Dataset and
point EXTRA_TSV at it (MODE "game" or "general"). Game text is for your own private model only — never publish it.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _default_data_dir() -> Path:
    sys.path.insert(0, str(ROOT / "windows"))
    from app.config import _default_data_dir as default

    return Path(default())


def _cell(s: str) -> str:
    return " ".join(str(s).replace("\t", " ").split())


def _folder(game: str | None, names: dict[str, str]) -> str:
    game = game or "unknown"
    return names.get(game) or re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", game).strip(" .") or "unknown"


def corrections(data_dir: Path) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    path = data_dir / "corrections.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                src, fixed = _cell(row["source"]), _cell(row["corrected"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if src and fixed:
                out.setdefault(row.get("game") or "", []).append((src, fixed))
    return out


def auto_translations(data_dir: Path) -> dict[str, list[tuple[str, str]]]:
    """{"game": id, "items": {source: {"vi": ..., "ts": ..., "terms": [...]}}} per file (analyser format)."""
    out: dict[str, list[tuple[str, str]]] = {}
    for f in sorted((data_dir / "analysis").glob("*.overrides.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            items = data["items"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for src, item in items.items() if isinstance(items, dict) else []:
            vi = item.get("vi") if isinstance(item, dict) else None
            if isinstance(vi, str) and _cell(src) and _cell(vi):
                out.setdefault(data.get("game") or "", []).append((_cell(src), _cell(vi)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--data-dir", type=Path, help="the app's data folder (default %%LOCALAPPDATA%%\\ScreenTrans)")
    ap.add_argument("--game-version", default="current", help="folder name for the game version, e.g. v2.3")
    ap.add_argument("--game", help="only this game id (as the app records it, usually the exe name)")
    ap.add_argument("--game-name", action="append", default=[], metavar="ID=NAME",
                    help="folder name for a game id, e.g. reverse1999.exe=Reverse1999 (repeatable)")
    args = ap.parse_args(argv)
    data_dir = args.data_dir or _default_data_dir()
    names = dict(n.split("=", 1) for n in args.game_name if "=" in n)
    fixes, auto = corrections(data_dir), auto_translations(data_dir)
    games = sorted(set(fixes) | set(auto))
    if args.game:
        games = [g for g in games if g == args.game]
    if not games:
        print(f"Không có dữ liệu để xuất trong {data_dir} (corrections.jsonl / analysis/*.overrides.json).")
        return 1
    version = _folder(args.game_version, {})
    for game in games:
        target = args.out / _folder(game, names) / version
        target.mkdir(parents=True, exist_ok=True)
        for name, rows in (("corrections.tsv", fixes.get(game, [])), ("auto.tsv", auto.get(game, []))):
            if rows:
                (target / name).write_text("".join(f"{e}\t{v}\n" for e, v in rows), encoding="utf-8")
        print(f"{_folder(game, names)}/{version}: {len(fixes.get(game, []))} corrections, "
              f"{len(auto.get(game, []))} auto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
