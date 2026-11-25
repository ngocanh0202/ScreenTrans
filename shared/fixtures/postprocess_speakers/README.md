# postprocess_speakers

Splitting speaker names by a known-speaker list (the game's self-learned speakers, `windows/app/analysis/speakers.py`): same format as `../postprocess/*.json` plus `"speakers"`. **Windows only** for now — kept out of `../postprocess/` so the Kotlin tests (which run every file there) are not affected until Android adopts the rule (docs/superpowers/specs/2026-11-25-game-context-analyser-design.md).
