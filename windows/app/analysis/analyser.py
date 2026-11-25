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
    auto_retry_after: int = 0  # a failed auto run: new lines it saw; the next one waits for auto_every more
    auto_error: str = ""       # why the last auto run failed (shown on the analysis page)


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
                             int(data.get("auto_every") or 0), int(data.get("auto_retry_after") or 0),
                             str(data.get("auto_error") or ""))
    except (OSError, ValueError, TypeError, AttributeError):
        return AnalysisState()


def save_state(data_dir: Path, game: str, state: AnalysisState) -> None:
    path = game_file(data_dir, game, ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ---- running an analysis ----------------------------------------------------------------------------------------
AUTO_NOTES = "--- Phân tích tự động ---"  # the analyser's part of llm_notes: replaced on each run, the user's kept


@dataclass
class Proposal:
    characters: list[dict] = field(default_factory=list)
    notes: str = ""
    terms: list[dict] = field(default_factory=list)
    speakers: list[str] = field(default_factory=list)
    retranslations: list[tuple[str, str, str]] = field(default_factory=list)  # (source, shown now, proposed)
    failed_batches: int = 0
    error: str | None = None
    analysed_until: float = 0.0


def notes_from(analysis: Analysis, old_notes: str) -> str:
    """The user's notes, then the analyser's section (characters, how they address each other, context)."""
    lines = [analysis.notes] if analysis.notes else []
    for c in analysis.characters:
        desc = ", ".join(x for x in (c.get("gender"), c.get("role")) if x)
        lines.append(f"{c['name']}" + (f": {desc}." if desc else "."))
        for a in c.get("address") or []:
            lines.append(f"{c['name']} gọi {a['to']} là \"{a['other']}\", tự xưng \"{a['self']}\".")
    mine = old_notes.split(AUTO_NOTES)[0].strip()
    auto = "\n".join(lines)
    return (mine + "\n\n" if mine else "") + (f"{AUTO_NOTES}\n{auto}" if auto else "")


def _terms_dict(terms: list, new_terms: list[dict]) -> dict[str, str | None]:
    out = {src: (tgt or None) for src, tgt, *_ in terms}
    for t in new_terms:
        out.setdefault(t["source"], t.get("target"))
    return out


def estimate(lines: list[LineStat], retranslate: list[LineStat], terms: list, notes: str,
             characters: list[dict]) -> int:
    """Characters the run would send (analysis prompt + every retranslation batch, without the new notes)."""
    from app.translate.llm_prompt import build_messages

    system, user = build_analysis_prompt(lines, terms, notes, characters)
    total = len(system) + len(user)
    glossary = _terms_dict(terms, [])
    for i in range(0, len(retranslate), BATCH):
        s, u = build_messages([r.source for r in retranslate[i:i + BATCH]], [], None, glossary, notes)
        total += len(s) + len(u)
    return total


def run(client, lines: list[LineStat], retranslate: list[LineStat], terms: list, notes: str,
        characters: list[dict], old_text, usage, daily_limit: int, progress, stop, images: list[bytes] = ()) -> Proposal:
    """Analysis call, then retranslation batches with the new notes / terms and the lines before each batch as context.
    Stops before a call that would pass the daily limit, on `stop`, or on an engine error — keeping what came back."""
    from app.translate.llm_prompt import build_messages, parse_reply
    from app.translate.remote import RemoteError

    out = Proposal(analysed_until=max((r.last_ts for r in lines), default=0.0))
    system, user = build_analysis_prompt(lines, terms, notes, characters)
    size = len(system) + len(user)
    if not usage.allows(size, daily_limit):
        out.error = "Hết hạn mức ký tự hôm nay: chưa gửi gì."
        return out
    progress("Đang phân tích nhân vật và thuật ngữ…")
    try:
        reply = client.complete(system, user, TIMEOUT_S, schema=ANALYSIS_SCHEMA, max_tokens=ANALYSIS_MAX_TOKENS,
                                images=list(images))
    except RemoteError as e:
        out.error = f"Không phân tích được ({e})."
        return out
    usage.add(size)
    analysis = parse_analysis(reply)
    if analysis is None:
        out.error = "Phản hồi phân tích không đúng định dạng: thử lại hoặc đổi model."
        return out
    known = {src for src, *_ in terms}
    out.characters, out.speakers = analysis.characters, analysis.speakers
    out.terms = [t for t in analysis.terms if t["source"] not in known]
    out.notes = notes_from(analysis, notes)
    glossary = _terms_dict(terms, out.terms)
    order = {r.source: i for i, r in enumerate(lines)}
    for i in range(0, len(retranslate), BATCH):
        if stop.is_set():
            break
        batch = retranslate[i:i + BATCH]
        first = order.get(batch[0].source, 0)
        context = [(r.speaker, r.source) for r in lines[max(0, first - 10):first]]
        s, u = build_messages([r.source for r in batch], context, None, glossary, out.notes)
        size = len(s) + len(u)
        if not usage.allows(size, daily_limit):
            out.error = "Hết hạn mức ký tự hôm nay: dừng giữa chừng, phần đã nhận vẫn duyệt được."
            break
        progress(f"Dịch lại {min(i + BATCH, len(retranslate))}/{len(retranslate)} câu…")
        try:
            reply = client.complete(s, u, TIMEOUT_S)
        except RemoteError as e:
            out.error = f"Dừng giữa chừng ({e}); phần đã nhận vẫn duyệt được."
            break
        usage.add(size)
        got = parse_reply(reply, len(batch))
        if got is None:
            out.failed_batches += 1
            continue
        out.retranslations += [(r.source, old_text(r.source), vi) for r, vi in zip(batch, got)]
    return out
