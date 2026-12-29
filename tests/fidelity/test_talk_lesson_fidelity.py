"""M-5, M-7, M-8 and M-14 for talk-led lessons (docs/mvp_spec.md section 6.7).

* M-5: whatever verse a lesson shows is the canon's, byte for byte.
* M-7: his section is condensed only from the lesson's stored, usable clips and cites
  them; a stretch with no usable condensation produces no lesson at all.
* M-8: only "What it means" and the question are generated; they are labelled.
* M-14: a verse the system chose is labelled as the system's choice and is never
  presented as one he cited.

This file is a fidelity test (docs/mvp_spec.md section 9.4): strengthen it freely,
weaken it only by the owner's decision. All text here is invented.
"""

import pytest

from gita.compose.lesson import ComposeError
from gita.compose.render import GENERATED_MARKER, RELATED_LABEL
from gita.compose.validate import HARD_BANNED
from gita.models import LessonRecord
from tests.support.lessons import (
    GOOD_QUESTION,
    GOOD_STRETCH,
    ScriptedGenerator,
    as_html,
    as_text,
    compose_talk,
    generated,
    paraphrase,
    segment,
    stretch,
    verse,
)


def lesson(*args: object, **kwargs: object) -> LessonRecord:
    record = compose_talk(*args, **kwargs)  # type: ignore[arg-type]
    assert record is not None
    return record


def question_only(question: str = GOOD_QUESTION) -> dict[str, str]:
    return {
        "what_it_means": "",
        "thought": "He says an invented thing about work.",
        "question": question,
    }


class TestVersesAreTheCanons:
    def test_shown_verses_are_the_canon_records(self) -> None:
        record = lesson(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch(("2.11", "18.66"))
        )
        assert record.verses == (verse("2.11"), verse("18.66"))

    def test_model_output_cannot_reach_the_verse_fields(self) -> None:
        hostile = {**generated(), "sanskrit": "(model-made)", "translation": "(model-made)"}
        record = lesson(ScriptedGenerator(paraphrase(GOOD_STRETCH), hostile), stretch(("2.47",)))
        assert record.verses == (verse("2.47"),)
        assert "model-made" not in as_text(record)
        assert "model-made" not in as_html(record)

    def test_rendered_lesson_carries_the_verse_text_untrimmed(self) -> None:
        record = lesson(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch(("2.47",))
        )
        text = as_text(record)
        canon_verse = verse("2.47")
        assert canon_verse.sanskrit in text
        assert canon_verse.transliteration in text
        assert canon_verse.translation in text


class TestTeacherOnlyFromTheLessonsClips:
    def test_teacher_section_cites_exactly_the_usable_clips_given(self) -> None:
        segments = stretch((), (), ())
        record = lesson(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()), segments)
        assert record.teacher is not None
        assert record.teacher.segment_ids == tuple(s.segment_id for s in segments)
        assert record.teacher.start_s == segments[0].start_s
        assert record.teacher.link == segments[0].link

    def test_condensation_is_made_from_the_clips_alone(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        compose_talk(generator, stretch(("2.47",)), related="6.30")
        condense_prompt = generator.prompts[0]
        for leak in ("Invented translation", "invented gloss", "2.47", "6.30"):
            assert leak not in condense_prompt

    def test_no_usable_condensation_means_no_lesson(self) -> None:
        generator = ScriptedGenerator(paraphrase("He recites. " * 30, usable=False))
        assert compose_talk(generator, stretch(("12.7",))) is None

    def test_low_confidence_clips_never_reach_the_model_or_the_lesson(self) -> None:
        segments = [
            segment("good", start_s=0),
            segment("doubtful", confidence="low", start_s=120),
        ]
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = lesson(generator, segments)
        assert record.teacher is not None
        assert "doubtful" not in record.teacher.segment_ids
        assert generator.prompts[0].count("(invented passage") == 1


class TestSystemChosenVerseIsNeverPassedOffAsCited:
    def related(self) -> LessonRecord:
        return lesson(ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), related="6.30")

    def test_record_says_the_system_chose_it(self) -> None:
        record = self.related()
        assert record.verse_source == "related"
        assert record.also_cited == ()

    def test_rendered_label_says_so_in_both_forms(self) -> None:
        record = self.related()
        text, page = as_text(record), as_html(record)
        assert RELATED_LABEL in text
        assert "chosen by the system" in page
        assert "he refers to" not in text
        assert "he refers to" not in page.lower()

    def test_a_cited_verse_is_never_labelled_as_system_chosen(self) -> None:
        record = lesson(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch(("2.47",))
        )
        assert RELATED_LABEL not in as_text(record)
        assert "The verse he refers to" in as_text(record)

    def test_a_record_cannot_claim_also_cited_verses_for_a_system_choice(self) -> None:
        record = self.related()
        with pytest.raises(ValueError, match="also_cited only accompanies cited verses"):
            LessonRecord.model_validate(
                {**record.model_dump(), "also_cited": [{"chapter": 2, "verse": 47}]}
            )

    def test_no_suggestion_means_no_verse_and_no_meaning(self) -> None:
        record = lesson(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()))
        assert (record.verses, record.verse_source, record.what_it_means) == ((), "none", "")


class TestGeneratedPartsAreLabelledAndValidated:
    def test_markers_are_on_the_generated_sections_only(self) -> None:
        record = lesson(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch(("2.47",))
        )
        marked = [line for line in as_text(record).splitlines() if GENERATED_MARKER in line]
        assert marked == [
            f"What it means {GENERATED_MARKER}",
            f"A thought and a question {GENERATED_MARKER}",
        ]

    def test_a_thought_the_judge_doubts_never_reaches_a_lesson(self) -> None:
        # The thought is shown as his point, so one that is not confirmed against his
        # words is left out and the question stands alone (mvp_spec section 2).
        answers = [question_only() for _ in range(3)]
        record = lesson(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), *answers),
            thought_check=lambda thought, condensed: "unsupported",
        )
        text, page = as_text(record), as_html(record)
        assert record.thought == ""
        assert answers[0]["thought"] not in text and answers[0]["thought"] not in page
        assert f"A question {GENERATED_MARKER}" in text

    @pytest.mark.parametrize("word", HARD_BANNED)
    def test_a_banned_word_never_reaches_a_talk_lesson(self, word: str) -> None:
        bad = question_only(f"What will {word} today?")
        with pytest.raises(ComposeError):
            compose_talk(ScriptedGenerator(paraphrase(GOOD_STRETCH), bad, bad, bad))

    def test_a_record_cannot_carry_a_meaning_without_a_verse(self) -> None:
        record = lesson(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()))
        with pytest.raises(ValueError, match="what_it_means is present exactly when"):
            LessonRecord.model_validate({**record.model_dump(), "what_it_means": "Some text."})
