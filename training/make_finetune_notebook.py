"""Writes training/kaggle_finetune.ipynb (Phase 6). Edit the cells here, then run:

    .venv\\Scripts\\python training/make_finetune_notebook.py
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "kaggle_finetune.ipynb"


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(True)}


CELLS = [
    md('''
# ScreenTrans — fine-tune `opus-mt-en-vi` on open data (Phase 6)

Fine-tunes [Helsinki-NLP/opus-mt-en-vi](https://huggingface.co/Helsinki-NLP/opus-mt-en-vi) (75M, same speed as the
model ScreenTrans ships) on **openly licensed** English–Vietnamese corpora only (see `DATA_LICENSES.md` written next to
the model and `docs/superpowers/reports/2026-11-20-en-vi-licenses.md` in the repo).

1. Notebook settings: **Accelerator = GPU T4 x2 or P100**, **Internet = On**.
2. Add-ons → Secrets → `HF_TOKEN` (a **write** token): the notebook then publishes the model to the app's model
   repo `APP_MODELS_REPO` (the apps show "Có bản mới") — only when it scores better than the base model, never
   with private LLM data. Optional: `PUSH_TO` for the plain Hugging Face model.
3. **Run all.** Downloading + filtering takes ~20–40 min (NLLB is large), training a few hours. The result is in
   `/kaggle/working/screentrans-en-vi` (and `screentrans-en-vi.zip` to download).
4. On your PC: `python -m models.export ct2 screentrans-en-vi --hf-id <folder or repo>` (Windows) and `onnx` (Android).

A private model from LLM-generated data: run `training/distill_data.py` on your PC with your own key, upload
`distilled.tsv` as a Kaggle Dataset and set `EXTRA_TSV` below. That model is still backed up, but **only** to
`PRIVATE_PUSH_TO` (a **private** Hugging Face repo, with `training_metadata.json` recording the data and scores)
— never to `PUSH_TO` or the apps' public model list (provider terms).

**Your own data (`EXTRA_TSV`).** A file or a folder: `en<TAB>vi` per line (`.tsv` / `.txt`), or the app's
`corrections.jsonl`. One sentence (or one short dialogue line) per pair, as the app translates it. The notebook cleans
it, holds out `EXTRA_DEV` pairs to score the model on your kind of text, and trains on your pairs (repeated) mixed with
a sample of open data, gently (low learning rate, early stopping), so the model learns your style without forgetting
general English. The run is flagged when the open-data score drops by more than `MAX_GENERAL_DROP`.
To continue from a model trained earlier, set `START_FROM` to its Hugging Face repo.

**Per-game models (`MODE`).** Lay your data out as `<dataset>/<game>/<version>/*.tsv` (`training/export_app_data.py`
writes the app's data that way). `MODE = "general"` trains one model for game dialogue from every game (each game capped
at `MAX_PER_GAME` so one big game does not drown the others) → `screentrans-games`. `MODE = "game"` trains the model of
`GAME`: every version of it, with `GAME_VERSION` shown `NEW_VERSION_REPEAT` times and scored on →
`screentrans-<game>-<version>`. A new version: `START_FROM` = the previous version's repo; a new game with little data:
`START_FROM = "anhbui02/screentrans-games-private"`. These models are private (game text) and backed up to
`<HF_USER>/<name>-private`.
'''),
    code('''
# ---- settings ----
REPO = "https://github.com/ngocanh0202/ScreenTrans"
CORPORA_ON = ["ALT", "Tatoeba", "translatewiki", "ELRC_2922", "NLLB", "ParaCrawl-Bonus"]
ALLOW_SHARE_ALIKE = False        # True adds WikiMatrix: the model must then be published as CC BY-SA 4.0
EXTRA_TSV = ""                   # private only: a file or folder in /kaggle/input/<dataset>/ (en<TAB>vi, corrections.jsonl)
MODE = "open"                    # "open": open data (+ EXTRA_TSV as one set) | "general": every game | "game": GAME only
GAME = ""                        # MODE "game": the game's folder in EXTRA_TSV, e.g. "Reverse1999"
GAME_VERSION = ""                # MODE "game": the version folder being trained, e.g. "v2.3" (shown more, scored on)
NEW_VERSION_REPEAT = 2           # MODE "game": GAME_VERSION's pairs shown this many times vs older versions' once
MAX_PER_GAME = 50_000            # MODE "general": pairs taken from each game at most
HF_USER = "anhbui02"
BASE = "Helsinki-NLP/opus-mt-en-vi"
START_FROM = ""                  # "" = BASE; or a model trained earlier, e.g. "anhbui02/screentrans-en-vi-private"
                                 # (a private repo needs the HF_TOKEN secret). It is also what the new model is compared to.
EPOCHS = 0                       # 0 = auto: 2 on open data only, 3 with EXTRA_TSV (early stopping ends it sooner)
LR = 0                           # 0 = auto: 5e-5 on open data only, 2e-5 with EXTRA_TSV (gentle: no forgetting)
BATCH = 64
EVAL_SAMPLES = 500               # open-data dev sentences scored during training (generation is slow)
# ---- with EXTRA_TSV ----
EXTRA_DEV = 300                  # your pairs held out to score the model on YOUR text (never trained on)
EXTRA_REPEAT = 0                 # 0 = auto: your pairs shown 3x per epoch below 5k pairs, 2x below 20k, else 1x
GENERAL_PER_EXTRA = 2.0          # open-data pairs mixed in per pair of yours (rehearsal: keeps general English)
MIN_GENERAL = 20_000             # ...but at least this many
PLACEHOLDER_RATE = 0             # 0 = auto: 0.30 for "general" (learn to KEEP names, not one game's names), else 0.15
                                 # share of pairs copied with a kept name as "[0]": the app's glossary placeholders survive
MAX_GENERAL_DROP = 1.0           # chrF the open-data dev may lose vs START_FROM before the run is flagged
OUT = ""                         # "" = /kaggle/working/<model name> (screentrans-en-vi / -games / -<game>-<version>)
PUSH_TO = "anhbui02/screentrans-en-vi"   # plain HF copy of the trained model: pushed right after training so it is never lost
PRIVATE_PUSH_TO = ""             # EXTRA_TSV models: private HF backup; "" = <HF_USER>/<model name>-private ("-" = none)
APP_MODELS_REPO = "anhbui02/screentrans-models"  # the apps' model list: exported + published here ("" = off)
PRIVATE_MODELS_REPO = "anhbui02/screentrans-models-private"  # EXTRA_TSV models: your PRIVATE model list ("" = off);
                                 # the apps show it with your read-only Hugging Face token (Quản lý model → 🔒)
'''),
    code('''
!pip -q install sacrebleu sentencepiece sacremoses
'''),
    code('''
import sys, subprocess, pathlib
if not pathlib.Path("/kaggle/working/ScreenTrans").exists():
    subprocess.run(["git", "clone", "--depth", "1", REPO, "/kaggle/working/ScreenTrans"], check=True)
sys.path.insert(0, "/kaggle/working/ScreenTrans")
'''),
    code('''
# ---- build the dataset (open corpora only) ----
import ast, json, urllib.request
from pathlib import Path
from training.corpora import CORPORA, build, resolve_url

def fetch_json(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)

def download(corpus, dest):
    url = resolve_url(corpus, fetch_json)
    print("downloading", corpus.name, url)
    urllib.request.urlretrieve(url, dest)
    return dest

# the game sample sentences are the evaluation set: they never enter training
src = Path("/kaggle/working/ScreenTrans/windows/scripts/compare_engines.py").read_text(encoding="utf-8")
SAMPLES = next(ast.literal_eval(n.value) for n in ast.parse(src).body
               if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SAMPLES")
chosen = [c for c in CORPORA if c.name in CORPORA_ON or (ALLOW_SHARE_ALIKE and c.share_alike)]
stats = build(Path("/kaggle/working/data"), chosen, download=download, heldout=set(SAMPLES))
print(stats)
'''),
    code('''
# ---- your data + the training mix, tokenized ----
import datasets
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
from training import extra_data

START = START_FROM or BASE
HF_READ = None
if START_FROM:  # a private repo needs the token
    try:
        from kaggle_secrets import UserSecretsClient
        HF_READ = UserSecretsClient().get_secret("HF_TOKEN")
    except Exception as e:
        print("no HF_TOKEN secret: only a public START_FROM can be loaded", e)
tok = AutoTokenizer.from_pretrained(START, token=HF_READ)

def load_tsv(path):
    rows = [l.rstrip("\\n").split("\\t") for l in open(path, encoding="utf-8") if "\\t" in l]
    return [(r[0], r[1]) for r in rows]

general = load_tsv("/kaggle/working/data/train.tsv")
general_dev = load_tsv("/kaggle/working/data/dev.tsv")[:EVAL_SAMPLES]
if MODE not in ("open", "general", "game"):
    raise SystemExit(f'MODE must be "open", "general" or "game", not {MODE!r}')
if MODE != "open" and not EXTRA_TSV:
    raise SystemExit(f'MODE "{MODE}" trains on your data: set EXTRA_TSV to its folder')
NAME = extra_data.model_name(MODE, GAME, GAME_VERSION, extra=bool(EXTRA_TSV))
OUT = OUT or f"/kaggle/working/{NAME}"
PRIVATE_PUSH_TO = "" if PRIVATE_PUSH_TO == "-" else (PRIVATE_PUSH_TO or f"{HF_USER}/{NAME}-private")
PLACEHOLDER_RATE = PLACEHOLDER_RATE or (0.30 if MODE == "general" else 0.15)
print("model:", NAME, "->", OUT)
extra_stats, mix_stats = {}, {}
if EXTRA_TSV:
    groups = extra_data.read_tree(EXTRA_TSV)
    print("folders:", {"/".join(p for p in k if p) or "(root)": len(v) for k, v in groups.items()})
    if MODE == "open":  # every file as one set, as before
        mine, extra_stats = extra_data.clean([p for ps in groups.values() for p in ps], heldout=set(SAMPLES))
        mine_train, mine_dev = extra_data.split_dev(mine, EXTRA_DEV)
    else:
        mine_train, mine_dev, extra_stats = extra_data.gather(groups, MODE, GAME, GAME_VERSION, set(SAMPLES),
                                                              EXTRA_DEV, NEW_VERSION_REPEAT, MAX_PER_GAME)
        extra_stats["kept"] = len(set(mine_train)) + len(mine_dev)
    print("your data:", extra_stats)
    if extra_stats["kept"] < 200:
        raise SystemExit("fewer than 200 usable pairs in EXTRA_TSV: too few to fine-tune on (see the stats above)")
    repeat = EXTRA_REPEAT or extra_data.auto_repeat(len(set(mine_train)))
    rows, mix_stats = extra_data.mix(mine_train, general, repeat, GENERAL_PER_EXTRA, MIN_GENERAL, PLACEHOLDER_RATE)
    print("training mix:", mix_stats)
else:
    rows, mine_dev = general, []
EPOCHS = EPOCHS or (3 if EXTRA_TSV else 2)
LR = LR or (2e-5 if EXTRA_TSV else 5e-5)

ds = datasets.DatasetDict({"train": datasets.Dataset.from_dict(extra_data.to_columns(rows)),
                           "general": datasets.Dataset.from_dict(extra_data.to_columns(general_dev))})
if mine_dev:
    ds["game"] = datasets.Dataset.from_dict(extra_data.to_columns(mine_dev))
def prep(b):
    x = tok(b["en"], max_length=128, truncation=True)
    x["labels"] = tok(text_target=b["vi"], max_length=128, truncation=True)["input_ids"]
    return x
tds = ds.map(prep, batched=True, remove_columns=["en", "vi"])
print(tds)
'''),
    code('''
# ---- train ----
import numpy as np, sacrebleu
from transformers import DataCollatorForSeq2Seq, Seq2SeqTrainer, Seq2SeqTrainingArguments

model = AutoModelForSeq2SeqLM.from_pretrained(START, token=HF_READ)
def compute_metrics(p):
    preds, labels = p
    preds = np.where(preds != -100, preds, tok.pad_token_id)
    labels = np.where(labels != -100, labels, tok.pad_token_id)
    hyp = tok.batch_decode(preds, skip_special_tokens=True)
    ref = tok.batch_decode(labels, skip_special_tokens=True)
    return {"chrf": sacrebleu.corpus_chrf(hyp, [ref]).score, "bleu": sacrebleu.corpus_bleu(hyp, [ref]).score}

# warmup as a step count: transformers 5 dropped warmup_ratio
import math, torch
from transformers import EarlyStoppingCallback
steps = math.ceil(len(tds["train"]) / (BATCH * max(1, torch.cuda.device_count()))) * EPOCHS
every = max(100, min(2000, steps // 8))  # ~8 checkpoints per run, also for a small mix (a fixed 2000 never evaluated)
evals = {k: tds[k] for k in ("general", "game") if k in tds}
best = "game_chrf" if "game" in evals else "general_chrf"  # with your data: the best checkpoint on YOUR text
args = Seq2SeqTrainingArguments(
    output_dir="/kaggle/working/ckpt", per_device_train_batch_size=BATCH, per_device_eval_batch_size=BATCH,
    learning_rate=LR, num_train_epochs=EPOCHS, warmup_steps=int(steps * 0.05), weight_decay=0.01, fp16=True,
    label_smoothing_factor=0.1,  # less over-confident on a small set: fewer odd word choices
    eval_strategy="steps", eval_steps=every, save_steps=every, save_total_limit=2, logging_steps=max(20, every // 5),
    load_best_model_at_end=True, metric_for_best_model=best, greater_is_better=True,
    predict_with_generate=True, generation_max_length=128, report_to="none",
    disable_tqdm=True, logging_first_step=True,  # plain log lines: a background run (Save & Run All) shows no progress bars
)
trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=tds["train"], eval_dataset=evals,
                         data_collator=DataCollatorForSeq2Seq(tok, model=model), compute_metrics=compute_metrics,
                         callbacks=[EarlyStoppingCallback(early_stopping_patience=3)])  # stops once YOUR score stalls
base_scores = Seq2SeqTrainer(model=AutoModelForSeq2SeqLM.from_pretrained(START, token=HF_READ), args=args,
                             eval_dataset=evals, data_collator=DataCollatorForSeq2Seq(tok),
                             compute_metrics=compute_metrics).evaluate()
print("start model:", base_scores)
trainer.train()
fine_scores = trainer.evaluate()
print("fine-tuned:", fine_scores)
general_drop = base_scores.get("eval_general_chrf", 0) - fine_scores.get("eval_general_chrf", 0)
if "game" in evals:
    print(f"your text: chrF {base_scores.get('eval_game_chrf', 0):.2f} -> {fine_scores.get('eval_game_chrf', 0):.2f}")
print(f"open data: chrF {base_scores.get('eval_general_chrf', 0):.2f} -> {fine_scores.get('eval_general_chrf', 0):.2f}")
if general_drop > MAX_GENERAL_DROP:
    print(f"WARNING: the open-data score dropped {general_drop:.2f} chrF (> {MAX_GENERAL_DROP}): the model is "
          "forgetting general English. Raise GENERAL_PER_EXTRA or lower LR / EXTRA_REPEAT, and check your data.")
'''),
    code('''
# ---- game sentences, side by side (judge by eye: they were never trained on) ----
import torch
base = AutoModelForSeq2SeqLM.from_pretrained(START, token=HF_READ).to(trainer.model.device).eval()
def translate(m, sents):
    x = tok(sents, return_tensors="pt", padding=True, truncation=True).to(m.device)
    with torch.no_grad():
        out = m.generate(**x, num_beams=4, max_length=128)
    return tok.batch_decode(out, skip_special_tokens=True)
for s, a, b in zip(SAMPLES, translate(base, SAMPLES), translate(trainer.model.eval(), SAMPLES)):
    print(f"EN  {s}\\nOLD {a}\\nNEW {b}\\n")
if mine_dev:  # held-out pairs of yours: your translation is the reference
    shown = mine_dev[:15]
    src = [e for e, _ in shown]
    for (e, ref), a, b in zip(shown, translate(base, src), translate(trainer.model.eval(), src)):
        print(f"EN  {e}\\nREF {ref}\\nOLD {a}\\nNEW {b}\\n")
placeholder_test = ["[0], the storm is coming again.", "Ask [0] where [1] went.", "Your [0] is low."]
for s, b in zip(placeholder_test, translate(trainer.model.eval(), placeholder_test)):
    print(f"PLACEHOLDER  {s}  ->  {b}")  # "[0]" / "[1]" must come out unchanged
'''),
    code('''
# ---- save (+ licenses, a model card and training metadata) ----
import datetime, shutil
trainer.save_model(OUT)
tok.save_pretrained(OUT)
shutil.copy("/kaggle/working/data/DATA_LICENSES.md", OUT)
private = bool(EXTRA_TSV)
license_line = "cc-by-sa-4.0" if ALLOW_SHARE_ALIKE else "apache-2.0"
Path(OUT, "README.md").write_text(f"""---
license: {license_line}
language: [en, vi]
base_model: {BASE}
---
# {NAME}

`{BASE}` (Helsinki-NLP / OPUS-MT, Tiedemann & Thottingal 2020) fine-tuned for game dialogue in ScreenTrans
{f"(game: {GAME} {GAME_VERSION})".strip() if MODE == "game" else "(every game)" if MODE == "general" else ""}
on openly licensed data listed in DATA_LICENSES.md.
{"**PRIVATE: trained with private data (LLM-generated / game text) — do not publish publicly.**" if private else ""}
""", encoding="utf-8")
# what went into this model: kept next to the weights (and inside the zip / HF backup)
metadata = {
    "name": NAME, "mode": MODE, "game": GAME, "game_version": GAME_VERSION,
    "base_model": BASE, "start_from": START, "private": private, "extra_tsv": EXTRA_TSV,
    "extra_pairs": extra_stats.get("kept", 0), "extra_stats": extra_stats, "mix": mix_stats,
    "corpora": CORPORA_ON, "allow_share_alike": ALLOW_SHARE_ALIKE,
    "epochs": EPOCHS, "lr": LR, "eval_samples": EVAL_SAMPLES, "extra_dev": len(mine_dev),
    "general_drop": general_drop,
    "base_scores": base_scores, "fine_scores": fine_scores,
    "trained_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
Path(OUT, "training_metadata.json").write_text(json.dumps(metadata, indent=2, default=str), encoding="utf-8")
shutil.make_archive(f"/kaggle/working/{NAME}", "zip", OUT)
print("saved", OUT, "and", f"/kaggle/working/{NAME}.zip")
if private:  # never in the apps' public list: export on your PC under its own id, then add it in the app
    print(f"""On your PC (unzip {NAME}.zip to D:\\\\models\\\\{NAME}):
  python -m models.export ct2  screentrans-en-vi --hf-id D:\\\\models\\\\{NAME} --name {NAME}   (Windows)
  python -m models.export onnx screentrans-en-vi --hf-id D:\\\\models\\\\{NAME} --name {NAME}   (Android)
Then Windows: Cài đặt → Quản lý model → Thêm từ thư mục… → models\\\\out\\\\{NAME}-ct2""")
'''),
    code('''
# ---- publish the trained model to Hugging Face (backup: ONNX/CT2 can be re-exported from it any time) ----
# open data only -> PUSH_TO (public); with EXTRA_TSV -> PRIVATE_PUSH_TO (always a private repo, never the apps)
target = PRIVATE_PUSH_TO if EXTRA_TSV else PUSH_TO
if target:
    from huggingface_hub import HfApi
    from kaggle_secrets import UserSecretsClient
    api = HfApi(token=UserSecretsClient().get_secret("HF_TOKEN"))
    api.create_repo(target, exist_ok=True, private=bool(EXTRA_TSV))
    api.upload_folder(folder_path=OUT, repo_id=target)
    print("published https://huggingface.co/" + target + (" (private)" if EXTRA_TSV else ""))
elif EXTRA_TSV:
    print("no backup: set PRIVATE_PUSH_TO to keep a private HF copy of this model")
'''),
    code('''
# ---- publish to your private model list: export (Windows + Android) under the model's own name ----
# docs/superpowers/specs/2026-11-25-private-model-list-design.md: only models trained with EXTRA_TSV (game text / LLM
# data), only when better than the start model, never to a public repo (--private refuses one)
import datetime, os, subprocess, sys
REPO_DIR = "/kaggle/working/ScreenTrans"
key = "eval_game_chrf" if "eval_game_chrf" in fine_scores else "eval_general_chrf"
better_private = fine_scores.get(key, 0) > base_scores.get(key, 0)
label = (f"{GAME} {GAME_VERSION} (riêng tư)".replace("  ", " ") if MODE == "game" else
         "Model chung các game (riêng tư)" if MODE == "general" else "Model của bạn (riêng tư)")
token = ""
if PRIVATE_MODELS_REPO and EXTRA_TSV and better_private:
    try:
        from kaggle_secrets import UserSecretsClient
        token = UserSecretsClient().get_secret("HF_TOKEN")
    except Exception as e:
        print("no HF_TOKEN secret (Add-ons → Secrets, a write token):", e)

def sh(*args, check=True):
    print("$", " ".join(args))
    return subprocess.run(list(args), cwd=REPO_DIR, check=check).returncode

if not PRIVATE_MODELS_REPO:
    print("PRIVATE_MODELS_REPO is empty: not added to your private model list")
elif not EXTRA_TSV:
    print("open data only: this model goes to the public list (next cell), not the private one")
elif not better_private:
    print(f"not added to your private list: {key} {fine_scores.get(key, 0):.2f} is not above the start model's "
          f"{base_scores.get(key, 0):.2f}")
elif token:
    from huggingface_hub import HfApi, hf_hub_download
    sh(sys.executable, "-m", "pip", "-q", "install", "ctranslate2", "sentencepiece", "sacremoses")
    sh(sys.executable, "-m", "models.export", "ct2", "screentrans-en-vi", "--hf-id", OUT, "--name", NAME)
    sh(sys.executable, "-m", "pip", "-q", "uninstall", "-y", "diffusers", check=False)  # see the next cell
    onnx_ok = (sh(sys.executable, "-m", "pip", "-q", "install", "optimum[onnxruntime]", "onnx", check=False) == 0
               and sh(sys.executable, "-m", "pip", "-q", "uninstall", "-y", "diffusers", check=False) == 0
               and sh(sys.executable, "-m", "models.export", "onnx", "screentrans-en-vi", "--hf-id", OUT, "--name", NAME,
                      check=False) == 0)
    if not onnx_ok:
        print("ONNX export failed: only the Windows model is added this time")
    # the first upload starts the list; an existing list that cannot be read stops here (never replace it)
    merge = []
    api = HfApi(token=token)
    try:  # only "repository not found" means a first upload; a wrong token / network error stops here
        api.repo_info(PRIVATE_MODELS_REPO)
        exists = api.file_exists(PRIVATE_MODELS_REPO, "manifest.json")
    except Exception as e:
        if type(e).__name__ != "RepositoryNotFoundError":
            raise
        exists = False
    if exists:
        merge = ["--merge-from", hf_hub_download(PRIVATE_MODELS_REPO, "manifest.json", token=token,
                                                 force_download=True)]
    version = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M")
    subprocess.run([sys.executable, "-m", "models.manifest", "--version", version, "--stage", "/kaggle/working/hf-private",
                    "--only", NAME, *merge, "--upload", PRIVATE_MODELS_REPO, "--private",
                    "--license", f"{NAME}=private", "--label", f"{NAME}={label}", "--yes"],
                   cwd=REPO_DIR, check=True, env={**os.environ, "HF_TOKEN": token})
    print(f"added {NAME} ({version}) to {PRIVATE_MODELS_REPO}: open the app → Quản lý model (🔒) to download it")
'''),
    code('''
# ---- publish to the apps: export CTranslate2 (Windows) + ONNX (Android), upload with a new version ----
import datetime, os, subprocess, sys
REPO_DIR = "/kaggle/working/ScreenTrans"
MANIFEST = f"https://huggingface.co/{APP_MODELS_REPO}/resolve/main/manifest.json"
better = fine_scores.get("eval_general_chrf", 0) > base_scores.get("eval_general_chrf", 0)
token = ""
if APP_MODELS_REPO and not EXTRA_TSV and better:
    try:
        from kaggle_secrets import UserSecretsClient
        token = UserSecretsClient().get_secret("HF_TOKEN")
    except Exception as e:
        print("no HF_TOKEN secret (Add-ons → Secrets, a write token):", e)

def sh(*args, check=True):
    print("$", " ".join(args))
    return subprocess.run(list(args), cwd=REPO_DIR, check=check).returncode

if not APP_MODELS_REPO:
    print("APP_MODELS_REPO is empty: not published to the apps")
elif EXTRA_TSV:
    print("not published to the apps: this model used private (LLM-generated) data")
elif ALLOW_SHARE_ALIKE:
    print("not published to the apps: share-alike data (CC BY-SA) — the app's model list says apache-2.0")
elif not better:
    print(f"not published: chrF {fine_scores.get('eval_general_chrf', 0):.2f} is not above the start model's "
          f"{base_scores.get('eval_general_chrf', 0):.2f}")
elif token:
    sh(sys.executable, "-m", "pip", "-q", "install", "ctranslate2", "sentencepiece", "sacremoses")
    sh(sys.executable, "-m", "models.export", "ct2", "screentrans-en-vi", "--hf-id", OUT)
    # ONNX needs optimum: if this Kaggle image's libraries do not fit, Windows still gets the model
    # Kaggle's preinstalled diffusers needs a newer huggingface-hub than optimum allows and optimum imports it:
    # uninstall it (not used here) before installing optimum
    sh(sys.executable, "-m", "pip", "-q", "uninstall", "-y", "diffusers", check=False)
    onnx_ok = (sh(sys.executable, "-m", "pip", "-q", "install", "optimum[onnxruntime]", "onnx", check=False) == 0
               and sh(sys.executable, "-m", "pip", "-q", "uninstall", "-y", "diffusers", check=False) == 0
               and sh(sys.executable, "-m", "models.export", "onnx", "screentrans-en-vi", "--hf-id", OUT, check=False) == 0)
    if not onnx_ok:
        print("ONNX export failed: only the Windows model is published this time")
    version = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M")
    subprocess.run([sys.executable, "-m", "models.manifest", "--version", version, "--stage", "/kaggle/working/hf",
                    "--only", "screentrans-en-vi", "--merge-from", MANIFEST, "--upload", APP_MODELS_REPO, "--yes"],
                   cwd=REPO_DIR, check=True, env={**os.environ, "HF_TOKEN": token})
    print(f"published version {version}: the apps list it in Settings → Model (Có bản mới)")
'''),
]


def main() -> None:
    nb = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                       "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    OUT.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
