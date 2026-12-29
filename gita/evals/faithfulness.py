"""The faithfulness suite: is every statement in his condensed passage in the source?

A judge model, different from the model that wrote the lesson, is shown the source
clips and the condensation as numbered sentences, and returns a verdict on each. The
judge is a scorer with its own blind spots: two runs on the same lesson can disagree
on a borderline sentence. So "partly" counts half, and only "unsupported" raises an
alarm on its own.
"""

import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import Field

from gita.compose.generate import Generator
from gita.compose.lesson import render_prompt
from gita.models import Record

Verdict = Literal["supported", "partly", "unsupported"]
_WEIGHT: dict[str, float] = {"supported": 1.0, "partly": 0.5, "unsupported": 0.0}
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
TRIES = 2

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "verdicts": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "number": {"type": "INTEGER"},
                    "verdict": {"type": "STRING", "enum": list(_WEIGHT)},
                    "note": {"type": "STRING"},
                },
                "required": ["number", "verdict", "note"],
            },
        }
    },
    "required": ["verdicts"],
}


class JudgeError(RuntimeError):
    """The judge did not return a usable verdict for every sentence."""


class SentenceVerdict(Record):
    sentence: str
    verdict: Verdict
    note: str = ""


class LessonFaithfulness(Record):
    lesson_no: int = Field(ge=1)
    verdicts: tuple[SentenceVerdict, ...]

    @property
    def score(self) -> float:
        if not self.verdicts:
            return 0.0
        return sum(_WEIGHT[v.verdict] for v in self.verdicts) / len(self.verdicts)

    @property
    def unsupported(self) -> tuple[SentenceVerdict, ...]:
        return tuple(v for v in self.verdicts if v.verdict == "unsupported")

    @property
    def flagged(self) -> tuple[SentenceVerdict, ...]:
        return tuple(v for v in self.verdicts if v.verdict != "supported")


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.split(text.strip()) if part.strip()]


def _read(data: dict[str, Any], count: int) -> list[tuple[Verdict, str]]:
    raw = data.get("verdicts")
    if not isinstance(raw, list):
        raise JudgeError("the judge returned no list of verdicts")
    found: dict[int, tuple[Verdict, str]] = {}
    for item in raw:
        try:
            number, verdict = int(item["number"]), str(item["verdict"])
        except (KeyError, TypeError, ValueError) as error:
            raise JudgeError("a verdict is malformed") from error
        if verdict not in _WEIGHT or number in found:
            raise JudgeError("a verdict is malformed or repeated")
        found[number] = (verdict, " ".join(str(item.get("note", "")).split())[:160])  # type: ignore[assignment]
    if sorted(found) != list(range(1, count + 1)):
        raise JudgeError(f"the judge gave {len(found)} verdicts for {count} sentences")
    return [found[number] for number in range(1, count + 1)]


def doubt_about_thought(
    *,
    source_clips: Sequence[str],
    condensation: str,
    thought: str,
    prompt_template: str,
    judge: Generator,
) -> str | None:
    """Why the judge does not fully support the thought, or ``None`` when it does.

    Used before a lesson is sent: the thought is shown as his point, so anything
    short of "supported" keeps it out of the lesson. The judge reads it after the
    condensation, exactly as the suite does, because a thought judged on its own was
    passed and then found unsupported in the suite (2026-12-29).
    """
    result = judge_condensation(
        lesson_no=1,
        source_clips=source_clips,
        condensation=condensation,
        prompt_template=prompt_template,
        judge=judge,
        thought=thought,
    )
    last = result.verdicts[-1]
    if last.verdict == "supported":
        return None
    return f"{last.verdict}: {last.note}".rstrip(": ")


def judge_condensation(
    *,
    lesson_no: int,
    source_clips: Sequence[str],
    condensation: str,
    prompt_template: str,
    judge: Generator,
    thought: str = "",
) -> LessonFaithfulness:
    # The thought before the question is shown as his point, so it is held to the same
    # standard as the condensation and judged as one more sentence.
    sentences = split_sentences(condensation) + ([thought.strip()] if thought.strip() else [])
    if not sentences:
        raise JudgeError("there is nothing to judge")
    prompt = render_prompt(
        prompt_template,
        source="\n\n".join(source_clips),
        sentences="\n".join(f"[{n}] {text}" for n, text in enumerate(sentences, 1)),
    )
    last: JudgeError | None = None
    for _ in range(TRIES):
        try:
            verdicts = _read(judge.generate(prompt, JUDGE_SCHEMA), len(sentences))
        except JudgeError as error:
            last = error
            continue
        return LessonFaithfulness(
            lesson_no=lesson_no,
            verdicts=tuple(
                SentenceVerdict(sentence=sentence, verdict=verdict, note=note)
                for sentence, (verdict, note) in zip(sentences, verdicts, strict=True)
            ),
        )
    assert last is not None
    raise last
