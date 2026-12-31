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
    check_about,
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

# What it means is asked for only when a verse is shown; the opening line, the thought
# and the question are written for every lesson.
TALK_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "about": {"type": "STRING"},
        "what_it_means": {"type": "STRING"},
        "thought": {"type": "STRING"},
        "question": {"type": "STRING"},
    },
    "required": ["about", "thought", "question"],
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
    thought_check: Callable[[str, str], str | None] | None = None,
    question_check: Callable[[str, str, str], str | None] | None = None,
    about_check: Callable[[str, str], str | None] | None = None,
) -> LessonRecord | None:
    """A lesson for one stretch of the talk, or ``None`` if the stretch holds no teaching.

    ``thought_check`` is given the thought and the condensed passage and returns why the
    thought is not supported by his words, or ``None`` when it is. A thought that is
    never confirmed is left out of the lesson.

    ``question_check`` is given the thought, the question and the condensed passage and
    returns why the question is unclear, or ``None`` when it is plain. A question it
    objects to is rewritten; if none passes, the last one that met the fixed rules is
    sent, because a lesson is not withheld over its question.

    ``about_check`` is given the opening line and the condensed passage, like
    ``thought_check``. An opening line that is not confirmed is left out.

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

    def record(meaning: str, about: str, thought: str, question: str) -> LessonRecord:
        return LessonRecord(
            lesson_id=uuid.uuid4().hex,
            lesson_date=lesson_date,
            lesson_no=lesson_no,
            verses=tuple(verses),
            verse_source=source,
            also_cited=tuple(rest) if source == "cited" else (),
            what_it_means=meaning,
            about=about,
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

    def confirmed_about(about: str) -> str:
        """The opening line if it is well formed and the judge confirms it, else nothing."""
        problems = check_about(about)
        if not problems:
            doubt = _doubt(about_check, about, condensed)
            problems = [doubt] if doubt else []
        if problems:
            logger.info(
                "lesson %d: the opening line was left out (%s)", lesson_no, "; ".join(problems)
            )
            return ""
        return about

    prompt = base
    problems: list[str] = []
    # A draft that met every fixed rule: (meaning, about, thought, question). Its
    # thought is kept only if the judge confirmed it. It is what is sent if no draft
    # passes both readers' checks. A draft whose question the reader could follow is
    # preferred to a later one whose question it could not.
    fallback: tuple[str, str, str, str] | None = None
    fallback_is_plain = False
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, TALK_SCHEMA)
        about = str(data.get("about", "")).strip()
        question = str(data.get("question", "")).strip()
        thought = str(data.get("thought", "")).strip()
        meaning = str(data.get("what_it_means", "")).strip() if verses else ""
        problems = check_generated(meaning, question) if verses else check_question(question)
        problems += check_thought(thought)
        if not problems:
            doubt = _doubt(thought_check, thought, condensed)
            # Without its thought the question must stand on the passage alone, so
            # that is how it is read when the thought has been doubted.
            kept = thought if doubt is None else ""
            unclear = _unclear(question_check, kept, question, condensed)
            if doubt is None and unclear is None:
                return record(meaning, confirmed_about(about), thought, question)
            if unclear is None or not fallback_is_plain:
                fallback, fallback_is_plain = (meaning, about, kept, question), unclear is None
            if doubt is not None:
                problems.append(f"the thought says something he does not say ({doubt})")
            if unclear is not None:
                problems.append(
                    f"the question is not plain to a reader ({unclear})"
                    + (
                        ". Keep the thought as it is and write a simpler question that "
                        "follows from it"
                        if doubt is None
                        else ""
                    )
                )
        logger.info("compose attempt %d rejected: %s", attempt, "; ".join(problems))
        draft = (
            f"about: {about}\nwhat_it_means: {meaning}\nthought: {thought}\nquestion: {question}"
        )
        prompt = with_feedback(base, draft, problems)
    if fallback is not None:
        # A thought that cannot be confirmed is left out, so the lesson never carries
        # a line he may not have said. A question no reader passed is still sent.
        logger.warning(
            "lesson %d: no draft passed both checks; sending the last valid one%s",
            lesson_no,
            "" if fallback[2] else " without a thought",
        )
        return record(fallback[0], confirmed_about(fallback[1]), fallback[2], fallback[3])
    raise ComposeError(
        f"lesson {lesson_no} failed validation after {TRIES} tries: " + "; ".join(problems)
    )


def _unclear(
    question_check: Callable[[str, str, str], str | None] | None,
    thought: str,
    question: str,
    condensed: str,
) -> str | None:
    """The reader's objection to a question, or ``None``.

    Unlike the thought, a question that could not be checked is let through: it is
    labelled as written for the lesson and makes no claim about what he said.
    """
    if question_check is None:
        return None
    try:
        return question_check(thought, question, condensed)
    except Exception as error:  # the lesson must not depend on the judge being reachable
        logger.warning("the question could not be checked: %s", type(error).__name__)
        return None


def _doubt(
    thought_check: Callable[[str, str], str | None] | None, thought: str, condensed: str
) -> str | None:
    """The check's objection to a line shown as his, or ``None``.

    A check that fails is an objection: the thought and the opening line say what he
    said, so neither is shown unconfirmed.
    """
    if thought_check is None:
        return None
    try:
        return thought_check(thought, condensed)
    except Exception as error:  # the lesson must not depend on the judge being reachable
        logger.warning("a line could not be checked: %s", type(error).__name__)
        return "it could not be checked"
