"""Invented material for composition tests: a verse, a passage, a match, a generator."""

from datetime import UTC, date, datetime
from typing import Any

from gita.compose.lesson import Prompts, compose_lesson
from gita.compose.render import render_html, render_text
from gita.models import LessonRecord, Segment, Verse, VerseRef
from gita.retrieval.match import Candidate, Match

PROMPTS = Prompts(
    paraphrase="CONDENSE:\n{passage}",
    compose="VERSE {refs} by {translator}:\n{translation}\nWORDS:\n{word_meanings}\nTEACHER:\n{teacher}",
    version="v-test",
)
GOOD_MEANING = "The verse says an invented thing. The teacher adds an invented point."
GOOD_QUESTION = "What invented thing do you notice today?"
GOOD_PARAPHRASE = " ".join(["He says an invented thing about duty."] * 16)
FIXED_NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def verse(text: str = "2.47") -> Verse:
    return Verse(
        ref=VerseRef.parse(text),
        sanskrit=f"(invented sanskrit {text})।।{text}।।\n ",
        transliteration=f"(invented transliteration {text})\n",
        word_meanings=f"(invented gloss {text})",
        translation=f"Invented translation of {text}, with thy archaic forms.",
        translator="Test Translator",
    )


def segment(
    segment_id: str = "vid123:w007:00830",
    confidence: str = "high",
    transcript_version: str = "test",
) -> Segment:
    return Segment.model_validate(
        {
            "segment_id": segment_id,
            "source_id": "gita",
            "video_id": "vid123",
            "start_s": 830,
            "end_s": 970,
            "telugu": "(invented telugu)",
            "english": "(invented passage in which he talks about duty at length)",
            "confidence": confidence,
            "model_id": "test-model",
            "prompt_version": "transcribe_v2",
            "transcript_version": transcript_version,
        }
    )


def match_for(verses: list[Verse], *segment_ids: str, kind: str = "cited") -> Match:
    refs = tuple(v.ref for v in verses)
    if not segment_ids:
        return Match(kind="none", verses=refs, threshold=0.27)
    candidates = tuple(
        Candidate(segment_id=segment_id, score=0.5 - index * 0.1, cited=kind == "cited")
        for index, segment_id in enumerate(segment_ids)
    )
    return Match.model_validate(
        {"kind": kind, "verses": refs, "candidates": candidates, "threshold": 0.27}
    )


class ScriptedGenerator:
    """Returns prepared answers in order and records every prompt it was given."""

    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.prompts.append(prompt)
        if not self.answers:
            raise AssertionError("the generator was asked for more than the test prepared")
        return self.answers.pop(0)


def paraphrase(text: str = GOOD_PARAPHRASE, usable: bool = True) -> dict[str, Any]:
    return {"paraphrase": text, "usable": usable}


def generated(meaning: str = GOOD_MEANING, question: str = GOOD_QUESTION) -> dict[str, Any]:
    return {"what_it_means": meaning, "question": question}


def compose(
    generator: ScriptedGenerator,
    verses: list[Verse] | None = None,
    match: Match | None = None,
    segments: dict[str, Segment] | None = None,
) -> LessonRecord:
    verses = verses or [verse()]
    stored = {"vid123:w007:00830": segment()} if segments is None else segments
    return compose_lesson(
        lesson_no=3,
        lesson_date=date(2026, 12, 29),
        verses=verses,
        match=match if match is not None else match_for(verses, "vid123:w007:00830"),
        segment_for=stored.get,
        prompts=PROMPTS,
        generator=generator,
        model_id="test-model",
        canon_commit="abc1234def",
        now=lambda: FIXED_NOW,
    )


HONORIFIC = "Chaganti garu"
TEACHER_NAME = "Sri Test Teacher"
VIDEO_TITLES = {"vid123": "Invented talk, part 7"}


def as_text(record: LessonRecord) -> str:
    return render_text(
        record, honorific=HONORIFIC, teacher_name=TEACHER_NAME, video_titles=VIDEO_TITLES
    )


def as_html(record: LessonRecord) -> str:
    return render_html(
        record, honorific=HONORIFIC, teacher_name=TEACHER_NAME, video_titles=VIDEO_TITLES
    )
