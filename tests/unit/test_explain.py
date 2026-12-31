"""`gita explain`: where a sent lesson came from (M-12). All text is invented."""

from datetime import date
from typing import Any

from gita.explain import WRITTEN_BY_A_MODEL, explain_lesson, parse_day
from gita.models import LessonRecord, Segment
from tests.support.lessons import (
    GOOD_MEANING,
    GOOD_PARAPHRASE,
    GOOD_QUESTION,
    GOOD_STRETCH,
    GOOD_THOUGHT,
    ScriptedGenerator,
    compose,
    compose_talk,
    generated,
    match_for,
    paraphrase,
    stretch,
    verse,
)

ABOUT = "He talks about an invented errand and what it taught him."


def question_only() -> dict[str, Any]:
    return {"what_it_means": "", "thought": GOOD_THOUGHT, "question": GOOD_QUESTION}


def clips(*refs_per_clip: tuple[str, ...]) -> list[Segment]:
    """Invented clips whose Telugu and English differ, so their order can be seen."""
    return [
        clip.model_copy(
            update={
                "telugu": f"(invented telugu, clip {n})",
                "english": f"(invented english, clip {n})",
            }
        )
        for n, clip in enumerate(stretch(*refs_per_clip))
    ]


def talk_record(segments: list[Segment], *answers: dict[str, Any]) -> LessonRecord:
    record = compose_talk(ScriptedGenerator(paraphrase(GOOD_STRETCH), *answers), segments)
    assert record is not None
    return record


def by_id(segments: list[Segment]) -> dict[str, Segment]:
    return {clip.segment_id: clip for clip in segments}


def in_order(text: str, *parts: str) -> bool:
    positions = [text.find(part) for part in parts]
    return -1 not in positions and positions == sorted(positions)


class TestExplainLesson:
    def test_heading_and_provenance_come_first(self) -> None:
        segments = clips((), ())
        out = explain_lesson(talk_record(segments, question_only()), by_id(segments))
        assert in_order(
            out,
            "Lesson 7, sent on 2026-12-29",
            "Subject: Gita lesson 7",
            "Model: test-model",
            "Prompt version: v-test",
            "Canon commit: abc1234\n",
            "Transcript version: test",
            "Verses shown: none (verse_source: none)",
            "His clips: 2 from video vid123, 0:00 to 4:20",
            "What was sent",
        )
        assert "abc1234def" not in out

    def test_every_clip_is_listed_in_order_with_its_words_span_and_link(self) -> None:
        segments = clips((), (), ())
        out = explain_lesson(talk_record(segments, question_only()), by_id(segments))
        assert in_order(
            out,
            "1. vid123:w000:00000",
            "Time: 0:00 to 2:20",
            "Link: https://www.youtube.com/watch?v=vid123&t=0s",
            "Telugu: (invented telugu, clip 0)",
            "English: (invented english, clip 0)",
            "2. vid123:w001:00120",
            "Time: 2:00 to 4:20",
            "Link: https://www.youtube.com/watch?v=vid123&t=120s",
            "Telugu: (invented telugu, clip 1)",
            "English: (invented english, clip 1)",
            "3. vid123:w002:00240",
            "Time: 4:00 to 6:20",
            "Telugu: (invented telugu, clip 2)",
            "English: (invented english, clip 2)",
            "What was sent",
        )
        assert "MISSING" not in out

    def test_what_was_sent_is_labelled_and_generated_parts_are_marked(self) -> None:
        segments = clips((), ())
        record = talk_record(segments, question_only()).model_copy(update={"about": ABOUT})
        out = explain_lesson(record, by_id(segments))
        sent = out[out.index("What was sent") :]
        assert in_order(
            sent,
            f"His passage, condensed ({WRITTEN_BY_A_MODEL}):\n  {GOOD_STRETCH}",
            f"Today's lesson ({WRITTEN_BY_A_MODEL}):\n  {ABOUT}",
            f"Thought ({WRITTEN_BY_A_MODEL}):\n  {GOOD_THOUGHT}",
            f"Question ({WRITTEN_BY_A_MODEL}):\n  {GOOD_QUESTION}",
        )
        assert "What it means" not in sent

    def test_a_clip_that_is_not_stored_is_reported_and_the_rest_still_shown(self) -> None:
        segments = clips((), (), ())
        stored = by_id([segments[0], segments[2]])
        out = explain_lesson(talk_record(segments, question_only()), stored)
        assert in_order(
            out,
            "Telugu: (invented telugu, clip 0)",
            "2. vid123:w001:00120\n   MISSING: this clip is not among the stored segments",
            "3. vid123:w002:00240",
            "Telugu: (invented telugu, clip 2)",
        )
        assert "clip 1)" not in out

    def test_a_verse_he_named_is_shown_by_reference_only(self) -> None:
        segments = clips((), ("2.47", "3.5"))
        out = explain_lesson(talk_record(segments, generated()), by_id(segments))
        assert "Verses shown: 2.47, 3.5 (verse_source: cited)" in out
        assert "he named them in this stretch of his talk" in out
        assert "invented sanskrit" not in out and "Invented translation" not in out
        assert f"What it means ({WRITTEN_BY_A_MODEL}):\n  {GOOD_MEANING}" in out

    def test_verses_he_names_but_the_lesson_does_not_show(self) -> None:
        segments = clips(("12.7", "12.8", "12.9"), ("12.9", "12.10", "12.13"), ("12.13", "12.9"))
        out = explain_lesson(talk_record(segments, generated()), by_id(segments))
        assert "Verses shown: 12.7, 12.9, 12.13 (verse_source: cited)" in out
        assert "He also names, not shown in full: 12.8, 12.10" in out

    def test_a_lesson_with_no_thought_and_no_opening_line_leaves_them_out(self) -> None:
        segments = clips((), ())
        record = talk_record(segments, question_only()).model_copy(update={"thought": ""})
        out = explain_lesson(record, by_id(segments))
        assert "Thought" not in out and "Today's lesson" not in out
        assert f"Question ({WRITTEN_BY_A_MODEL}):\n  {GOOD_QUESTION}" in out
        assert "His passage, condensed" in out

    def test_a_lesson_with_no_teacher_passage_says_so(self) -> None:
        verses = [verse()]
        record = compose(ScriptedGenerator(generated()), verses, match_for(verses))
        assert record.teacher is None
        out = explain_lesson(record, {})
        assert "Subject: Gita 2.47" in out
        assert "Verses shown: 2.47 (verse_source: subject)" in out
        assert "No teacher passage: this lesson was sent from the canon alone." in out
        assert "His clips" not in out and "His passage, condensed" not in out
        assert f"Question ({WRITTEN_BY_A_MODEL}):" in out

    def test_a_verse_led_lesson_shows_its_one_clip(self) -> None:
        record = compose(ScriptedGenerator(paraphrase(), generated()))
        (clip,) = stretch(())
        stored = clip.model_copy(update={"segment_id": "vid123:w007:00830"})
        out = explain_lesson(record, {stored.segment_id: stored})
        assert "His clips: 1 from video vid123, 13:50\n" in out
        assert "1. vid123:w007:00830" in out
        assert GOOD_PARAPHRASE in out

    def test_a_clip_transcribed_again_since_the_lesson_is_noted(self) -> None:
        segments = clips((), ())
        record = talk_record(segments, question_only())
        newer = [clip.model_copy(update={"transcript_version": "later"}) for clip in segments]
        out = explain_lesson(record, by_id(newer))
        assert out.count("Note: the stored clip is transcript version later") == 2
        assert "Note:" not in explain_lesson(record, by_id(segments))


class TestParseDay:
    def test_a_date(self) -> None:
        assert parse_day("2026-12-29") == date(2026, 12, 29)

    def test_anything_else_is_refused(self) -> None:
        for text in ("yesterday", "2026-13-01", "20261229", "29-12-2026", "2026-12-29T07:00", ""):
            assert parse_day(text) is None
