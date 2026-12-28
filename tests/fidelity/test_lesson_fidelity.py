"""M-5, M-7 and M-8 at the composition stage.

* M-5: the verse in a lesson is the canon's, byte for byte, whatever the model returns.
* M-7: the teacher section exists only when it is drawn from a stored, usable passage,
  and cites that passage; otherwise the lesson is canon-only and says so.
* M-8: only "What it means" and "A question to carry" are generated; they are labelled,
  and nothing that fails validation ever becomes a lesson.

This file is a fidelity test (docs/mvp_spec.md section 9.4): strengthen it freely,
weaken it only by the owner's decision. All text here is invented.
"""

import html

import pytest

from gita.compose.lesson import ComposeError
from gita.compose.render import GENERATED_MARKER, canon_only_line
from gita.compose.validate import HARD_BANNED
from tests.support.lessons import (
    GOOD_PARAPHRASE,
    ScriptedGenerator,
    as_html,
    as_text,
    compose,
    generated,
    match_for,
    paraphrase,
    segment,
    verse,
)


class TestVerseIsTheCanons:
    def test_record_holds_the_canon_verse_unchanged(self) -> None:
        canon_verse = verse()
        record = compose(ScriptedGenerator(paraphrase(), generated()), [canon_verse])
        assert record.verses == (canon_verse,)
        assert record.verses[0].model_dump_json() == canon_verse.model_dump_json()

    def test_model_output_cannot_reach_the_verse_fields(self) -> None:
        canon_verse = verse()
        hostile = {
            **generated(),
            "sanskrit": "(model-made sanskrit)",
            "transliteration": "(model-made transliteration)",
            "translation": "(model-made translation)",
            "verses": [{"translation": "(model-made)"}],
        }
        record = compose(ScriptedGenerator(paraphrase(), hostile), [canon_verse])
        assert record.verses == (canon_verse,)
        text = as_text(record)
        assert "model-made" not in text
        assert "model-made" not in as_html(record)

    def test_rendered_lesson_carries_the_verse_text_exactly(self) -> None:
        canon_verse = verse()
        record = compose(ScriptedGenerator(paraphrase(), generated()), [canon_verse])
        text = as_text(record)
        # Untrimmed: trailing newlines and spaces in the canon are part of the canon.
        assert canon_verse.sanskrit != canon_verse.sanskrit.strip()
        assert canon_verse.transliteration != canon_verse.transliteration.strip()
        assert canon_verse.sanskrit in text
        assert canon_verse.transliteration in text
        assert canon_verse.translation in text
        assert canon_verse.translator in text

    def test_html_lesson_carries_the_verse_text_exactly(self) -> None:
        canon_verse = verse()
        record = compose(ScriptedGenerator(paraphrase(), generated()), [canon_verse])
        shown = html.unescape(as_html(record).replace("<br>", "\n"))
        assert canon_verse.sanskrit in shown
        assert canon_verse.transliteration in shown
        assert canon_verse.translation in shown


class TestTeacherOnlyFromStoredPassages:
    def test_teacher_section_cites_a_passage_that_exists(self) -> None:
        stored = {"vid123:w007:00830": segment()}
        record = compose(ScriptedGenerator(paraphrase(), generated()), segments=stored)
        assert record.teacher is not None
        assert set(record.teacher.segment_ids) <= set(stored)
        assert record.teacher.video_id == stored["vid123:w007:00830"].video_id
        assert record.teacher.start_s == stored["vid123:w007:00830"].start_s

    def test_no_match_means_no_teacher_text_and_no_paraphrase_call(self) -> None:
        generator = ScriptedGenerator(generated())
        record = compose(generator, match=match_for([verse()]))
        assert (record.teacher, record.canon_only) == (None, True)
        assert len(generator.prompts) == 1
        text = as_text(record)
        assert canon_only_line("Chaganti garu") in text
        assert GOOD_PARAPHRASE not in text

    def test_a_candidate_that_is_not_in_the_store_is_never_used(self) -> None:
        generator = ScriptedGenerator(generated())
        record = compose(generator, segments={})
        assert (record.teacher, record.canon_only) == (None, True)
        assert len(generator.prompts) == 1

    def test_a_low_confidence_passage_is_never_used(self) -> None:
        stored = {"vid123:w007:00830": segment(confidence="low")}
        generator = ScriptedGenerator(generated())
        record = compose(generator, segments=stored)
        assert record.canon_only is True
        assert len(generator.prompts) == 1

    def test_teacher_text_is_made_from_the_passage_alone(self) -> None:
        generator = ScriptedGenerator(paraphrase(), generated())
        compose(generator)
        paraphrase_prompt = generator.prompts[0]
        assert "Invented translation" not in paraphrase_prompt
        assert "invented gloss" not in paraphrase_prompt
        assert "2.47" not in paraphrase_prompt

    def test_model_text_marked_unusable_is_not_shown_as_the_teachers(self) -> None:
        generator = ScriptedGenerator(
            paraphrase("He says a made-up thing. " * 20, usable=False), generated()
        )
        record = compose(generator)
        assert record.canon_only is True
        assert "made-up thing" not in as_text(record)


class TestGeneratedPartsAreLabelledAndValidated:
    def test_exactly_the_two_generated_sections_carry_the_marker(self) -> None:
        record = compose(ScriptedGenerator(paraphrase(), generated()))
        text = as_text(record)
        marked = [line for line in text.splitlines() if GENERATED_MARKER.upper() in line]
        assert marked == [
            f"WHAT IT MEANS {GENERATED_MARKER.upper()}",
            f"A QUESTION TO CARRY {GENERATED_MARKER.upper()}",
        ]
        assert "THE VERSE\n" in text
        assert "FROM CHAGANTI GARU\n" in text

    @pytest.mark.parametrize("word", HARD_BANNED)
    def test_a_banned_word_never_reaches_a_lesson(self, word: str) -> None:
        bad = generated(meaning=f"The verse will {word} things. That is the point.")
        with pytest.raises(ComposeError):
            compose(ScriptedGenerator(paraphrase(), bad, bad, bad))

    @pytest.mark.parametrize(
        "bad",
        [
            generated(meaning='The verse says "act". That is all.'),
            generated(meaning="One sentence only."),
            generated(question="Do this today."),
            generated(meaning=""),
            generated(question=""),
            {},
        ],
    )
    def test_text_that_fails_validation_never_becomes_a_lesson(self, bad: dict[str, str]) -> None:
        with pytest.raises(ComposeError):
            compose(ScriptedGenerator(paraphrase(), bad, bad, bad))
