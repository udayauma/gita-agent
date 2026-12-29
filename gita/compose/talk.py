"""Compose a talk-led lesson: a stretch of the teacher's talk, then the verse.

The daily lesson follows his talks (docs/mvp_spec.md section 6.7). His section is
condensed from the stored clips of the lesson and nothing else. What is shown from
the canon is, in order of preference: the verses he names in the stretch; otherwise
one verse close in meaning, marked as the system's choice (M-14); otherwise nothing.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

from gita.compose.generate import Generator
from gita.compose.lesson import (
    PARAPHRASE_SCHEMA,
    TRIES,
    ComposeError,
    render_prompt,
    with_feedback,
)
from gita.compose.validate import (
    STRETCH_WORDS,
    check_generated,
    check_paraphrase,
    check_question,
    check_thought,
)
from gita.models import (
    LessonRecord,
    Provenance,
    Record,
    Segment,
    TeacherPassage,
    Verse,
    VerseRef,
    VerseSource,
)

logger = logging.getLogger(__name__)

# What it means is asked for only when a verse is shown; the thought and the question
# are written for every lesson.
TALK_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "what_it_means": {"type": "STRING"},
        "thought": {"type": "STRING"},
        "question": {"type": "STRING"},
    },
    "required": ["thought", "question"],
}

# A guide, not a rule of the product: how many verses a lesson shows in full when he
# names more than that in one stretch. The rest are listed by number.
VERSES_SHOWN = 3


class TalkPrompts(Record):
    talk: str
    compose: str
    question: str
    version: str


def condense_stretch(
    segments: Sequence[Segment], prompts: TalkPrompts, generator: Generator
) -> str | None:
    """Condense the lesson's clips from those clips alone. ``None`` if nothing usable."""
    stretch = "\n\n".join(segment.english for segment in segments)
    base = render_prompt(prompts.talk, passage=stretch)
    prompt = base
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, PARAPHRASE_SCHEMA)
        if data.get("usable") is not True:
            return None
        text = str(data.get("paraphrase", "")).strip()
        problems = check_paraphrase(text, STRETCH_WORDS)
        if not problems:
            return text
        logger.info("condensation attempt %d rejected: %s", attempt, "; ".join(problems))
        prompt = with_feedback(base, text, problems)
    return None


def choose_cited(
    segments: Sequence[Segment], in_canon: Callable[[VerseRef], bool] = lambda ref: True
) -> tuple[list[VerseRef], list[VerseRef]]:
    """The verses he names in the stretch: those to show in full, and the rest.

    Shown are the ones he returns to most, in the order he first names them. A
    reference the canon does not contain (a transcription slip such as 2.99) is
    dropped before ranking, so it can neither be shown nor listed.
    """
    order: list[VerseRef] = []
    counts: Counter[VerseRef] = Counter()
    for segment in segments:
        for ref in segment.verse_refs:
            if not in_canon(ref):
                logger.warning("ignoring a verse reference that is not in the canon")
                continue
            if ref not in counts:
                order.append(ref)
            counts[ref] += 1
    most = sorted(order, key=lambda ref: (-counts[ref], order.index(ref)))[:VERSES_SHOWN]
    shown = [ref for ref in order if ref in most]
    return shown, [ref for ref in order if ref not in most]


def compose_talk_lesson(
    *,
    lesson_no: int,
    lesson_date: date,
    segments: Sequence[Segment],
    verse_for: Callable[[VerseRef], Verse | None],
    related: Callable[[Sequence[str]], VerseRef | None],
    prompts: TalkPrompts,
    generator: Generator,
    model_id: str,
    canon_commit: str,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> LessonRecord | None:
    """A lesson for one stretch of the talk, or ``None`` if the stretch holds no teaching.

    ``segments`` are stored clips, in order. ``verse_for`` returns the canon verse, or
    ``None`` for a reference the canon does not contain. ``related`` suggests a verse
    for a stretch in which he names none. A result of ``None`` means skip this lesson;
    nothing is padded.
    """
    usable = [segment for segment in segments if segment.usable_in_lessons]
    if not usable:
        return None
    condensed = condense_stretch(usable, prompts, generator)
    if condensed is None:
        return None
    first = usable[0]
    teacher = TeacherPassage(
        paraphrase=condensed,
        segment_ids=tuple(segment.segment_id for segment in usable),
        video_id=first.video_id,
        start_s=first.start_s,
        link=first.link,
        end_s=usable[-1].end_s,
    )

    shown, rest = choose_cited(usable, in_canon=lambda ref: verse_for(ref) is not None)
    source: VerseSource = "cited"
    if not shown:
        suggestion = related(teacher.segment_ids)
        if suggestion is not None and verse_for(suggestion) is not None:
            shown, source = [suggestion], "related"
        else:
            shown, source = [], "none"
    verses = [verse for verse in (verse_for(ref) for ref in shown) if verse is not None]

    if verses:
        base = render_prompt(
            prompts.compose,
            refs=", ".join(str(v.ref) for v in verses),
            translator=verses[0].translator,
            translation="\n".join(v.translation for v in verses),
            word_meanings="\n".join(v.word_meanings.strip() for v in verses),
            teacher=condensed,
        )
    else:
        base = render_prompt(prompts.question, teacher=condensed)

    prompt = base
    problems: list[str] = []
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, TALK_SCHEMA)
        question = str(data.get("question", "")).strip()
        thought = str(data.get("thought", "")).strip()
        meaning = str(data.get("what_it_means", "")).strip() if verses else ""
        problems = check_generated(meaning, question) if verses else check_question(question)
        problems += check_thought(thought)
        if not problems:
            return LessonRecord(
                lesson_id=uuid.uuid4().hex,
                lesson_date=lesson_date,
                lesson_no=lesson_no,
                verses=tuple(verses),
                verse_source=source,
                also_cited=tuple(rest) if source == "cited" else (),
                what_it_means=meaning,
                thought=thought,
                question=question,
                teacher=teacher,
                canon_only=False,
                provenance=Provenance(
                    model_id=model_id,
                    prompt_version=prompts.version,
                    canon_commit=canon_commit,
                    transcript_version=first.transcript_version,
                ),
                sent_at=now(),
            )
        logger.info("compose attempt %d rejected: %s", attempt, "; ".join(problems))
        draft = f"what_it_means: {meaning}\nthought: {thought}\nquestion: {question}"
        prompt = with_feedback(base, draft, problems)
    raise ComposeError(
        f"lesson {lesson_no} failed validation after {TRIES} tries: " + "; ".join(problems)
    )
