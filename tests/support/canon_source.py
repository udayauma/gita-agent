"""An invented canon source for tests: the right shape, none of the real text.

Mirrors the quirks of the real files: ids and numbers are sometimes strings, the
translation file mixes languages and translators, and translations begin with a
verse-number prefix in one of three forms.
"""

import json
from pathlib import Path
from typing import Any

from gita.canon.chapters import CHAPTERS

TRANSLATOR = "Test Translator"
OTHER_TRANSLATOR = "Other Translator"
PREFIX_FORMS = ("{c}.{v} ", "{c}.{v}. ", "{c}.{v}.  ")


def sanskrit(chapter: int, verse: int) -> str:
    return f"(invented sanskrit {chapter}.{verse})।।{chapter}.{verse}।।\n "


def original_translation(chapter: int, verse: int) -> str:
    return f"Invented translation of {chapter}.{verse}, with thy archaic forms kept."


def verse_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    verse_id = 0
    for chapter in CHAPTERS:
        for verse in range(1, chapter.verses + 1):
            verse_id += 1
            as_text = verse_id == 1  # the real first record uses strings
            records.append(
                {
                    "id": str(verse_id) if as_text else verse_id,
                    "chapter_number": str(chapter.number) if as_text else chapter.number,
                    "verse_number": str(verse) if as_text else verse,
                    "text": sanskrit(chapter.number, verse),
                    "transliteration": f"(invented transliteration {chapter.number}.{verse})\n",
                    "word_meanings": f"(invented gloss {chapter.number}.{verse})\n",
                }
            )
    return records


def translation_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for record in verse_records():
        verse_id = int(record["id"])
        chapter, verse = int(record["chapter_number"]), int(record["verse_number"])
        prefix = PREFIX_FORMS[verse_id % len(PREFIX_FORMS)].format(c=chapter, v=verse)
        records.append(
            {
                "authorName": TRANSLATOR,
                "lang": "english",
                "verse_id": verse_id,
                "description": prefix + original_translation(chapter, verse) + " \n",
            }
        )
        records.append(
            {
                "authorName": OTHER_TRANSLATOR,
                "lang": "english",
                "verse_id": verse_id,
                "description": f"{chapter}.{verse} (another translator's invented text)",
            }
        )
        records.append(
            {
                "authorName": TRANSLATOR,
                "lang": "hindi",
                "verse_id": str(verse_id),
                "description": f"।।{chapter}.{verse}।। (invented hindi text)",
            }
        )
    return records


def write_source(
    dest: Path,
    verses: list[dict[str, Any]] | None = None,
    translations: list[dict[str, Any]] | None = None,
) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "verse.json").write_text(
        json.dumps(verse_records() if verses is None else verses, ensure_ascii=False),
        encoding="utf-8",
    )
    (dest / "translation_old.json").write_text(
        json.dumps(
            translation_records() if translations is None else translations, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    return dest
