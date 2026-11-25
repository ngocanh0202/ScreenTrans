"""Your own EN-VI pairs (EXTRA_TSV) for a fine-tune that learns them without forgetting general English (Phase 6).

Pure functions, tested locally; the Kaggle notebook calls them. Why each step:

- clean: the same filters as the open corpora (empty, untranslated, wrong length ratio, URLs), one pair per source
  sentence, and never a game sample sentence (the evaluation set must stay unseen);
- hold out EXTRA_DEV pairs: the run is scored on YOUR kind of text, not only on the open-data dev set;
- mix: your pairs repeated a few times + a sample of open data (rehearsal). Training on your pairs alone makes a small
  model forget general English ("model rối"); appending them to a million open pairs drowns them (< 1 %);
- placeholder variants: the app protects glossary terms as "[0]", "[1]"… (windows/app/glossary.py PLACEHOLDER) and
  opus-mt kept only 7/10 of them; pairs where a name is kept as is are copied with the name as "[0]" so the model
  learns to copy the placeholder.
"""
import json
import random
import re
from pathlib import Path

from training.filters import dedupe, keep_pair, normalize, split_heldout

PLACEHOLDER = "[{i}]"  # the app's glossary placeholder (windows/app/glossary.py)
_CAP = re.compile(r"\b(?:[A-Z][a-zA-Z'’-]+|I{1,3}|IV)\b")  # a capitalised word or a Roman numeral (Druvis III)


def read_pairs(path: Path) -> list[tuple[str, str]]:
    """Pairs from a file or a folder of files:

    - .tsv / .txt: en<TAB>vi per line (more columns are ignored, a line without a tab is skipped);
    - .jsonl: the app's corrections.jsonl ({"source", "corrected"}) or {"en", "vi"} rows. Rows that only hold
      a machine "translation" (translations.jsonl) are skipped: training on the model's own output teaches it
      its own mistakes.
    """
    path = Path(path)
    files = sorted(p for p in path.rglob("*") if p.suffix.lower() in (".tsv", ".txt", ".jsonl")) if path.is_dir() \
        else [path]
    out: list[tuple[str, str]] = []
    for f in files:
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        if f.suffix.lower() == ".jsonl":
            for line in text.splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                en = row.get("en", row.get("source"))
                vi = row.get("vi", row.get("corrected"))
                if isinstance(en, str) and isinstance(vi, str):
                    out.append((en, vi))
        else:
            for line in text.splitlines():
                cols = line.split("\t")
                if len(cols) >= 2:
                    out.append((cols[0], cols[1]))
    return out


def clean(pairs: list[tuple[str, str]], heldout: set[str]) -> tuple[list[tuple[str, str]], dict]:
    """Filtered, deduplicated pairs without the evaluation sentences, and what was dropped."""
    kept = [(en, vi) for en, vi in pairs if keep_pair(en, vi)]
    unique = dedupe(kept)
    final = split_heldout(unique, heldout)
    return final, {"read": len(pairs), "bad": len(pairs) - len(kept), "duplicates": len(kept) - len(unique),
                   "eval_sentences": len(unique) - len(final), "kept": len(final)}


def split_dev(pairs: list[tuple[str, str]], dev_size: int, seed: int = 13):
    """(train, dev): dev_size pairs held out (at most a fifth of the data, so small sets still train)."""
    pairs = list(pairs)
    random.Random(seed).shuffle(pairs)
    n = min(dev_size, len(pairs) // 5)
    return pairs[n:], pairs[:n]


def _names(en: str) -> list[tuple[int, int]]:
    """Spans of runs of capitalised words and every sub-run: leftmost first, then longest first
    ("Ask Druvis III" -> "Ask Druvis III", "Ask Druvis", …, "Druvis III", …)."""
    runs: list[list[tuple[int, int]]] = []
    for m in _CAP.finditer(en):
        if runs and m.start() - runs[-1][-1][1] == 1 and en[runs[-1][-1][1]] == " ":
            runs[-1].append((m.start(), m.end()))
        else:
            runs.append([(m.start(), m.end())])
    return [(run[i][0], run[j - 1][1]) for run in runs for i in range(len(run)) for j in range(len(run), i, -1)]


def placeholder_variant(en: str, vi: str) -> tuple[str, str] | None:
    """The pair with its first name that is kept unchanged in the translation replaced by "[0]" on both sides."""
    if re.search(r"\[\d+\]", en):
        return None
    for start, end in _names(en):
        name = en[start:end]
        whole = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
        if len(name) >= 3 and name[0].isupper() and whole.search(vi):
            return en[:start] + PLACEHOLDER.format(i=0) + en[end:], whole.sub(PLACEHOLDER.format(i=0), vi, count=1)
    return None


def auto_repeat(n_pairs: int) -> int:
    """How many times your pairs are shown per epoch: small sets more often, big sets once."""
    return 3 if n_pairs < 5_000 else 2 if n_pairs < 20_000 else 1


def mix(extra_train: list[tuple[str, str]], general: list[tuple[str, str]], repeat: int, general_per_extra: float,
        min_general: int, placeholder_rate: float, seed: int = 13) -> tuple[list[tuple[str, str]], dict]:
    """The training set: your pairs x repeat (+ placeholder copies) and a random sample of the open data
    (general_per_extra per pair of yours, at least min_general), shuffled."""
    rng = random.Random(seed)
    variants = [v for v in (placeholder_variant(en, vi) for en, vi in extra_train) if v is not None]
    rng.shuffle(variants)
    variants = variants[:round(len(extra_train) * placeholder_rate)]
    n_general = min(len(general), max(min_general, round(len(extra_train) * repeat * general_per_extra)))
    sample = rng.sample(general, n_general) if n_general < len(general) else list(general)
    rows = extra_train * repeat + variants + sample
    rng.shuffle(rows)
    return rows, {"extra": len(extra_train), "repeat": repeat, "placeholder": len(variants),
                  "general": len(sample), "total": len(rows)}


def to_columns(pairs: list[tuple[str, str]]) -> dict[str, list[str]]:
    return {"en": [normalize(e) for e, _ in pairs], "vi": [normalize(v) for _, v in pairs]}
