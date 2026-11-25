"""Apply what the user approved in the analysis page: new glossary terms (never replacing theirs), the notes,
the context translations (auto overrides, never over the user's own), the speaker list and the analysis state."""
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from app.analysis.analyser import AnalysisState, Proposal, load_state, save_state
from app.analysis.auto_overrides import AutoOverrides
from app.analysis.speakers import SpeakerBook
from app.cache import normalize


@dataclass
class Choice:
    terms: list[dict]                       # {"source", "type": "keep"|"map", "target"}
    notes: str                              # the notes text as edited on the page
    retranslations: list[tuple[str, str]]   # (source, Vietnamese)


def user_glossary(data_dir: Path, game: str) -> Path:
    """The game's own glossary (the Terms page's file)."""
    return Path(data_dir) / "glossary" / "games" / f"{game}.json"


def _rows(path: Path) -> list:
    from app.text.term_edit import parse

    try:
        return parse(path.read_text(encoding="utf-8")) or []
    except OSError:
        return []


def terms_changed(before: list, after: list) -> set[str]:
    """Sources whose translation changed or that were deleted (their auto translations must go)."""
    now = {src: tgt for src, tgt, *_ in after}
    return {src for src, tgt, *_ in before if src not in now or now[src] != tgt}


def _terms_in(source: str, sources: list[str]) -> list[str]:
    return [t for t in sources if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", source)]


def apply_proposal(data_dir: Path, game: str, profile, store, proposal: Proposal, choice: Choice) -> dict:
    from app.glossary import load_common_words
    from app.text.term_edit import dump

    counts = {"terms_added": 0, "auto_saved": 0, "auto_removed": 0}
    path = user_glossary(data_dir, game)
    rows = _rows(path)
    have = {src for src, *_ in rows}
    for t in choice.terms:
        if t["source"] not in have:  # the user's own entry always stays
            rows.append((t["source"], t.get("target") if t.get("type") == "map" else None, True))
            have.add(t["source"])
            counts["terms_added"] += 1
    if counts["terms_added"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(dump(rows), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    profile.llm_notes = choice.notes
    store.save(profile)
    user = {normalize(k) for k in profile.overrides}
    auto = AutoOverrides.load(data_dir, game)
    sources = [src for src, *_ in rows]
    for src, vi in choice.retranslations:
        if normalize(src) not in user and vi.strip():
            auto.put(src, vi.strip(), _terms_in(src, sources))
            counts["auto_saved"] += 1
    if counts["auto_saved"]:
        auto.save()
    book = SpeakerBook.load(data_dir, game, load_common_words())
    book.add(proposal.speakers)
    book.save()
    old = load_state(data_dir, game)
    save_state(data_dir, game, AnalysisState(max(old.analysed_until, proposal.analysed_until), time.time(),
                                             proposal.characters or old.characters, choice.notes, old.auto_every))
    # (a successful run clears the failed-auto-run marker: auto_retry_after / auto_error back to their defaults)
    return counts
