# Game-context Analyser (Windows) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-game analyser that learns speaker names offline, logs every dialogue line, and (on a button or after N new lines) asks the user's LLM for characters / address forms / terms / context-aware retranslations, which the user reviews and applies to the glossary, `llm_notes` and a new auto-translation table used offline.

**Architecture:** New package `windows/app/analysis/` holds pure, tested pieces (encounter log, speaker book, auto-override store, analyser core, apply). `postprocess` gains an optional known-speakers argument; `Pipeline` logs encounters, learns speakers and looks up auto translations after the user's overrides. A new page `AnalysisPage` (QDialog shown through `MainWindow.push_page`) runs the analyser on a background thread. Remote clients get optional `schema` / `max_tokens` / `images`, and Custom server speaks OpenAI `/v1/chat/completions` when its URL contains `/v1`.

**Tech Stack:** Python 3.11, PySide6, pytest / pytest-qt, existing `app.translate.remote` clients (urllib + anthropic SDK). No new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-25-game-context-analyser-design.md`

## Global Constraints

- Windows only; Android untouched. New speaker fixtures go in `shared/fixtures/postprocess_speakers/` (NOT `shared/fixtures/postprocess/`, which the Kotlin tests also run).
- All analyser files live in `data_dir/analysis/`, named with the ContextStore scheme (`<safe>-<sha1[:8]>`): `<g>.lines.jsonl`, `<g>.speakers.json`, `<g>.overrides.json`, `<g>.json` (state), `<g>.pending.json`.
- Encounter log cap: **20 000** lines per game (oldest dropped). Auto translations: **no cap**.
- Retranslation: lines seen **≥ 2** times or among the **150** most recent, without a user override; at most **`MAX_RETRANSLATE = 150`** per run; batches of **20**.
- Speaker learned when `seen >= 3` (source `layout` or `prefix`) or source `analyser`; never a word in `shared/glossary/common_words_en.txt`.
- Analyser calls: timeout **120 s**, analysis step `max_tokens` **16 000**. Every call checked against `Usage.allows(chars, daily_limit)` first and added after.
- Nothing is sent before the user clicks "Phân tích", except when the per-game setting "Tự phân tích khi có [N] câu mới" is on (default off, N default **300**); auto runs never apply terms / retranslations (they go to pending).
- Lookup order in the pipeline: user `overrides` → auto translations → cache → model. `Pipeline.examples()` uses user overrides only.
- Applying never replaces a user's glossary entry with the same `source`, never touches `Profile.overrides`.
- Changing or deleting a glossary term deletes every auto translation whose `terms` list contains it.
- UI copy in Vietnamese; the page follows the main window's dark style. Engine list: remote engines with a saved key, plus Custom server when it has a URL.

## Review Focus

- **Live OCR thread reads the speaker set while the worker learns** — expect no crash / no half-updated set: `SpeakerBook.known()` returns a frozenset replaced atomically (Task 2 test `test_known_is_a_snapshot`).
- **A sentence-initial normal word looks like a name** ("Then Vertin left.", "Okay. Let's go.") — expect no split (Task 1 fixture `no_split_common_word`, Task 2 test `test_common_and_lowercase_followers_are_not_names`).
- **The LLM answers a retranslation batch with bad JSON or the wrong count** — expect that batch skipped, other batches kept, the page shows how many failed (Task 7 test `test_bad_batch_is_skipped_others_kept`).
- **Daily limit reached in the middle of a run** — expect the run to stop before the call that would exceed it, keeping everything received (Task 7 test `test_stops_before_exceeding_daily_limit`).
- **The user corrects a sentence that already has an auto translation** — expect the user's text to win from then on (Task 4 test `test_user_override_beats_auto`).

---

### Task 1: Split names by a known-speaker list in `postprocess`

**Files:**
- Modify: `windows/app/text/postprocess.py` (`postprocess`, `_postprocess_frame`)
- Create: `shared/fixtures/postprocess_speakers/*.json` (+ `README.md` one paragraph: Windows-only until Android adopts it)
- Test: `windows/tests/test_postprocess.py`

**Interfaces:**
- Produces: `postprocess(lines: list[Line], speakers: frozenset[str] = frozenset()) -> list[Paragraph]`; `split_speaker(text: str, speakers: frozenset[str]) -> tuple[str, str] | None` (name, rest).

- [ ] **Step 1: Write fixtures** — same format as `shared/fixtures/postprocess/*.json` plus `"speakers": [...]`:
  - `prefix_same_line`: one line `"Sonetto I will follow you, Timekeeper."`, speakers `["Sonetto"]` → `name "Sonetto"`, `text "I will follow you, Timekeeper."`.
  - `prefix_colon`: `"Vertin: Yes."` with speakers `["Vertin"]` → name + text `"Yes."`.
  - `name_beside_text`: `"Sonetto"` at left=20,top=100 and `"Let's go."` at left=200,top=100 (same row) → name, text.
  - `name_too_close_above`: `"Druvis III"` top=78 directly on the text line below (gap 0) → name, text.
  - `multi_line_first_has_name`: `"Sonetto We should"` / `"leave now."` → name `Sonetto`, text `"We should leave now."`.
  - `unknown_name_not_split`: `"Sotheby I am here."` with speakers `["Sonetto"]` → one text paragraph unchanged.
  - `no_split_common_word`: `"Then Vertin left."` with speakers `["Vertin"]` → unchanged.
- [ ] **Step 2: Add a parametrized test over `postprocess_speakers/*.json`** calling `postprocess(lines, frozenset(data["speakers"]))`, comparing like `test_fixture`; plus `split_speaker("Sonetto: Hi.", frozenset({"Sonetto"})) == ("Sonetto", "Hi.")` and `split_speaker("Sonetto", …) == ("Sonetto", "")`.
- [ ] **Step 3: Run** `.venv\Scripts\python -m pytest windows/tests/test_postprocess.py -q` → new tests FAIL.
- [ ] **Step 4: Implement.** In `_postprocess_frame`, before the `_is_name` check, a group's first line is split when `split_speaker` matches (longest known name first, case-sensitive, followed by end, `:` or a space + uppercase/quote character). The name paragraph's box is the left share of the first line (`len(name)/len(line)` of its width); the text paragraph keeps the rest. A group that equals a known name is a name regardless of position. With an empty set the output must be identical to today (existing fixtures unchanged).
- [ ] **Step 5: Run** the whole `test_postprocess.py` → PASS (old fixtures too).
- [ ] **Step 6: Commit** `feat(postprocess): split speaker names by a known-speaker list (Windows-only fixtures)`.

### Task 2: `SpeakerBook` — learn names while playing

**Files:**
- Create: `windows/app/analysis/__init__.py`, `windows/app/analysis/files.py`, `windows/app/analysis/speakers.py`
- Test: `windows/tests/test_analysis_speakers.py`

**Interfaces:**
- Produces: `game_file(data_dir: Path, game: str, suffix: str) -> Path` (in `files.py`, same sanitising as `ContextStore._path`, under `data_dir/analysis/`).
- Produces: `class SpeakerBook` — `load(data_dir: Path, game: str, common: set[str]) -> SpeakerBook`; `observe(paragraphs: list[Paragraph]) -> bool` (True when `known()` changed); `add(names: list[str], source: str = "analyser")`; `remove(name: str)`; `known() -> frozenset[str]`; `entries() -> dict[str, dict]`; `save()`.

- [ ] **Step 1: Tests**
  - `test_layout_names_learned_after_three`: three `Paragraph("name","Druvis III",…)` observations → `"Druvis III" in known()`; after two → not.
  - `test_prefix_learned_from_three_distinct_sentences`: text paragraphs `"Sonetto I will go."`, `"Sonetto Yes."`, `"Sonetto Let's leave."` → known; the same sentence three times → not known.
  - `test_common_and_lowercase_followers_are_not_names`: `"Then Vertin left."`×3 variants, `"Okay. Let's go."`×3 → none known.
  - `test_analyser_names_known_at_once` and `test_remove_and_persist` (save, load again, removed stays removed).
  - `test_known_is_a_snapshot`: `k = book.known(); book.add(["X"]); "X" not in k`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (prefix candidate = 1–3 leading capitalised tokens, next token starts uppercase or a quote, candidate not in `common` (lowercased); count distinct normalised sentences per candidate). **Step 4: Run** → PASS. **Step 5: Commit** `feat(analysis): self-learned speaker list per game`.

### Task 3: `EncounterLog` — every shown line, with speaker

**Files:**
- Create: `windows/app/analysis/encounters.py`
- Test: `windows/tests/test_analysis_encounters.py`

**Interfaces:**
- Produces: `@dataclass Encounter(ts: float, source: str, speaker: str | None)`; `class EncounterLog(data_dir: Path, cap: int = 20_000, clock=time.time)` — `log(game: str, sentences: list[str], speaker: str | None)`, `read(game: str) -> list[Encounter]`; `legacy_lines(data_dir: Path, game: str) -> list[Encounter]` (from `translations.jsonl`, `ts=0`, speaker None).

- [ ] **Step 1: Tests** — `test_log_and_read_in_order`, `test_cap_drops_oldest` (cap=5, log 8 → last 5), `test_bad_lines_skipped`, `test_legacy_lines_for_one_game_only`, `test_unsafe_game_ids_get_distinct_files`.
- [ ] **Step 2–4:** fail → implement (append; when the file exceeds `cap * 1.1` lines rewrite the last `cap`) → pass.
- [ ] **Step 5: Commit** `feat(analysis): per-game encounter log`.

### Task 4: `AutoOverrides` + pipeline lookup, logging and learning

**Files:**
- Create: `windows/app/analysis/auto_overrides.py`
- Modify: `windows/app/pipeline.py` (constructor, `set_game`, `_translate_sentences`, `translate_paragraphs`, `iter_sentences`), `windows/app/gui/worker.py` (`set_game` job, all `postprocess(...)` calls), `windows/app/main.py` (`_send_set_game` payload)
- Test: `windows/tests/test_analysis_auto_overrides.py`, `windows/tests/test_pipeline.py`, `windows/tests/test_worker.py`

**Interfaces:**
- Produces: `class AutoOverrides` — `load(data_dir, game)`, `put(source: str, vi: str, terms: list[str])`, `remove_with_terms(sources: set[str]) -> int`, `clear()`, `as_dict() -> dict[str, str]` (normalised source → vi), `save()`. File format (read by `training/export_app_data.py`, keep it exact): `{"game": "<profile id>", "items": {"<normalised source>": {"vi": str, "ts": float, "terms": [str]}}}`.
- Produces: `Pipeline(..., auto_overrides: dict[str, str] | None = None, encounters: EncounterLog | None = None, speakers: SpeakerBook | None = None)`; `Pipeline.set_game(game, glossary, overrides, auto_overrides: dict[str, str] | None = None)`.
- Produces: worker `set_game` payload keys `"auto_overrides": {src: vi}` and `"data_dir": str`; worker loads `SpeakerBook`/`EncounterLog` for the game and passes `self._pipeline.speakers.known()` to every `postprocess` call.

- [ ] **Step 1: Tests**
  - `AutoOverrides`: put/as_dict/save/load; `remove_with_terms({"Arcanist"})` drops only entries listing it; `clear()`.
  - `test_auto_translation_used_before_cache_and_model` (FakeTranslator never called for that sentence).
  - `test_user_override_beats_auto`; `test_examples_only_user_overrides`.
  - `test_encounters_logged_for_cache_and_override_hits` (same sentence twice → two encounters, speaker from the name paragraph).
  - `test_speakers_learned_through_translate_paragraphs`.
  - worker: `test_set_game_loads_auto_overrides_and_speakers` (payload with data_dir → pipeline has them; Live OCR postprocess splits a known name).
- [ ] **Step 2–4:** fail → implement → pass. Run the full Windows suite (`.venv\Scripts\python -m pytest windows/tests -q`) → only the known flaky popup test may fail.
- [ ] **Step 5: Commit** `feat(pipeline): auto translations after user overrides; log encounters; learn speakers`.

### Task 5: Remote clients — schema, max_tokens, images; OpenAI-compatible Custom server

**Files:**
- Modify: `windows/app/translate/remote.py` (`Client.complete`, all clients, `make_client`), `training/kaggle_serve.ipynb` (add `POST /complete`, `max_model_len=8192`)
- Test: `windows/tests/test_remote.py`

**Interfaces:**
- Produces: `complete(system: str, user: str, timeout_s: float, schema: dict | None = None, max_tokens: int | None = None, images: list[bytes] = ()) -> str` on every client. Defaults keep today's requests byte-for-byte (`schema=None` → `REPLY_SCHEMA` for Claude, `/translate` for the old Custom server).
- Produces: `supports_analysis(client) -> bool` and `supports_images(client) -> bool` in `remote.py`.

- [ ] **Step 1: Tests** (fake opener / fake anthropic client, existing patterns in `test_remote.py`)
  - Claude sends the given schema and `max_tokens`; default unchanged.
  - Gemini / OpenAI put `images` as inline PNG parts / `image_url` data URIs.
  - `make_client("kaggle", key, model, "http://127.0.0.1:1234/v1")` posts to `/v1/chat/completions` with `Authorization: Bearer` when a key is set, model from `model` or first id of `GET /v1/models`; translation still parses through `parse_reply`.
  - Old-style URL: `schema=None` → `/translate`; `schema` given → `/complete` returning `{"text"}`.
- [ ] **Step 2–4:** fail → implement → pass; then update the serve notebook cell (FastAPI `/complete` same auth, `llm.chat(..., SamplingParams(max_tokens=req.max_tokens))`).
- [ ] **Step 5: Commit** `feat(remote): schema/max_tokens/images; Custom server speaks OpenAI /v1 or /complete`.

### Task 6: Analysis state and line selection

**Files:**
- Create: `windows/app/analysis/analyser.py` (selection, prompts, parsing only in this task)
- Test: `windows/tests/test_analyser.py`

**Interfaces:**
- Produces: `@dataclass LineStat(source: str, speaker: str | None, count: int, last_ts: float)`; `stats(encounters: list[Encounter]) -> list[LineStat]` (dedupe by `normalize`, ordered by last encounter); `new_since(stats, analysed_until: float) -> list[LineStat]`.
- Produces: `pick_retranslate(stats, user_overrides: dict[str, str], auto: dict[str, str], include_existing: bool, limit: int = 150, recent: int = 150) -> list[LineStat]`.
- Produces: `ANALYSIS_SCHEMA: dict`; `build_analysis_prompt(lines: list[LineStat], terms: list[Row], notes: str, characters: list[dict]) -> tuple[str, str]`; `@dataclass Analysis(characters: list[dict], terms: list[dict], speakers: list[str], notes: str)`; `parse_analysis(text: str) -> Analysis | None`.
- Produces: `@dataclass AnalysisState(analysed_until: float = 0, last_run: float = 0, characters: list = [], notes: str = "", auto_every: int = 0)` with `load_state(data_dir, game)` / `save_state(data_dir, game, state)`.

- [ ] **Step 1: Tests** — `test_stats_counts_and_orders`, `test_pick_prefers_repeated_then_recent_skips_user_overrides_and_existing_auto`, `test_pick_include_existing`, `test_limit_150`, `test_parse_analysis_valid_and_rejects_bad` (missing keys, wrong types, non-JSON, terms with type other than keep/map dropped), `test_prompt_contains_lines_speakers_terms_and_previous_characters`, `test_state_round_trip`.
- [ ] **Step 2–4:** fail → implement → pass. **Step 5: Commit** `feat(analysis): line stats, selection, analysis prompt and parsing`.

### Task 7: Running an analysis (background-safe, no UI)

**Files:**
- Modify: `windows/app/analysis/analyser.py`
- Test: `windows/tests/test_analyser.py`

**Interfaces:**
- Consumes: Task 5 `complete(..., schema, max_tokens, images)`, Task 6 functions, `app.translate.llm_prompt.build_messages/parse_reply`, `app.usage.Usage`.
- Produces: `@dataclass Proposal(characters: list[dict], notes: str, terms: list[dict], speakers: list[str], retranslations: list[tuple[str, str, str]], failed_batches: int, error: str | None, analysed_until: float)`.
- Produces: `estimate(lines: list[LineStat], retranslate: list[LineStat], terms, notes, characters) -> int` (characters of all prompts).
- Produces: `run(client, lines, retranslate, terms, notes, characters, old_text: Callable[[str], str], usage: Usage, daily_limit: int, progress: Callable[[str], None], stop: threading.Event, images: list[bytes] = ()) -> Proposal`.

- [ ] **Step 1: Tests** with a fake client returning queued replies:
  - `test_full_run_builds_proposal` (analysis + 2 batches; terms / speakers / retranslations with old text from `old_text`).
  - `test_bad_batch_is_skipped_others_kept` (`failed_batches == 1`).
  - `test_stops_before_exceeding_daily_limit` (limit fits analysis + 1 batch → 1 batch, `error` says hạn mức).
  - `test_network_error_keeps_partial`, `test_stop_event_ends_between_calls`.
  - `test_retranslation_uses_new_notes_terms_and_neighbours` (prompt inspected).
- [ ] **Step 2–4:** fail → implement (analysis call: `schema=ANALYSIS_SCHEMA, max_tokens=16_000, timeout_s=120`; batches of 20 via `build_messages(batch, context=neighbouring lines with speakers, speaker=None, glossary=merged terms, notes=new notes)`) → pass. **Step 5: Commit** `feat(analysis): run analysis and retranslation with limits and partial results`.

### Task 8: Applying a proposal

**Files:**
- Create: `windows/app/analysis/apply.py`
- Test: `windows/tests/test_analysis_apply.py`

**Interfaces:**
- Produces: `@dataclass Choice(terms: list[dict], notes: str, retranslations: list[tuple[str, str]])`.
- Produces: `apply_proposal(data_dir: Path, game: str, profile: Profile, store: ProfileStore, proposal: Proposal, choice: Choice) -> dict` (counts: `terms_added`, `auto_saved`, `auto_removed`). Also adds `proposal.speakers` to the `SpeakerBook` and saves `AnalysisState(analysed_until, characters, notes)`.
- Produces: `terms_changed(before: list[Row], after: list[Row]) -> set[str]` (sources changed or removed).

- [ ] **Step 1: Tests** — `test_terms_added_without_replacing_user_entries`, `test_notes_written_to_profile`, `test_retranslations_saved_with_their_terms`, `test_changed_terms_drop_matching_auto_translations`, `test_user_overrides_untouched`, `test_state_advanced`.
- [ ] **Step 2–4:** fail → implement (glossary written with `term_edit.dump`, atomic replace like `_save_term_rows`) → pass. **Step 5: Commit** `feat(analysis): apply reviewed proposal to glossary, notes and auto translations`.

### Task 9: `AnalysisPage`

**Files:**
- Create: `windows/app/gui/analysis_page.py`
- Test: `windows/tests/test_analysis_page.py`

**Interfaces:**
- Consumes: Tasks 6–8.
- Produces: `class AnalysisPage(QDialog)` — `__init__(game_name: str, engines: list[tuple[str, str]], default_engine: str, lines: list[LineStat], retranslate_for: Callable[[bool], list[LineStat]], estimate: Callable[[str, bool], int], remaining: int, runner: Callable[..., Proposal], pending: Proposal | None = None, can_images: Callable[[str], bool] = lambda e: False)`; signal `apply_requested(object)` carrying a `Choice`; `proposal() -> Proposal | None`.
- Copy: header row `Engine: [..]  {n} câu mới · ~{chars} ký tự (còn {remaining} hôm nay)`, buttons `Phân tích`, `Dừng`, `Áp dụng đã chọn`, `Bỏ qua`; checkbox `Dịch lại cả câu đã có bản tự động`; privacy line `Chữ trong game sẽ được gửi tới {provider} để phân tích (tính phí theo tài khoản của bạn).`; no engine → `Chưa có engine dịch qua mạng có key. Mở Cài đặt → Dịch bằng.`; fewer than 50 new lines → note `Mới có {n} câu: nên chơi thêm (khoảng 200–300 câu) để phân tích chính xác hơn.` (button still enabled).

- [ ] **Step 1: Tests** (qtbot, fake runner returning a `Proposal` synchronously or after an event)
  - `test_estimate_and_button_locked_over_limit`, `test_no_engine_message`, `test_runs_on_click_only`.
  - `test_review_lists_checkboxes_and_choice` (uncheck one term + one retranslation → `apply_requested` Choice without them; notes editable).
  - `test_pending_proposal_shown_without_running`.
  - `test_stop_and_error_keep_partial`.
- [ ] **Step 2–4:** fail → implement (runner on `threading.Thread`, results via a `QObject` bridge signal like `models_dialog._Bridge`) → pass. **Step 5: Commit** `feat(gui): analysis page (estimate, run, review, apply)`.

### Task 10: Wiring, terms page, auto-analysis

**Files:**
- Modify: `windows/app/main.py` (`open_analysis`, tray action `Phân tích game…`, `_save_term_rows` → `terms_changed` invalidation, auto timer, pending notice), `windows/app/gui/main_window.py` (tool button `🔍  Phân tích game`, notice row `🔍 Có kết quả phân tích mới — bấm để xem`), `windows/app/gui/settings_dialog.py` (button `Phân tích game…` next to terms; spin box `Tự phân tích khi có [N] câu mới`, 0 = tắt, values 100–5000, step 100, default shown 300), `windows/app/gui/terms_dialog.py` (section `Người nói đã học` with remove buttons; button `Xóa câu dịch tự động ({n})`)
- Test: `windows/tests/test_app.py`, `windows/tests/test_main_window.py`, `windows/tests/test_terms_dialog.py` (new file)

**Interfaces:**
- Consumes: everything above. `open_analysis()` uses `_window_profile()`; engines = remote engines with a key (`KeyStore`) + `kaggle` when `kaggle_url` set; client built with `make_client(..., url=kaggle_url)`; on apply → `apply_proposal`, then `_worker_game = None; _send_set_game(p)`.
- Auto-analysis: every 60 s (`_game_timer` tick count), for the window profile with `auto_every > 0`: if new lines ≥ N, engine usable, limit allows and no run active → run with `runner` on a thread, save `<g>.pending.json`, apply speakers + state immediately, show notice. Errors: one status line in the page state, no tray message.

- [ ] **Step 1: Tests** — `test_analysis_opens_as_a_page`, `test_tool_and_tray_entries`, `test_apply_reloads_worker_with_auto_overrides`, `test_term_edit_drops_auto_translations_with_that_term`, `test_auto_analysis_runs_at_threshold_and_leaves_pending` (fake runner, clock), `test_auto_analysis_off_by_default`, terms page speaker removal + clear auto.
- [ ] **Step 2–4:** fail → implement → pass; full suite.
- [ ] **Step 5: Commit** `feat(windows): game analyser entry points, terms page speakers, auto-analysis`.

### Task 11: Screenshots (optional — may be dropped)

**Files:**
- Modify: `windows/app/main.py` / `windows/app/live/controller.py` (keep the last 3 captured Live dialogue images per game in memory as PNG bytes, never written to disk), `windows/app/gui/analysis_page.py` (checkbox `Gửi kèm ảnh màn hình gần nhất`, enabled when `can_images(engine)`)
- Test: `windows/tests/test_live_controller.py`, `windows/tests/test_analysis_page.py`

- [ ] Tests: ring buffer keeps 3, per game, cleared on Live stop of another game; checkbox disabled for old-style Custom server; images passed to `run(..., images=...)` only when ticked.
- [ ] Implement → pass → commit `feat(analysis): optional screenshots for multimodal engines`.

### Task 12: Docs

- [ ] `README.md` feature row "Phân tích game"; `CHANGELOG.md` entry; `AGENT.md` note (Windows analyser, Android pending); `shared/fixtures/postprocess_speakers/README.md`.
- [ ] Commit `docs: game analyser`.
