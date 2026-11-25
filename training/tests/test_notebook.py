"""The Kaggle notebook is generated from training/make_finetune_notebook.py and its code cells compile."""
import json
from pathlib import Path

NB = Path(__file__).resolve().parents[1] / "kaggle_finetune.ipynb"


def test_notebook_is_up_to_date_and_cells_compile():
    from training.make_finetune_notebook import CELLS

    nb = json.loads(NB.read_text(encoding="utf-8"))
    assert nb["cells"] == CELLS  # regenerate with: python training/make_finetune_notebook.py
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            src = "".join(cell["source"])
            compile("\n".join("pass" if l.lstrip().startswith("!") else l for l in src.splitlines()), "cell", "exec")


def test_notebook_uses_only_catalogued_open_corpora():
    from training.corpora import CORPORA

    src = "".join("".join(c["source"]) for c in json.loads(NB.read_text(encoding="utf-8"))["cells"])
    names = {c.name for c in CORPORA}
    assert all(n in names for n in ["ALT", "Tatoeba", "translatewiki", "ELRC_2922", "NLLB", "ParaCrawl-Bonus"])
    for banned in ("PhoMT", "TED2020", "QED", "OpenSubtitles"):
        assert banned not in src


def test_private_models_are_backed_up_to_a_private_repo_only():
    """With EXTRA_TSV the model goes to PRIVATE_PUSH_TO (created private), never to the public PUSH_TO."""
    from training.make_finetune_notebook import CELLS

    cell = next("".join(c["source"]) for c in CELLS if "publish the trained model" in "".join(c["source"]))
    assert "target = PRIVATE_PUSH_TO if EXTRA_TSV else PUSH_TO" in cell
    assert "private=bool(EXTRA_TSV)" in cell
    settings = next("".join(c["source"]) for c in CELLS if "PRIVATE_PUSH_TO = " in "".join(c["source"]))
    assert "APP_MODELS_REPO" not in settings.split("PRIVATE_PUSH_TO = ")[1].splitlines()[0]


def test_save_cell_writes_training_metadata():
    """The saved model carries what went into it (base model, EXTRA_TSV, scores) next to the weights."""
    from training.make_finetune_notebook import CELLS

    cell = next("".join(c["source"]) for c in CELLS if "save (+ licenses" in "".join(c["source"]))
    assert "training_metadata.json" in cell
    for key in ('"base_model"', '"extra_tsv"', '"extra_pairs"', '"base_scores"', '"fine_scores"'):
        assert key in cell


def test_publishing_to_the_apps_is_guarded():
    """Only a model better than the base one, never with private LLM data or share-alike data, needs a token."""
    from training.make_finetune_notebook import CELLS

    cell = next("".join(c["source"]) for c in CELLS if "publish to the apps" in "".join(c["source"]))
    order = [cell.index(s) for s in ("elif EXTRA_TSV:", "elif ALLOW_SHARE_ALIKE:", "elif not better:", "elif token:")]
    assert order == sorted(order)
    assert '"--only", "screentrans-en-vi"' in cell and '"--merge-from", MANIFEST' in cell


def test_your_data_is_cleaned_mixed_and_scored_on_its_own_dev_set():
    """EXTRA_TSV: cleaned (no eval leak), held-out dev, rehearsal mix, gentle LR, early stopping on YOUR score,
    and a warning when general English is forgotten."""
    from training.make_finetune_notebook import CELLS

    src = "\n".join("".join(c["source"]) for c in CELLS)
    for needle in ("extra_data.read_tree(EXTRA_TSV)", "heldout=set(SAMPLES))", "set(SAMPLES),",
                   "extra_data.split_dev(mine, EXTRA_DEV)", "extra_data.mix(", "LR = LR or (2e-5 if EXTRA_TSV",
                   'best = "game_chrf" if "game" in evals', "EarlyStoppingCallback", "label_smoothing_factor",
                   "general_drop > MAX_GENERAL_DROP", 'fine_scores.get("eval_general_chrf", 0) > '):
        assert needle in src, needle
    assert "eval_steps=2000" not in src  # a small mix would never be evaluated


def test_per_game_modes_name_and_privacy():
    """MODE general / game read <root>/<game>/<version>, name the model after it, back it up privately only."""
    from training.make_finetune_notebook import CELLS

    src = "\n".join("".join(c["source"]) for c in CELLS)
    for needle in ('MODE = "open"', "extra_data.gather(groups, MODE, GAME, GAME_VERSION", "NAME = extra_data.model_name(",
                   'PRIVATE_PUSH_TO or f"{HF_USER}/{NAME}-private"', 'shutil.make_archive(f"/kaggle/working/{NAME}"',
                   "--name {NAME}", '0.30 if MODE == "general"'):
        assert needle in src, needle
    assert 'raise SystemExit(f\'MODE "{MODE}" trains on your data' in src  # general / game need EXTRA_TSV


def test_private_publish_merge_rule():
    """Private fine-tunes go to the private model list: only when better than the start model, merged with the
    existing private manifest (read with the token) only when it exists, uploaded with --private."""
    from training.make_finetune_notebook import CELLS

    cell = next("".join(c["source"]) for c in CELLS if "publish to your private model list" in "".join(c["source"]))
    order = [cell.index(s) for s in ("if not PRIVATE_MODELS_REPO:", "elif not EXTRA_TSV:", "elif not better_private:",
                                     "elif token:")]
    assert order == sorted(order)
    for needle in ('"eval_game_chrf" if "eval_game_chrf" in fine_scores else "eval_general_chrf"',
                   "file_exists(PRIVATE_MODELS_REPO, \"manifest.json\")", "hf_hub_download(", '"--private"',
                   "repo_info(PRIVATE_MODELS_REPO)", '"RepositoryNotFoundError"',
                   '"--license", f"{NAME}=private"', '"--name", NAME', '"--only", NAME', '"--label"'):
        assert needle in cell, needle
    settings = next("".join(c["source"]) for c in CELLS if "# ---- settings ----" in "".join(c["source"]))
    assert 'PRIVATE_MODELS_REPO = "anhbui02/screentrans-models-private"' in settings
