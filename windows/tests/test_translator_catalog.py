"""One list of translators with their state (rules: shared/fixtures/translator_catalog; Kotlin passes them too)."""
import json
from pathlib import Path

import pytest

from app.model_catalog import ModelRow
from app.translate.catalog import OfflineProvider, OnlineProvider, build_catalog

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "translator_catalog" / "cases.json")
                   .read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_catalog(case):
    rows = [ModelRow(r["id"], r["label"], r["status"], None, None, r["download"], False, False)
            for r in case["model_rows"]]
    items = build_catalog(
        model_rows=rows,
        offline=[OfflineProvider(o["provider"], o["label"], o["installed"], o["size"]) for o in case["offline"]],
        online=[OnlineProvider(o["provider"], o["label"], o["has_key"], o["needs_url"], o["has_url"])
                for o in case["online"]],
        downloading=case["downloading"], failed=set(case["failed"]),
        choices={mode: tuple(choice) for mode, choice in case["choices"].items()} if case["choices"] else None)
    assert [[i.provider, i.model, i.group, i.label, i.status] for i in items] == case["expected"]
