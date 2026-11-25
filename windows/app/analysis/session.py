"""The app side of the analyser: one game's data, the engines that can run it, waiting (auto) results and the
auto-analysis threshold (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md)."""
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from app.analysis.analyser import AnalysisState, LineStat, Proposal, load_state, new_since, stats
from app.analysis.auto_overrides import AutoOverrides
from app.analysis.encounters import EncounterLog, legacy_lines
from app.analysis.files import game_file

ANALYSER_ENGINES = ("gemini", "openai", "claude")


@dataclass
class GameContext:
    rows: list[LineStat]      # every line met (story order)
    new: list[LineStat]       # not analysed yet
    state: AnalysisState
    auto: AutoOverrides
    terms: list               # the game's own glossary rows (source, target, case_sensitive)


def gather(data_dir: Path, profile) -> GameContext:
    from app.analysis.apply import _rows, user_glossary

    encounters = legacy_lines(data_dir, profile.id) + EncounterLog(data_dir).read(profile.id)
    rows = stats(encounters)
    state = load_state(data_dir, profile.id)
    return GameContext(rows, new_since(rows, state.analysed_until), state, AutoOverrides.load(data_dir, profile.id),
                       _rows(user_glossary(data_dir, profile.id)))


def engines(key_for: Callable[[str], str], kaggle_url: str) -> list[tuple[str, str]]:
    """Remote engines that can run an analysis now: a saved key, or a Custom server URL."""
    from app.translate.remote import NAMES

    out = [(e, NAMES[e]) for e in ANALYSER_ENGINES if key_for(e)]
    if kaggle_url.strip():
        out.append(("kaggle", NAMES["kaggle"]))
    return out


def save_pending(data_dir: Path, game: str, proposal: Proposal) -> None:
    path = game_file(data_dir, game, ".pending.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(proposal), ensure_ascii=False, indent=1), encoding="utf-8")


def load_pending(data_dir: Path, game: str) -> Proposal | None:
    try:
        data = json.loads(game_file(data_dir, game, ".pending.json").read_text(encoding="utf-8"))
        data["retranslations"] = [tuple(r) for r in data.get("retranslations") or []]
        return Proposal(**data)
    except (OSError, ValueError, TypeError):
        return None


def clear_pending(data_dir: Path, game: str) -> None:
    game_file(data_dir, game, ".pending.json").unlink(missing_ok=True)


def auto_due(data_dir: Path, profile) -> bool:
    """Auto-analysis is on for the game, N new lines arrived and no earlier result waits for review."""
    state = load_state(data_dir, profile.id)
    if state.auto_every <= 0 or load_pending(data_dir, profile.id) is not None:
        return False
    return new_count(data_dir, profile.id, state) >= state.auto_retry_after + state.auto_every


def new_count(data_dir: Path, game: str, state: AnalysisState | None = None) -> int:
    state = state or load_state(data_dir, game)
    return len(new_since(stats(EncounterLog(data_dir).read(game)), state.analysed_until))
