"""Two small checks a lesson passes before it is sent: its question and its opening line.

The owner's first real lesson (2026-12-31) carried a question she could not follow.
The prompt already asked for a plain question; nothing checked that it was one. Here
a judge model reads the question as she would and says whether it is plain what she
is being asked to look at, and whether it follows from the line before it.
"""

from collections.abc import Sequence
from typing import Any

from gita.compose.generate import Generator
from gita.compose.lesson import render_prompt

QUESTION_JUDGE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "asks_about": {"type": "STRING"},
        "verdict": {"type": "STRING", "enum": ["clear", "unclear"]},
        "note": {"type": "STRING"},
    },
    "required": ["asks_about", "verdict", "note"],
}


class QuestionJudgeError(RuntimeError):
    """The judge did not answer in the expected form."""


def doubt_about_question(
    *,
    passage: str,
    thought: str,
    question: str,
    prompt_template: str,
    judge: Generator,
) -> str | None:
    """Why the judge finds the question unclear, or ``None`` when it is clear."""
    prompt = render_prompt(
        prompt_template,
        passage=passage,
        thought=thought.strip() or "(none)",
        question=question,
    )
    data = judge.generate(prompt, QUESTION_JUDGE_SCHEMA)
    verdict = str(data.get("verdict", ""))
    if verdict == "clear":
        return None
    if verdict != "unclear":
        raise QuestionJudgeError("the judge gave no verdict on the question")
    note = " ".join(str(data.get("note", "")).split())[:200]
    return note or "it is not plain what she is being asked to look at"


OPENING_JUDGE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "verdict": {"type": "STRING", "enum": ["accurate", "inaccurate"]},
        "note": {"type": "STRING"},
    },
    "required": ["verdict", "note"],
}


def doubt_about_opening_line(
    *,
    source_clips: Sequence[str],
    line: str,
    prompt_template: str,
    judge: Generator,
) -> str | None:
    """Why the line at the top of a lesson is not true of his talk, or ``None``.

    The line names what he talks about. It is checked against the clips themselves
    with its own prompt, because the sentence-by-sentence faithfulness judge treats
    a description of a talk as something he did not say.
    """
    prompt = render_prompt(prompt_template, source="\n\n".join(source_clips), line=line)
    data = judge.generate(prompt, OPENING_JUDGE_SCHEMA)
    verdict = str(data.get("verdict", ""))
    if verdict == "accurate":
        return None
    if verdict != "inaccurate":
        raise QuestionJudgeError("the judge gave no verdict on the opening line")
    note = " ".join(str(data.get("note", "")).split())[:200]
    return note or "it is not true of what he says"
