"""M-5 at the canon stage: what the loader stores is what the source says.

The Sanskrit, transliteration and word meanings are byte-identical to the source
record. The translation is the translator's original text with only the leading
verse number and surrounding whitespace removed. Nothing is rewritten, normalised
or "corrected", and no model is involved.

This file is a fidelity test (docs/mvp_spec.md section 9.4): strengthen it freely,
weaken it only by the owner's decision. All verse text here is invented.
"""

import ast
from pathlib import Path

from gita.canon import build_snapshot
from tests.support.canon_source import (
    TRANSLATOR,
    translation_records,
    verse_records,
    write_source,
)

CANON_PACKAGE = Path(__file__).resolve().parents[2] / "gita" / "canon"

# Anything that could reach a model has no business in the canon package.
FORBIDDEN_IMPORTS = ("google", "vertexai", "openai", "anthropic", "gita.compose", "gita.ingest")


def test_verse_fields_are_byte_identical_to_the_source(tmp_path: Path) -> None:
    snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
    source = {
        (int(record["chapter_number"]), int(record["verse_number"])): record
        for record in verse_records()
    }
    assert len(snapshot.verses) == len(source)
    for verse in snapshot.verses:
        record = source[(verse.ref.chapter, verse.ref.verse)]
        assert verse.sanskrit == record["text"]
        assert verse.transliteration == record["transliteration"]
        assert verse.word_meanings == record["word_meanings"]


def test_translation_is_the_original_minus_only_its_verse_number(tmp_path: Path) -> None:
    snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
    originals = {
        int(entry["verse_id"]): str(entry["description"])
        for entry in translation_records()
        if entry["authorName"] == TRANSLATOR and entry["lang"] == "english"
    }
    for verse_id, verse in enumerate(snapshot.verses, start=1):
        original = originals[verse_id]
        assert verse.translation == verse.translation.strip()
        assert original.strip().endswith(verse.translation)
        removed = original.strip()[: -len(verse.translation)]
        assert removed.strip().rstrip(".") == str(verse.ref)


def test_canon_package_imports_nothing_that_could_reach_a_model() -> None:
    for path in CANON_PACKAGE.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(FORBIDDEN_IMPORTS), f"{path.name} imports {name}"
