"""Build the canon snapshot from the pinned source files.

The rules (docs/content_spec.md sections 2.2 and 2.4), and nothing else:

* verse text, transliteration and word meanings are copied without modification;
* translations come only from ``translation_old.json`` (the translators' originals);
* only English entries by the chosen translator are kept;
* the leading verse-number prefix is stripped and surrounding whitespace trimmed;
* the result is stored verbatim, archaic forms and source slips included.

No model is involved anywhere in this module (M-5).
"""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import Field

from gita.canon.chapters import CHAPTERS, TOTAL_VERSES
from gita.canon.source import CANON_COMMIT
from gita.files import write_atomically
from gita.models import Record, Verse, VerseRef

DEFAULT_TRANSLATOR = "Swami Sivananda"

# "2.47 ", "2.47. " or "2.47.  " at the start of a translation.
VERSE_NUMBER_PREFIX = re.compile(r"^\s*\d+\.\d+\.?\s*")


class CanonError(ValueError):
    """The source files do not form a complete, unambiguous canon."""


class CanonSnapshot(Record):
    """Every verse with one named translation, tied to the commit it came from."""

    canon_commit: str = Field(min_length=7)
    translator: str = Field(min_length=1)
    verses: tuple[Verse, ...]

    def get(self, ref: VerseRef) -> Verse:
        for verse in self.verses:
            if verse.ref == ref:
                return verse
        raise KeyError(str(ref))

    def find(self, ref: VerseRef) -> Verse | None:
        """The verse, or ``None`` if the canon has no such verse."""
        for verse in self.verses:
            if verse.ref == ref:
                return verse
        return None

    def to_json(self) -> str:
        """Stable text form: the same source always produces the same bytes."""
        return (
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=1, sort_keys=True)
            + "\n"
        )


def clean_translation(text: str) -> str:
    """Strip the verse-number prefix and surrounding whitespace. Nothing else."""
    return VERSE_NUMBER_PREFIX.sub("", text, count=1).strip()


def _read(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise CanonError(f"{path.name} is not a list of records")
    return data


def _translations(source_dir: Path, translator: str) -> dict[int, str]:
    by_verse_id: dict[int, str] = {}
    for entry in _read(source_dir / "translation_old.json"):
        if entry.get("lang") != "english" or entry.get("authorName") != translator:
            continue
        verse_id = int(entry["verse_id"])
        if verse_id in by_verse_id:
            raise CanonError(f"two {translator} translations for verse id {verse_id}")
        text = clean_translation(str(entry["description"]))
        if not text:
            raise CanonError(f"empty {translator} translation for verse id {verse_id}")
        by_verse_id[verse_id] = text
    return by_verse_id


def build_snapshot(
    source_dir: Path,
    translator: str = DEFAULT_TRANSLATOR,
    canon_commit: str = CANON_COMMIT,
) -> CanonSnapshot:
    translations = _translations(source_dir, translator)
    if not translations:
        raise CanonError(f"no English translations by {translator!r} in the source")

    verses: list[Verse] = []
    for record in _read(source_dir / "verse.json"):
        verse_id = int(record["id"])
        ref = VerseRef(chapter=int(record["chapter_number"]), verse=int(record["verse_number"]))
        if verse_id not in translations:
            raise CanonError(f"verse {ref} has no {translator} translation")
        verses.append(
            Verse(
                ref=ref,
                sanskrit=str(record["text"]),
                transliteration=str(record["transliteration"]),
                word_meanings=str(record.get("word_meanings", "")),
                translation=translations[verse_id],
                translator=translator,
            )
        )
    verses.sort(key=lambda verse: verse.ref)
    _check_complete(verses)
    return CanonSnapshot(canon_commit=canon_commit, translator=translator, verses=tuple(verses))


def _check_complete(verses: list[Verse]) -> None:
    """Every chapter has exactly its verses, numbered from one, with none repeated."""
    by_chapter: dict[int, list[int]] = {}
    for verse in verses:
        by_chapter.setdefault(verse.ref.chapter, []).append(verse.ref.verse)
    for chapter in CHAPTERS:
        numbers = by_chapter.get(chapter.number, [])
        if numbers != list(range(1, chapter.verses + 1)):
            raise CanonError(
                f"chapter {chapter.number} should have verses 1 to {chapter.verses}, "
                f"found {len(numbers)}"
            )
    if len(verses) != TOTAL_VERSES:
        raise CanonError(f"expected {TOTAL_VERSES} verses, found {len(verses)}")


def write_snapshot(snapshot: CanonSnapshot, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, snapshot.to_json().encode("utf-8"))


def read_snapshot(path: Path) -> CanonSnapshot:
    return CanonSnapshot.model_validate_json(path.read_text(encoding="utf-8"))
