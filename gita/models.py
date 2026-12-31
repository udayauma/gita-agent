"""The record shapes every module shares (docs/mvp_spec.md section 6.1).

Four records cross module boundaries: a transcript ``Segment``, a ``Sequence`` of
lessons for a chapter, the learner's ``LearnerState``, and the write-once
``LessonRecord``. ``Verse`` is the canon record a lesson copies from.

All records are frozen: a value is replaced, never edited in place. That is what
makes "a sent lesson is never modified" (M-10) a property of the type as well as
of the store.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from functools import total_ordering
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

_VERSE_REF = re.compile(r"^(\d{1,2})\.(\d{1,3})$")

NonEmpty = Annotated[str, Field(min_length=1)]

# How far a transcribed passage can be trusted (content spec 4.4). Low-confidence
# segments are kept for inspection but never used in a lesson.
Confidence = Literal["high", "medium", "low"]


class Record(BaseModel):
    """Base for all records: immutable, and unknown fields are an error."""

    model_config = ConfigDict(frozen=True, extra="forbid")


@total_ordering
class VerseRef(Record):
    """A verse address, such as chapter 2 verse 47, written ``2.47``."""

    chapter: int = Field(ge=1, le=18)
    verse: int = Field(ge=1)

    @classmethod
    def parse(cls, text: str) -> VerseRef:
        match = _VERSE_REF.match(text.strip())
        if match is None:
            raise ValueError(f"not a verse reference: {text!r}")
        return cls(chapter=int(match.group(1)), verse=int(match.group(2)))

    def __str__(self) -> str:
        return f"{self.chapter}.{self.verse}"

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, VerseRef):
            return NotImplemented
        return (self.chapter, self.verse) < (other.chapter, other.verse)


class Verse(Record):
    """One verse as loaded from the pinned canon. Copied into lessons, never generated."""

    ref: VerseRef
    sanskrit: NonEmpty
    transliteration: NonEmpty
    word_meanings: str = ""
    translation: NonEmpty
    translator: NonEmpty


class Segment(Record):
    """A passage of the teacher's discourse: what he said, where, and about which verses.

    Segments are the teacher's content. They live in the private bucket and the
    git-ignored ``data/`` folder, and never in the repository (M-13).
    """

    segment_id: NonEmpty
    source_id: NonEmpty
    video_id: NonEmpty
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    telugu: NonEmpty
    english: NonEmpty
    verse_refs: tuple[VerseRef, ...] = ()
    other_refs: tuple[str, ...] = ()
    confidence: Confidence
    confidence_reason: str = ""
    model_id: NonEmpty
    prompt_version: NonEmpty
    transcript_version: NonEmpty

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> Self:
        if self.end_s <= self.start_s:
            raise ValueError("segment must end after it starts")
        return self

    @property
    def link(self) -> str:
        """A link that opens the video at the moment this passage begins (M-6)."""
        return f"https://www.youtube.com/watch?v={self.video_id}&t={int(self.start_s)}s"

    @property
    def usable_in_lessons(self) -> bool:
        """Low-confidence passages never reach a lesson (content spec 4.4, M-7)."""
        return self.confidence != "low"


class SequenceEntry(Record):
    """One lesson's place in a chapter: which verse or verses it covers.

    One verse by default. Grouped verses form a single thought and must be
    consecutive in one chapter. There is no enforced upper limit on group size;
    short lessons are a guide tuned from the owner's feedback (mvp_spec 6.4).
    """

    lesson_no: int = Field(ge=1)
    verses: tuple[VerseRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _verses_are_consecutive(self) -> Self:
        first = self.verses[0]
        for offset, ref in enumerate(self.verses):
            if ref.chapter != first.chapter or ref.verse != first.verse + offset:
                raise ValueError("verses in a lesson must be consecutive within one chapter")
        return self


class Sequence(Record):
    """The ordered lessons for one chapter, and whether the owner has read the grouping."""

    chapter: int = Field(ge=1, le=18)
    reviewed: bool = False
    entries: tuple[SequenceEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _covers_the_chapter_in_order(self) -> Self:
        expected_verse = 1
        previous_lesson_no: int | None = None
        for entry in self.entries:
            if previous_lesson_no is not None and entry.lesson_no != previous_lesson_no + 1:
                raise ValueError("lesson numbers must increase by one")
            previous_lesson_no = entry.lesson_no
            for ref in entry.verses:
                if ref.chapter != self.chapter:
                    raise ValueError("every verse must belong to this chapter")
                if ref.verse != expected_verse:
                    raise ValueError(
                        f"chapter {self.chapter} skips or repeats at verse {expected_verse}"
                    )
                expected_verse += 1
        return self


class LearnerState(Record):
    """Where the learner is. ``next_lesson_no`` advances only after a successful send (M-2)."""

    next_lesson_no: int = Field(default=1, ge=1)
    last_sent_date: date | None = None

    def advanced(self, sent_on: date) -> LearnerState:
        return LearnerState(next_lesson_no=self.next_lesson_no + 1, last_sent_date=sent_on)


class TeacherPassage(Record):
    """What the teacher says about the verse, traceable to stored segments (M-6, M-7)."""

    paraphrase: NonEmpty
    segment_ids: tuple[NonEmpty, ...] = Field(min_length=1)
    video_id: NonEmpty
    start_s: float = Field(ge=0)
    link: NonEmpty
    # Where the stretch ends; set on talk-led lessons, which span several clips.
    end_s: float | None = None


class Provenance(Record):
    """What produced a lesson, so any lesson can be explained later (M-9)."""

    model_id: NonEmpty
    prompt_version: NonEmpty
    canon_commit: NonEmpty
    transcript_version: NonEmpty


# Why a lesson shows the verses it shows.
#   subject: the lesson is about this verse (verse-led lessons)
#   cited:   the teacher recites or names it in this stretch of his talk
#   related: the system chose it as close in meaning; he did not name it (M-14)
#   none:    no verse is shown
VerseSource = Literal["subject", "cited", "related", "none"]


class LessonRecord(Record):
    """What was sent on one day. Written once, after the send, and never modified (M-10)."""

    lesson_id: NonEmpty
    lesson_date: date
    lesson_no: int = Field(ge=1)
    verses: tuple[Verse, ...] = ()
    verse_source: VerseSource = "subject"
    # Verses he also refers to in this stretch that the lesson does not show in full.
    also_cited: tuple[VerseRef, ...] = ()
    what_it_means: str = ""
    # His point in one generated line, shown before the question (mvp_spec section 2).
    # Empty on verse-led lessons and on records written before 2026-12-29.
    thought: str = ""
    # One generated line saying what this stretch of the talk is about, shown at the
    # top. Empty when the judge did not confirm it, and on records before 2026-12-31.
    about: str = ""
    question: NonEmpty
    teacher: TeacherPassage | None
    canon_only: bool
    provenance: Provenance
    sent_at: datetime

    @model_validator(mode="after")
    def _is_coherent(self) -> Self:
        if self.canon_only != (self.teacher is None):
            raise ValueError("canon_only must be true exactly when there is no teacher passage")
        if not self.verses and self.teacher is None:
            raise ValueError("a lesson needs a verse or a teacher passage")
        if (self.verse_source == "none") != (not self.verses):
            raise ValueError("verse_source must be none exactly when no verse is shown")
        if bool(self.what_it_means.strip()) != bool(self.verses):
            raise ValueError("what_it_means is present exactly when a verse is shown")
        if self.verse_source in ("cited", "related") and self.teacher is None:
            raise ValueError("a cited or related verse belongs to a teacher passage")
        if self.also_cited and self.verse_source != "cited":
            raise ValueError("also_cited only accompanies cited verses")
        return self


class TalkLesson(Record):
    """One lesson in the talk sequence: a run of consecutive clips forming one thought.

    Holds clip identifiers and an editor's note of a few words, never transcript text,
    so the sequence can live in the repository (M-13).
    """

    lesson_no: int = Field(ge=1)
    video_id: NonEmpty
    segment_ids: tuple[NonEmpty, ...] = Field(min_length=1)
    note: str = ""


class TalkSequence(Record):
    """Every lesson, in the order the teacher gave his talks (docs/mvp_spec.md 6.7)."""

    pack_id: NonEmpty
    prompt_version: NonEmpty
    lessons: tuple[TalkLesson, ...] = ()

    @model_validator(mode="after")
    def _numbered_from_one_without_repeats(self) -> Self:
        seen: set[str] = set()
        for expected, lesson in enumerate(self.lessons, start=1):
            if lesson.lesson_no != expected:
                raise ValueError("lesson numbers must run from one without gaps")
            for segment_id in lesson.segment_ids:
                if segment_id in seen:
                    raise ValueError(f"clip {segment_id} appears in two lessons")
                seen.add(segment_id)
        return self

    def lesson(self, lesson_no: int) -> TalkLesson:
        if not 1 <= lesson_no <= len(self.lessons):
            raise KeyError(lesson_no)
        return self.lessons[lesson_no - 1]
