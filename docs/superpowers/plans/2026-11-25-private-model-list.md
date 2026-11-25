# Private Model List (Windows + Android) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Private fine-tunes (game text / LLM data) are published by the notebook to a private Hugging Face repo with its own manifest, and both apps list and download them with the user's (read-only) Hugging Face token.

**Architecture:** `models/manifest.py` learns `--private`, `--license`, `--label`; the notebook exports ct2 + onnx under the model's own name and uploads to `PRIVATE_MODELS_REPO` (merging the existing private manifest fetched with `huggingface_hub`). Each app gets one token-aware download function that sends `Authorization` only to `huggingface.co` and follows redirects itself without it; the model screens merge the public and private lists (private labels prefixed `🔒 `) and store the token encrypted (Windows `KeyStore`, Android `KeyVault`, name `"hf"`).

**Tech Stack:** Python 3.11 / PySide6 / urllib; Kotlin / HttpURLConnection; huggingface_hub (notebook + publishing tool only).

**Spec:** `docs/superpowers/specs/2026-11-25-private-model-list-design.md`

## Global Constraints

- Default private repo `anhbui02/screentrans-models-private`; manifest URL `https://huggingface.co/<repo>/resolve/main/manifest.json`.
- Token sent only when the URL host is exactly `huggingface.co` and the scheme is `https`; redirects followed manually (max 5) without the token; `http` refused when a token is given.
- Token never shown again, never written to `settings.json` / plain prefs / logs / error text.
- A private-list failure never hides the public list or installed models.
- Private model ids never equal public ids: open data + `EXTRA_TSV` model is `screentrans-en-vi-mine`.
- Private entries: `license = "private"`; `--private` refuses an existing public repo.
- Notebook publishes privately only when the fine-tune beats the start model (`eval_game_chrf`, else `eval_general_chrf`).
- Private models are updated only from the model screen (no startup auto-download).
- Android model screen becomes focusable (keyboard for the token field).

## Review Focus

- **Hugging Face redirects a private file to its CDN** — expect the CDN request without `Authorization` (Task 4 `test_token_not_sent_after_redirect`, Task 6 `token is not sent after a redirect`).
- **Wrong / expired token** — expect a note "Không đọc được danh sách riêng tư…", public rows still shown, no token text in the note (Task 5 `test_private_list_error_keeps_public`, Task 7 same in Kotlin).
- **First notebook run, private repo empty** — expect publish without merge; an existing manifest that cannot be read stops the publish (Task 3 test `test_private_publish_merge_rule`).
- **Same id in both lists** — expect the public entry kept (Task 5 `test_public_wins_on_same_id`).
- **Downloading a public model while a token is saved** — expect no `Authorization` header (Task 4 `test_public_download_never_sends_token`).

---

### Task 1: `models.manifest` — `--private`, `--license`, `--label`

**Files:** Modify `models/manifest.py`; Test `models/tests/test_manifest.py`.

**Interfaces:**
- Produces: `build_manifest(export_dirs, base_url, version, licenses, asset_url=None, labels: dict[str, str] | None = None)` — label from `labels` first, then `LABELS`; missing license → `SystemExit` naming the id and `--license id=…`.
- Produces: `upload(stage, repo, api, private: bool = False)` — `create_repo(..., private=private, exist_ok=True)`; when `private` and `api.repo_info(repo).private is False` → `SystemExit`.
- CLI: `--private`, `--license ID=LICENSE` (repeatable), `--label ID=LABEL` (repeatable).

- [ ] Tests: `test_license_and_label_options`, `test_unknown_license_refused`, `test_private_upload_creates_private_repo`, `test_private_upload_refuses_public_repo` (fake api) → fail → implement → pass.
- [ ] Commit `feat(models): private manifests (--private, --license, --label)`.

### Task 2: `screentrans-en-vi-mine`

**Files:** Modify `training/extra_data.py` (`model_name(mode, game="", version="", extra=False)`), `training/make_finetune_notebook.py` (call with `extra=bool(EXTRA_TSV)`); Test `training/tests/test_extra_data.py`.

- [ ] Test `model_name("open", extra=True) == "screentrans-en-vi-mine"` (and `model_name("open") == "screentrans-en-vi"`) → fail → implement → pass; regenerate notebook; commit `fix(training): open-data + your data model gets its own id`.

### Task 3: Notebook — publish to the private model list

**Files:** Modify `training/make_finetune_notebook.py` (settings `PRIVATE_MODELS_REPO = "anhbui02/screentrans-models-private"`; new cell after the private backup cell), `training/tests/test_notebook.py`, `training/README.md`.

**Interfaces:**
- Cell order of guards: `if not PRIVATE_MODELS_REPO` → `elif not EXTRA_TSV` (open data goes to the public list) → `elif not better_private` → `elif token:` publish.
- `better_private = fine.get(key, 0) > base.get(key, 0)` with `key = "eval_game_chrf" if "eval_game_chrf" in fine_scores else "eval_general_chrf"`.
- Publish: export ct2 + onnx with `--name NAME` (onnx failure → Windows only, like the public cell); `merge = hf_hub_download(PRIVATE_MODELS_REPO, "manifest.json", token=token)` only when `HfApi(token).file_exists(...)` is True (an exception from `file_exists` stops the cell); `models.manifest --version <UTC %Y%m%d-%H%M> --stage /kaggle/working/hf-private --only NAME [--merge-from <file>] --upload PRIVATE_MODELS_REPO --private --license NAME=private --label NAME=<label> --yes`; label `f"{GAME} {GAME_VERSION} (riêng tư)".replace("  ", " ")` for game, `"Model chung các game (riêng tư)"` for general, `"Model của bạn (riêng tư)"` for open.

- [ ] Test `test_private_publish_merge_rule` (needles: guard order, `file_exists`, `hf_hub_download`, `--private`, `--license`, `--name`), regenerate, dry run the cells with a fake `HfApi` (scratch) → commit `feat(training): publish private fine-tunes to the private model list`.

### Task 4: Windows — token-aware download

**Files:** Modify `windows/app/models.py`; Test `windows/tests/test_models.py`.

**Interfaces:**
- Produces: `open_url(url: str, token: str | None = None, timeout: float = 60, opener=None)` → a response object with `.read()`; manual redirects (opener built with a no-redirect handler; 301/302/303/307/308 → `Location`, max 5, `Authorization` only on hops whose host is `huggingface.co`).
- Produces: `private_manifest_url(repo: str) -> str`.
- `fetch_manifest(manifest_url, platform="windows", token=None)`, `ensure_model(..., token: str | None = None)`; `_fetch_manifest` / `_download` take `token`.
- [ ] Tests (fake opener recording requests): `test_token_sent_to_huggingface_only`, `test_token_not_sent_after_redirect`, `test_too_many_redirects`, `test_http_refused_with_token`, `test_public_download_never_sends_token` → fail → implement → pass → commit `feat(models): token-aware downloads that never leak the token to redirects`.

### Task 5: Windows — model screen with the private list

**Files:** Modify `windows/app/gui/models_dialog.py`, `windows/app/main.py` (`open_models` passes `token_store=KeyStore(data_dir)`, `private_repo` from `settings.json` key `"private_models_repo"`, `save_repo` callback); Test `windows/tests/test_models_dialog.py`.

**Interfaces:**
- `ModelsDialog(..., token_store=None, private_repo: str = "", save_repo=None)`; widgets `token_edit` (password, placeholder `•••• (đã lưu — nhập để thay)` / `Dán token Hugging Face (chỉ đọc)`), `token_save`, `token_delete`, `repo_edit`; hint `Tạo token fine-grained, chỉ đọc, chỉ cho kho {repo} tại huggingface.co/settings/tokens.`
- Rows: public manifest + private manifest (`fetch(private_manifest_url(repo), token=token)`), private ids get `"🔒 " + label`; same id → public kept; private ids remembered so `download(model_id, url, data_dir, progress=…, token=…)` uses the private URL + token.
- Note on private failure: `Không đọc được danh sách riêng tư (token sai / hết hạn / mất mạng).`

- [ ] Tests: `test_private_rows_marked_and_downloaded_with_token`, `test_private_list_error_keeps_public`, `test_public_wins_on_same_id`, `test_token_saved_encrypted_and_never_shown`, `test_no_token_no_private_request` → fail → implement → pass; full Windows suite → commit `feat(windows): private model list in Quản lý model`.

### Task 6: Android — token-aware `ModelStore`

**Files:** Modify `android/app-core/src/main/kotlin/dev/screentrans/core/model/ModelStore.kt`; Test `android/app-core/src/test/kotlin/dev/screentrans/core/model/ModelStoreTest.kt`.

**Interfaces:**
- `class ModelStore(root: File, open: (String, String?) -> InputStream = ::httpOpen)`; `manifest(url = MANIFEST_URL, platform = "android", token: String? = null)`; `download(m, progress, token: String? = null)`; `fun privateManifestUrl(repo: String): String`.
- `httpOpen(url, token)`: `instanceFollowRedirects = false`; manual redirects (max 5); `Authorization: Bearer` only when host is `huggingface.co` and scheme https.
- Pure helper for tests: `fun authFor(url: String, token: String?): String?` (null unless https + huggingface.co).
- [ ] Tests: existing tests adapted to the 2-arg opener; `token only for huggingface co`, `token is not sent after a redirect` (helper-level: `authFor` on the CDN host is null), `download passes the token for private models only` → `./gradlew :app-core:test` (JAVA_HOME = JDK 17) → commit `feat(android): token-aware model downloads`.

### Task 7: Android — model screen with token and private list

**Files:** Modify `android/app/src/main/kotlin/dev/screentrans/SettingsScreens.kt` (`showModels`, `downloadModel`, `modelRows`), `android/app/src/main/kotlin/dev/screentrans/ui/ModelsPanel.kt` (token row, repo row), `android/app/src/main/kotlin/dev/screentrans/ui/Prefs.kt` (`privateModelsRepo`, default `anhbui02/screentrans-models-private`); pure merge in `ModelStore.kt`: `fun mergeLists(public: List<ManifestModel>, private: List<ManifestModel>): Pair<List<ManifestModel>, Set<String>>` (private labels prefixed `🔒 `, public wins on id) with a unit test.

- [ ] Unit test `mergeLists` (public wins, 🔒 prefix) in app-core → implement → panel focusable (`host.present(panel, focusable = true)`), token saved with `keyVault.set("hf", …)`, delete button, private manifest read when `keyVault.has("hf")`, private ids downloaded with the token, failure note same text as Windows → `./gradlew :app-core:test :app:compileDebugKotlin` → commit `feat(android): private model list in 🧠 Model`.

### Task 8: Docs

- [ ] `README.md` (row "Model riêng tư"), `CHANGELOG.md`, `training/README.md` (token steps: write token in Kaggle Secrets, read-only fine-grained token in the apps), commit `docs: private model list`.
