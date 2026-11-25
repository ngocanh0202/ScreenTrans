"""Export translation models for the apps.

Usage:
  python -m models.export ct2 <key>    -> models/out/<key>-ct2/   (Windows, CTranslate2 int8)
  python -m models.export onnx <key>   -> models/out/<key>-onnx/  (Android, ONNX int8)
  ... --hf-id <repo or folder> --name <id>   a fine-tune under its own id -> models/out/<id>-ct2|onnx/
      (per-game models: the apps key their translation cache by this id, so two fine-tunes never share one)
"""
import argparse
import json
import re
from pathlib import Path

from models.registry import MODELS

OUT = Path(__file__).parent / "out"


META_FILE = "screentrans_model.json"


def check_name(name: str) -> str:
    """A model id usable as a folder name and as an app model id."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name or ""):
        raise ValueError(f"bad model name {name!r}: letters, digits, '.', '_' and '-' only")
    return name


def out_dir(key: str, fmt: str, name: str | None = None) -> Path:
    return OUT / f"{check_name(name) if name else key}-{fmt}"


def model_meta(key: str, fmt: str, name: str | None = None) -> dict:
    """Metadata the apps read next to the model files; `name` gives a fine-tune its own id."""
    spec = MODELS[key]
    return {"id": name or key, "kind": spec.kind, "format": fmt, "src_lang": spec.src_lang,
            "tgt_prefix": spec.tgt_prefix}


def write_meta(out_dir: Path, key: str, fmt: str, name: str | None = None) -> None:
    (out_dir / META_FILE).write_text(json.dumps(model_meta(key, fmt, name), indent=1) + "\n", encoding="utf-8")


def export_ct2(key: str, hf_id: str | None = None, name: str | None = None) -> Path:
    import ctranslate2
    from models.registry import spec_for
    from models.verify import load_tokenizer

    spec = spec_for(key, hf_id)
    target = out_dir(key, "ct2", name)
    ctranslate2.converters.TransformersConverter(spec.hf_id).convert(
        str(target), quantization="int8", force=True
    )
    load_tokenizer(spec).save_pretrained(str(target))
    return target


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("backend", choices=["ct2", "onnx"])
    ap.add_argument("key", choices=list(MODELS))
    ap.add_argument("--hf-id", help="read the model from this Hugging Face repo or local folder (a fine-tuned model)")
    ap.add_argument("--name", help="the exported model's own id, e.g. screentrans-reverse1999-v2-3 (per-game models)")
    args = ap.parse_args()
    if args.name:
        check_name(args.name)
    if args.backend == "ct2":
        out = export_ct2(args.key, args.hf_id, args.name)
    else:
        from models.onnx_export import export_onnx

        out = export_onnx(args.key, args.hf_id, args.name)
    write_meta(out, args.key, args.backend, args.name)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6
    print(f"Exported {args.name or args.key} -> {out} ({size:.0f} MB)")


if __name__ == "__main__":
    main()
