"""Compose one lesson: the verse from the canon, the teacher from a stored passage.

What the model may and may not touch is fixed by the shape of this module:

* the verses in the record are the canon's own objects, passed straight through;
* the teacher section is condensed from one stored passage and nothing else, and
  the record cites that passage's ID, which must exist in the corpus;
* with no usable passage the lesson is canon-only;
* nothing generated is accepted until it has passed ``gita.compose.validate``.
"""

import logging
import re
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

from pydantic import Field

from gita.compose.generate import Generator
from gita.compose.validate import check_generated, check_paraphrase
from gita.models import (
    LessonRecord,
    Provenance,
    Record,
    Segment,
    SequenceEntry,
    TeacherPassage,
    Verse,
)
from gita.retrieval.match import Match

logger = logging.getLogger(__name__)

# One first try and up to two regenerations (docs/content_spec.md section 5.4).
TRIES = 3
# How many matched passages to try before settling for a canon-only lesson.
PASSAGES_TO_TRY = 2

PARAPHRASE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {"paraphrase": {"type": "STRING"}, "usable": {"type": "BOOLEAN"}},
    "required": ["paraphrase", "usable"],
}
COMPOSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {"what_it_means": {"type": "STRING"}, "question": {"type": "STRING"}},
    "required": ["what_it_means", "question"],
}


class ComposeError(RuntimeError):
    """No valid lesson could be composed. Nothing is sent; the operator is told (M-3)."""


class Prompts(Record):
    paraphrase: str = Field(min_length=1)
    compose: str = Field(min_length=1)
    version: str = Field(min_length=1)


_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def render_prompt(template: str, **values: str) -> str:
    """Fill ``{name}`` placeholders in one pass.

    One pass matters: a passage or translation that happens to contain ``{teacher}``
    is inserted as text and never treated as a placeholder itself.
    """
    missing = [name for name in values if "{" + name + "}" not in template]
    if missing:
        raise ValueError(f"prompt has no placeholder for {', '.join(missing)}")
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def with_feedback(prompt: str, draft: str, problems: Sequence[str]) -> str:
    """The same request, plus the rejected draft and why it was rejected.

    A retry that repeats the identical request tends to repeat the identical mistake.
    """
    return (
        f"{prompt}\n\n"
        "YOUR PREVIOUS DRAFT WAS REJECTED. Write it again, keeping every rule above "
        "and fixing these problems:\n"
        + "\n".join(f"- {problem}" for problem in problems)
        + f"\n\nREJECTED DRAFT:\n{draft}"
    )


def paraphrase_passage(segment: Segment, prompts: Prompts, generator: Generator) -> str | None:
    """Condense one passage from that passage alone. ``None`` if nothing usable comes back."""
    base = render_prompt(prompts.paraphrase, passage=segment.english)
    prompt = base
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, PARAPHRASE_SCHEMA)
        if data.get("usable") is not True:
            return None
        text = str(data.get("paraphrase", "")).strip()
        problems = check_paraphrase(text)
        if not problems:
            return text
        logger.info("paraphrase attempt %d rejected: %s", attempt, "; ".join(problems))
        prompt = with_feedback(base, text, problems)
    return None


def choose_teacher_passage(
    match: Match,
    segment_for: Callable[[str], Segment | None],
    prompts: Prompts,
    generator: Generator,
) -> tuple[TeacherPassage, Segment] | None:
    for candidate in match.candidates[:PASSAGES_TO_TRY]:
        segment = segment_for(candidate.segment_id)
        if segment is None or not segment.usable_in_lessons:
            # A candidate that is not a stored, usable passage is never used (M-7).
            continue
        text = paraphrase_passage(segment, prompts, generator)
        if text is not None:
            passage = TeacherPassage(
                paraphrase=text,
                segment_ids=(segment.segment_id,),
                video_id=segment.video_id,
                start_s=segment.start_s,
                link=segment.link,
            )
            return passage, segment
    return None


# Recorded on a canon-only lesson, which used no transcript at all.
NO_TRANSCRIPT = "none"


def compose_lesson(
    *,
    lesson_no: int,
    lesson_date: date,
    verses: Sequence[Verse],
    match: Match,
    segment_for: Callable[[str], Segment | None],
    prompts: Prompts,
    generator: Generator,
    model_id: str,
    canon_commit: str,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> LessonRecord:
    if not verses:
        raise ValueError("a lesson covers at least one verse")
    # One verse, or consecutive verses of one chapter; anything else is not a lesson.
    SequenceEntry(lesson_no=lesson_no, verses=tuple(v.ref for v in verses))
    if tuple(v.ref for v in verses) != match.verses:
        raise ValueError("the match is for different verses than the lesson")

    chosen = choose_teacher_passage(match, segment_for, prompts, generator)
    teacher = chosen[0] if chosen else None
    # The version of the transcript this lesson actually drew on, not of any other video.
    transcript_version = chosen[1].transcript_version if chosen else NO_TRANSCRIPT
    base = render_prompt(
        prompts.compose,
        refs=", ".join(str(v.ref) for v in verses),
        translator=verses[0].translator,
        translation="\n".join(v.translation for v in verses),
        word_meanings="\n".join(v.word_meanings.strip() for v in verses),
        teacher=teacher.paraphrase if teacher else "",
    )
    prompt = base
    problems: list[str] = []
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, COMPOSE_SCHEMA)
        meaning = str(data.get("what_it_means", "")).strip()
        question = str(data.get("question", "")).strip()
        problems = check_generated(meaning, question)
        if not problems:
            return LessonRecord(
                lesson_id=uuid.uuid4().hex,
                lesson_date=lesson_date,
                lesson_no=lesson_no,
                verses=tuple(verses),
                what_it_means=meaning,
                question=question,
                teacher=teacher,
                canon_only=teacher is None,
                provenance=Provenance(
                    model_id=model_id,
                    prompt_version=prompts.version,
                    canon_commit=canon_commit,
                    transcript_version=transcript_version,
                ),
                sent_at=now(),
            )
        logger.info("compose attempt %d rejected: %s", attempt, "; ".join(problems))
        prompt = with_feedback(base, f"what_it_means: {meaning}\nquestion: {question}", problems)
    raise ComposeError(
        f"lesson {lesson_no} failed validation after {TRIES} tries: " + "; ".join(problems)
    )
