"""The canon loader (docs/content_spec.md section 2). All verse text here is invented."""

import hashlib
import json
from pathlib import Path

import pytest

from gita.canon import CANON_COMMIT, CHAPTERS, CanonError, build_snapshot, read_snapshot
from gita.canon import source as canon_source
from gita.canon.chapters import TOTAL_VERSES
from gita.canon.loader import clean_translation, write_snapshot
from gita.models import VerseRef
from tests.support.canon_source import (
    TRANSLATOR,
    original_translation,
    sanskrit,
    translation_records,
    verse_records,
    write_source,
)


class TestChapters:
    def test_eighteen_chapters_and_701_verses(self) -> None:
        assert [chapter.number for chapter in CHAPTERS] == list(range(1, 19))
        assert TOTAL_VERSES == 701


class TestCleanTranslation:
    @pytest.mark.parametrize(
        "raw",
        [
            "2.47 Thy right is to work only.",
            "2.47. Thy right is to work only.",
            " 2.47.  Thy right is to work only. \n",
        ],
    )
    def test_strips_each_prefix_form_and_trims(self, raw: str) -> None:
        assert clean_translation(raw) == "Thy right is to work only."

    def test_leaves_text_without_a_prefix_alone(self) -> None:
        assert clean_translation("Thy right is to work only.") == "Thy right is to work only."

    def test_strips_only_the_leading_prefix(self) -> None:
        assert clean_translation("2.47 See also 2.48 below.") == "See also 2.48 below."

    def test_keeps_archaic_forms_and_source_slips(self) -> None:
        assert clean_translation("18.66 I sahll free thee") == "I sahll free thee"


class TestBuildSnapshot:
    def test_builds_every_verse_in_order(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
        assert len(snapshot.verses) == 701
        assert snapshot.verses[0].ref == VerseRef(chapter=1, verse=1)
        assert snapshot.verses[-1].ref == VerseRef(chapter=18, verse=78)
        assert list(snapshot.verses) == sorted(snapshot.verses, key=lambda verse: verse.ref)
        assert snapshot.canon_commit == CANON_COMMIT

    def test_uses_only_the_chosen_translators_english(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
        verse = snapshot.get(VerseRef(chapter=2, verse=47))
        assert verse.translation == original_translation(2, 47)
        assert verse.translator == TRANSLATOR

    def test_accepts_numbers_stored_as_text(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
        assert snapshot.get(VerseRef(chapter=1, verse=1)).translation == original_translation(1, 1)

    def test_sanskrit_is_copied_without_modification(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
        assert snapshot.get(VerseRef(chapter=2, verse=47)).sanskrit == sanskrit(2, 47)

    def test_never_reads_the_machine_rewritten_file(self, tmp_path: Path) -> None:
        source = write_source(tmp_path)
        (source / "translation.json").write_text("this is not json and must never be opened")
        build_snapshot(source, translator=TRANSLATOR)
        assert "translation.json" not in canon_source.SOURCE_FILES

    def test_unknown_translator_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(CanonError, match="no English translations"):
            build_snapshot(write_source(tmp_path), translator="Nobody")

    def test_missing_translation_is_an_error(self, tmp_path: Path) -> None:
        translations = [
            entry
            for entry in translation_records()
            if not (entry["authorName"] == TRANSLATOR and int(entry["verse_id"]) == 94)
        ]
        with pytest.raises(CanonError, match="has no"):
            build_snapshot(write_source(tmp_path, translations=translations), translator=TRANSLATOR)

    def test_duplicate_translation_is_an_error(self, tmp_path: Path) -> None:
        translations = translation_records()
        translations.append(dict(translations[0]))
        with pytest.raises(CanonError, match="two"):
            build_snapshot(write_source(tmp_path, translations=translations), translator=TRANSLATOR)

    def test_translation_that_is_only_a_prefix_is_an_error(self, tmp_path: Path) -> None:
        translations = translation_records()
        translations[0] = {**translations[0], "description": "1.1 "}
        with pytest.raises(CanonError, match="empty"):
            build_snapshot(write_source(tmp_path, translations=translations), translator=TRANSLATOR)

    def test_missing_verse_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(CanonError, match="chapter 18"):
            build_snapshot(
                write_source(tmp_path, verses=verse_records()[:-1]), translator=TRANSLATOR
            )

    def test_source_that_is_not_a_list_is_an_error(self, tmp_path: Path) -> None:
        source = write_source(tmp_path)
        (source / "verse.json").write_text("{}")
        with pytest.raises(CanonError, match="not a list"):
            build_snapshot(source, translator=TRANSLATOR)


class TestSnapshotFile:
    def test_same_source_gives_the_same_bytes(self, tmp_path: Path) -> None:
        first = build_snapshot(write_source(tmp_path / "a"), translator=TRANSLATOR)
        second = build_snapshot(write_source(tmp_path / "b"), translator=TRANSLATOR)
        assert first.to_json() == second.to_json()

    def test_round_trips_through_the_file(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path / "src"), translator=TRANSLATOR)
        path = tmp_path / "out" / "canon.json"
        write_snapshot(snapshot, path)
        assert read_snapshot(path) == snapshot
        assert "(invented sanskrit 2.47)" in path.read_text(encoding="utf-8")

    def test_unknown_verse_lookup_raises(self, tmp_path: Path) -> None:
        snapshot = build_snapshot(write_source(tmp_path), translator=TRANSLATOR)
        with pytest.raises(KeyError):
            snapshot.get(VerseRef(chapter=1, verse=48))


class TestFetchSource:
    @pytest.fixture
    def pinned(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
        contents = {name: json.dumps([name]).encode() for name in ("verse.json", "extra.json")}
        monkeypatch.setattr(
            canon_source,
            "SOURCE_FILES",
            {
                name: (f"data/{name}", hashlib.sha256(data).hexdigest())
                for name, data in contents.items()
            },
        )
        return contents

    def test_downloads_and_verifies_each_file(
        self, tmp_path: Path, pinned: dict[str, bytes]
    ) -> None:
        requested: list[str] = []

        def download(url: str) -> bytes:
            requested.append(url)
            return pinned[url.rsplit("/", 1)[-1]]

        canon_source.fetch_source(tmp_path, download=download)
        assert (tmp_path / "verse.json").read_bytes() == pinned["verse.json"]
        assert all(CANON_COMMIT in url for url in requested)
        assert len(requested) == 2

    def test_skips_files_already_present_and_correct(
        self, tmp_path: Path, pinned: dict[str, bytes]
    ) -> None:
        for name, data in pinned.items():
            (tmp_path / name).write_bytes(data)

        def download(url: str) -> bytes:
            raise AssertionError("nothing should be downloaded")

        canon_source.fetch_source(tmp_path, download=download)

    def test_rejects_content_that_does_not_match_the_pin(
        self, tmp_path: Path, pinned: dict[str, bytes]
    ) -> None:
        with pytest.raises(canon_source.SourceError, match="does not match"):
            canon_source.fetch_source(tmp_path, download=lambda url: b"tampered")
        assert not (tmp_path / "verse.json").exists()

    def test_rejects_a_local_file_that_was_altered(
        self, tmp_path: Path, pinned: dict[str, bytes]
    ) -> None:
        (tmp_path / "verse.json").write_bytes(b"edited by hand")
        with pytest.raises(canon_source.SourceError):
            canon_source.fetch_source(tmp_path, download=lambda url: pinned["extra.json"])
