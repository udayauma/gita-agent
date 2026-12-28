"""The shared record shapes (docs/mvp_spec.md section 6.1). All text here is invented."""

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from gita.models import (
    LearnerState,
    LessonRecord,
    Provenance,
    Segment,
    Sequence,
    SequenceEntry,
    TeacherPassage,
    Verse,
    VerseRef,
)


def ref(text: str) -> VerseRef:
    return VerseRef.parse(text)


def make_verse(text: str = "2.47") -> Verse:
    return Verse(
        ref=ref(text),
        sanskrit="(invented sanskrit)",
        transliteration="(invented transliteration)",
        translation="(invented translation)",
        translator="Test Translator",
    )


def make_segment(**overrides: object) -> Segment:
    fields: dict[str, object] = {
        "segment_id": "vid123:0004",
        "source_id": "gita",
        "video_id": "vid123",
        "start_s": 872.4,
        "end_s": 931.0,
        "telugu": "(invented telugu passage)",
        "english": "(invented english passage)",
        "verse_refs": (ref("2.47"),),
        "confidence": "high",
        "model_id": "test-model",
        "prompt_version": "transcribe_v1",
        "transcript_version": "2026-12-27",
    }
    fields.update(overrides)
    return Segment.model_validate(fields)


PROVENANCE = Provenance(
    model_id="test-model",
    prompt_version="compose_v1",
    canon_commit="abc1234",
    transcript_version="2026-12-27",
)


def make_lesson(**overrides: object) -> LessonRecord:
    fields: dict[str, object] = {
        "lesson_id": "lesson-0001",
        "lesson_date": date(2026, 12, 28),
        "lesson_no": 1,
        "verses": (make_verse(),),
        "what_it_means": "(invented explanation)",
        "question": "(invented question)",
        "teacher": TeacherPassage(
            paraphrase="(invented paraphrase)",
            segment_ids=("vid123:0004",),
            video_id="vid123",
            start_s=872.4,
            link="https://www.youtube.com/watch?v=vid123&t=872s",
        ),
        "canon_only": False,
        "provenance": PROVENANCE,
        "sent_at": datetime(2026, 12, 28, 12, 0, tzinfo=UTC),
    }
    fields.update(overrides)
    return LessonRecord.model_validate(fields)


class TestVerseRef:
    def test_parses_and_prints_round_trip(self) -> None:
        assert str(ref("2.47")) == "2.47"
        assert ref(" 18.66 ") == VerseRef(chapter=18, verse=66)

    @pytest.mark.parametrize("text", ["", "2", "2:47", "2.47.1", "two.one", "2.-1"])
    def test_rejects_malformed_text(self, text: str) -> None:
        with pytest.raises(ValueError):
            VerseRef.parse(text)

    @pytest.mark.parametrize("text", ["0.1", "19.1", "2.0"])
    def test_rejects_out_of_range(self, text: str) -> None:
        with pytest.raises(ValidationError):
            VerseRef.parse(text)

    def test_orders_by_chapter_then_verse(self) -> None:
        assert sorted([ref("2.10"), ref("1.47"), ref("2.9")]) == [
            ref("1.47"),
            ref("2.9"),
            ref("2.10"),
        ]

    def test_usable_as_dictionary_key(self) -> None:
        assert {ref("2.47"): "x"}[ref("2.47")] == "x"


class TestSegment:
    def test_link_opens_video_at_start(self) -> None:
        assert make_segment().link == "https://www.youtube.com/watch?v=vid123&t=872s"

    def test_must_end_after_it_starts(self) -> None:
        with pytest.raises(ValidationError):
            make_segment(start_s=100.0, end_s=100.0)

    def test_text_in_both_languages_is_required(self) -> None:
        with pytest.raises(ValidationError):
            make_segment(telugu="")
        with pytest.raises(ValidationError):
            make_segment(english="")

    def test_verse_refs_may_be_empty(self) -> None:
        assert make_segment(verse_refs=()).verse_refs == ()

    def test_unknown_fields_are_rejected(self) -> None:
        with pytest.raises(ValidationError):
            make_segment(speaker="someone")

    def test_confidence_grade_is_required_and_bounded(self) -> None:
        fields = make_segment().model_dump()
        del fields["confidence"]
        with pytest.raises(ValidationError):
            Segment.model_validate(fields)
        with pytest.raises(ValidationError):
            make_segment(confidence="certain")

    @pytest.mark.parametrize(
        ("grade", "usable"), [("high", True), ("medium", True), ("low", False)]
    )
    def test_low_confidence_segments_are_not_usable_in_lessons(
        self, grade: str, usable: bool
    ) -> None:
        segment = make_segment(confidence=grade)
        assert segment.usable_in_lessons is usable
        assert Segment.model_validate_json(segment.model_dump_json()).confidence == grade

    def test_round_trips_through_json(self) -> None:
        segment = make_segment()
        assert Segment.model_validate_json(segment.model_dump_json()) == segment


class TestSequence:
    def test_single_verse_lesson(self) -> None:
        entry = SequenceEntry(lesson_no=1, verses=(ref("1.1"),))
        assert entry.verses == (ref("1.1"),)

    def test_grouped_verses_must_be_consecutive(self) -> None:
        SequenceEntry(lesson_no=1, verses=(ref("2.1"), ref("2.2"), ref("2.3")))
        with pytest.raises(ValidationError):
            SequenceEntry(lesson_no=1, verses=(ref("2.1"), ref("2.3")))

    def test_group_cannot_cross_chapters(self) -> None:
        with pytest.raises(ValidationError):
            SequenceEntry(lesson_no=1, verses=(ref("1.47"), ref("2.1")))

    def test_lesson_needs_at_least_one_verse(self) -> None:
        with pytest.raises(ValidationError):
            SequenceEntry(lesson_no=1, verses=())

    def test_no_enforced_limit_on_group_size(self) -> None:
        verses = tuple(ref(f"1.{n}") for n in range(1, 6))
        assert len(SequenceEntry(lesson_no=1, verses=verses).verses) == 5

    def test_chapter_sequence_covers_verses_in_order(self) -> None:
        sequence = Sequence(
            chapter=1,
            entries=(
                SequenceEntry(lesson_no=1, verses=(ref("1.1"),)),
                SequenceEntry(lesson_no=2, verses=(ref("1.2"), ref("1.3"))),
            ),
        )
        assert sequence.reviewed is False

    def test_chapter_sequence_rejects_a_skipped_verse(self) -> None:
        with pytest.raises(ValidationError):
            Sequence(
                chapter=1,
                entries=(
                    SequenceEntry(lesson_no=1, verses=(ref("1.1"),)),
                    SequenceEntry(lesson_no=2, verses=(ref("1.3"),)),
                ),
            )

    def test_chapter_sequence_rejects_a_repeated_verse(self) -> None:
        with pytest.raises(ValidationError):
            Sequence(
                chapter=1,
                entries=(
                    SequenceEntry(lesson_no=1, verses=(ref("1.1"),)),
                    SequenceEntry(lesson_no=2, verses=(ref("1.1"),)),
                ),
            )

    def test_chapter_sequence_rejects_a_verse_from_another_chapter(self) -> None:
        with pytest.raises(ValidationError):
            Sequence(chapter=1, entries=(SequenceEntry(lesson_no=1, verses=(ref("2.1"),)),))

    def test_lesson_numbers_increase_by_one(self) -> None:
        with pytest.raises(ValidationError):
            Sequence(
                chapter=1,
                entries=(
                    SequenceEntry(lesson_no=1, verses=(ref("1.1"),)),
                    SequenceEntry(lesson_no=3, verses=(ref("1.2"),)),
                ),
            )


class TestLearnerState:
    def test_starts_at_lesson_one_with_nothing_sent(self) -> None:
        state = LearnerState()
        assert state.next_lesson_no == 1
        assert state.last_sent_date is None

    def test_advancing_returns_a_new_state(self) -> None:
        state = LearnerState()
        after = state.advanced(date(2026, 12, 28))
        assert after == LearnerState(next_lesson_no=2, last_sent_date=date(2026, 12, 28))
        assert state == LearnerState()


class TestLessonRecord:
    def test_lesson_with_teacher_passage(self) -> None:
        lesson = make_lesson()
        assert lesson.teacher is not None
        assert lesson.canon_only is False

    def test_canon_only_lesson_has_no_teacher_passage(self) -> None:
        lesson = make_lesson(teacher=None, canon_only=True)
        assert lesson.teacher is None

    def test_canon_only_flag_must_match_teacher(self) -> None:
        with pytest.raises(ValidationError):
            make_lesson(teacher=None, canon_only=False)
        with pytest.raises(ValidationError):
            make_lesson(canon_only=True)

    def test_teacher_passage_must_cite_a_segment(self) -> None:
        with pytest.raises(ValidationError):
            TeacherPassage(
                paraphrase="(invented paraphrase)",
                segment_ids=(),
                video_id="vid123",
                start_s=0,
                link="https://www.youtube.com/watch?v=vid123&t=0s",
            )

    def test_provenance_is_required(self) -> None:
        with pytest.raises(ValidationError):
            make_lesson(provenance=None)

    def test_record_cannot_be_edited_after_creation(self) -> None:
        lesson = make_lesson()
        with pytest.raises(ValidationError):
            lesson.what_it_means = "changed"  # type: ignore[misc]

    def test_round_trips_through_json(self) -> None:
        lesson = make_lesson()
        assert LessonRecord.model_validate_json(lesson.model_dump_json()) == lesson
