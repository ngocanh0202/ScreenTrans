"""Game-context analyser (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md): which lines to send, the
prompts, reading the reply, running the analysis + context retranslation, and the per-game state file."""
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.analysis.encounters import Encounter
from app.analysis.files import game_file
from app.cache import normalize

MAX_RETRANSLATE = 150     # retranslated lines per run
RECENT = 150              # ...chosen among lines seen twice or among the most recent ones
BATCH = 20                # retranslation lines per call
MAX_PROMPT_CHARS = 60_000  # dialogue sent to the analysis call (the newest lines win)
ANALYSIS_MAX_TOKENS = 16_000
TIMEOUT_S = 120.0

ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "characters": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "gender": {"type": "string"}, "role": {"type": "string"},
            "address": {"type": "array", "items": {"type": "object", "properties": {
                "to": {"type": "string"}, "self": {"type": "string"}, "other": {"type": "string"}},
                "required": ["to", "self", "other"], "additionalProperties": False}}},
            "required": ["name", "gender", "role", "address"], "additionalProperties": False}},
        "terms": {"type": "array", "items": {"type": "object", "properties": {
            "source": {"type": "string"}, "type": {"type": "string", "enum": ["keep", "map"]},
            "target": {"type": "string"}}, "required": ["source", "type", "target"], "additionalProperties": False}},
        "speakers": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "string"},
    },
    "required": ["characters", "terms", "speakers", "notes"],
    "additionalProperties": False,
}

SYSTEM = ("Bạn phân tích lời thoại của một trò chơi (tiếng Anh) để người dịch sang tiếng Việt dịch nhất quán. "
          "Chỉ dựa vào các câu được đưa, không bịa. Trả về đúng một JSON theo mẫu: "
          '{"characters": [{"name", "gender", "role", "address": [{"to", "self", "other"}]}], '
          '"terms": [{"source", "type": "keep"|"map", "target"}], "speakers": [...], "notes": "..."}. '
          "characters: nhân vật, giới tính, vai trò; address: khi nói với nhân vật `to`, nhân vật này tự xưng `self` "
          "và gọi người kia là `other` (tiếng Việt, ví dụ em / chị). terms: tên riêng, địa danh, thuật ngữ game cần "
          "dịch nhất quán (keep = giữ nguyên tiếng Anh, map = dịch cố định là target; keep thì target rỗng). "
          "speakers: tên các nhân vật xuất hiện làm người nói. notes: vài câu tiếng Việt về bối cảnh và giọng văn.")


@dataclass(frozen=True)
class LineStat:
    source: str
    speaker: str | None
    count: int
    last_ts: float


@dataclass
class Analysis:
    characters: list[dict]
    terms: list[dict]
    speakers: list[str]
    notes: str


@dataclass
class AnalysisState:
    analysed_until: float = 0.0
    last_run: float = 0.0
    characters: list = field(default_factory=list)
    notes: str = ""
    auto_every: int = 0  # "Tự phân tích khi có [N] câu mới" (0 = off)


def stats(encounters: list[Encounter]) -> list[LineStat]:
    """One row per sentence (whitespace-normalised): how often, when last, the latest known speaker; by last time."""
    rows: dict[str, LineStat] = {}
    for e in encounters:
        key = normalize(e.source)
        old = rows.get(key)
        speaker = e.speaker if e.speaker else (old.speaker if old else None)
        rows[key] = LineStat(key, speaker, (old.count if old else 0) + 1, max(e.ts, old.last_ts if old else e.ts))
    return sorted(rows.values(), key=lambda r: r.last_ts)


def new_since(rows: list[LineStat], analysed_until: float) -> list[LineStat]:
    return [r for r in rows if r.last_ts > analysed_until or (analysed_until == 0 and r.last_ts == 0)]


def pick_retranslate(rows: list[LineStat], user_overrides: dict[str, str], auto: dict[str, str],
                     include_existing: bool, limit: int = MAX_RETRANSLATE, recent: int = RECENT) -> list[LineStat]:
    """Lines seen at least twice or among the `recent` newest, without a user override (and without an auto
    translation unless include_existing); repeated first, then newest; returned in story order."""
    user = {normalize(k) for k in user_overrides}
    have = {normalize(k) for k in auto}
    newest = {r.source for r in rows[-recent:]} if recent else set()
    pool = [r for r in rows if r.source not in user and (include_existing or r.source not in have)
            and (r.count >= 2 or r.source in newest)]
    chosen = sorted(pool, key=lambda r: (-r.count, -r.last_ts))[:limit]
    return sorted(chosen, key=lambda r: r.last_ts)


def _line(r: LineStat) -> str:
    return f"{r.speaker}: {r.source}" if r.speaker else r.source


def build_analysis_prompt(lines: list[LineStat], terms: list, notes: str, characters: list[dict]) -> tuple[str, str]:
    """(system, user): the newest lines that fit MAX_PROMPT_CHARS, the game's terms, notes and earlier characters."""
    picked, size = [], 0
    for r in reversed(lines):
        text = _line(r)
        if size + len(text) + 1 > MAX_PROMPT_CHARS:
            break
        picked.append(text)
        size += len(text) + 1
    parts = []
    if characters:
        parts.append("Nhân vật đã biết (cập nhật nếu có thông tin mới):\n" + json.dumps(characters, ensure_ascii=False))
    if notes.strip():
        parts.append("Ghi chú hiện có:\n" + notes.strip())
    if terms:
        parts.append("Thuật ngữ đã có (không đề xuất lại):\n" + "\n".join(
            f"- {src} (giữ nguyên)" if not tgt else f"- {src} → {tgt}" for src, tgt, *_ in terms))
    parts.append("Lời thoại (cũ → mới, 'Tên: câu' khi biết người nói):\n" + "\n".join(reversed(picked)))
    return SYSTEM, "\n\n".join(parts)


_START = re.compile(r"\{")


def parse_analysis(text: str) -> Analysis | None:
    """The reply as an Analysis (bad items dropped), or None when it is not the expected JSON object."""
    m = _START.search(text or "")
    if m is None:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(text, m.start())
    except ValueError:
        return None
    if not isinstance(data, dict) or not all(k in data for k in ("characters", "terms", "speakers", "notes")):
        return None
    if not (isinstance(data["characters"], list) and isinstance(data["terms"], list)
            and isinstance(data["speakers"], list) and isinstance(data["notes"], str)):
        return None
    chars = []
    for c in data["characters"]:
        if isinstance(c, dict) and isinstance(c.get("name"), str) and c["name"].strip():
            address = [{"to": a["to"], "self": a.get("self", ""), "other": a.get("other", "")}
                       for a in c.get("address") or [] if isinstance(a, dict) and isinstance(a.get("to"), str)
                       and isinstance(a.get("self", ""), str) and isinstance(a.get("other", ""), str)]
            chars.append({"name": c["name"].strip(), "gender": str(c.get("gender") or ""),
                          "role": str(c.get("role") or ""), "address": address})
    terms = []
    for t in data["terms"]:
        if not isinstance(t, dict) or not isinstance(t.get("source"), str) or not t["source"].strip():
            continue
        target = t.get("target") if isinstance(t.get("target"), str) else ""
        if t.get("type") == "keep":
            terms.append({"source": t["source"].strip(), "type": "keep", "target": None})
        elif t.get("type") == "map" and target.strip():
            terms.append({"source": t["source"].strip(), "type": "map", "target": target.strip()})
    speakers = [s.strip() for s in data["speakers"] if isinstance(s, str) and s.strip()]
    return Analysis(chars, terms, speakers, data["notes"].strip())


def load_state(data_dir: Path, game: str) -> AnalysisState:
    try:
        data = json.loads(game_file(data_dir, game, ".json").read_text(encoding="utf-8"))
        return AnalysisState(float(data.get("analysed_until", 0)), float(data.get("last_run", 0)),
                             list(data.get("characters") or []), str(data.get("notes") or ""),
                             int(data.get("auto_every") or 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return AnalysisState()


def save_state(data_dir: Path, game: str, state: AnalysisState) -> None:
    path = game_file(data_dir, game, ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
