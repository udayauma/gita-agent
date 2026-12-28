"""Group one talk's two-minute clips into lessons, each one complete thought.

The model proposes the grouping; this module checks what it proposes. A proposal must
account for every clip exactly once, in order, in runs of at most ``MAX_CLIPS``. One
that does not is sent back with the reason. The accepted proposal for a talk is kept
on disk, so drafting is paid for once per talk.
"""

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import Field

from gita.compose.generate import Generator
from gita.compose.lesson import render_prompt, with_feedback
from gita.files import write_atomically
from gita.models import Record, Segment, TalkLesson, TalkSequence

logger = logging.getLogger(__name__)

MAX_CLIPS = 4
TRIES = 3
# Clips sent in one request. Whole talks of thirty or more clips sometimes made the
# model stall for minutes; requests of this size answer in seconds. The price is that
# a lesson cannot straddle the join between two requests.
CLIPS_PER_REQUEST = 15

GROUP_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "lessons": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "first": {"type": "INTEGER"},
                    "last": {"type": "INTEGER"},
                    "skip": {"type": "BOOLEAN"},
                    "note": {"type": "STRING"},
                },
                "required": ["first", "last", "skip", "note"],
            },
        }
    },
    "required": ["lessons"],
}


class GroupingError(RuntimeError):
    """No valid grouping could be obtained for a talk."""


class Group(Record):
    """A run of clips, by position in the talk (1-based, inclusive)."""

    first: int = Field(ge=1)
    last: int = Field(ge=1)
    skip: bool = False
    note: str = ""


class TalkGrouping(Record):
    """The accepted grouping of one talk, and the clips it was made for."""

    video_id: str
    prompt_version: str
    segment_ids: tuple[str, ...]
    groups: tuple[Group, ...]


def problems_with(groups: Sequence[Group], clip_count: int) -> list[str]:
    """Why a proposed grouping cannot be used; empty if it can."""
    if not groups:
        return ["no lessons were returned"]
    problems: list[str] = []
    expected = 1
    for group in groups:
        if group.first != expected:
            problems.append(
                f"lesson starting at clip {group.first} should start at clip {expected}: "
                "every clip belongs to exactly one lesson, in order"
            )
            break
        if group.last < group.first:
            problems.append(f"lesson {group.first}-{group.last} ends before it starts")
            break
        if group.last - group.first + 1 > MAX_CLIPS:
            problems.append(f"lesson {group.first}-{group.last} has more than {MAX_CLIPS} clips")
        expected = group.last + 1
    else:
        if expected != clip_count + 1:
            problems.append(
                f"the lessons end at clip {expected - 1} but the talk has {clip_count} clips"
            )
    return problems


def _parse(data: dict[str, Any]) -> list[Group]:
    try:
        return [
            Group(
                first=int(item["first"]),
                last=int(item["last"]),
                skip=bool(item.get("skip", False)),
                note=" ".join(str(item.get("note", "")).split())[:80],
            )
            for item in data["lessons"]
        ]
    except (KeyError, TypeError, ValueError) as error:
        raise GroupingError("the grouping is not in the expected form") from error


def _draft_part(
    video_id: str,
    segments: Sequence[Segment],
    prompt_template: str,
    generator: Generator,
) -> list[Group]:
    """Group one request's worth of clips; positions are relative to this part."""
    clips = "\n\n".join(f"[{n}] {segment.english}" for n, segment in enumerate(segments, 1))
    base = render_prompt(prompt_template, clips=clips)
    prompt = base
    problems: list[str] = []
    for attempt in range(1, TRIES + 1):
        data = generator.generate(prompt, GROUP_SCHEMA)
        try:
            groups = _parse(data)
            problems = problems_with(groups, len(segments))
        except GroupingError as error:
            groups, problems = [], [str(error)]
        if not problems:
            return groups
        logger.info("grouping attempt %d rejected: %s", attempt, "; ".join(problems))
        prompt = with_feedback(
            base, json.dumps([g.model_dump() for g in groups], ensure_ascii=False), problems
        )
    raise GroupingError(f"{video_id}: no valid grouping after {TRIES} tries: {problems[0]}")


def draft_grouping(
    video_id: str,
    segments: Sequence[Segment],
    *,
    prompt_template: str,
    prompt_version: str,
    generator: Generator,
) -> TalkGrouping:
    if not segments:
        raise GroupingError(f"{video_id}: no clips to group")
    groups: list[Group] = []
    for offset in range(0, len(segments), CLIPS_PER_REQUEST):
        part = segments[offset : offset + CLIPS_PER_REQUEST]
        for group in _draft_part(video_id, part, prompt_template, generator):
            groups.append(
                group.model_copy(
                    update={"first": group.first + offset, "last": group.last + offset}
                )
            )
    problems = problems_with(groups, len(segments))
    if problems:
        raise GroupingError(f"{video_id}: joined grouping is invalid: {problems[0]}")
    return TalkGrouping(
        video_id=video_id,
        prompt_version=prompt_version,
        segment_ids=tuple(segment.segment_id for segment in segments),
        groups=tuple(groups),
    )


def grouping_path(data_dir: Path, video_id: str) -> Path:
    return data_dir / "groups" / f"{video_id}.json"


def grouping_for_talk(
    video_id: str,
    segments: Sequence[Segment],
    *,
    prompt_template: str,
    prompt_version: str,
    generator: Generator,
    data_dir: Path,
) -> tuple[TalkGrouping, bool]:
    """The stored grouping if it still fits these clips and prompt; otherwise a new draft.

    Returns the grouping and whether the model was called.
    """
    path = grouping_path(data_dir, video_id)
    ids = tuple(segment.segment_id for segment in segments)
    if path.exists():
        stored = TalkGrouping.model_validate_json(path.read_text(encoding="utf-8"))
        if stored.segment_ids == ids and stored.prompt_version == prompt_version:
            return stored, False
    grouping = draft_grouping(
        video_id,
        segments,
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        generator=generator,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, grouping.model_dump_json().encode("utf-8"))
    return grouping, True


def build_sequence(
    pack_id: str,
    prompt_version: str,
    talks: Sequence[tuple[TalkGrouping, Sequence[Segment]]],
) -> TalkSequence:
    """Number the lessons across all talks, in the order given.

    A run is left out when the model marked it as holding no teaching, or when none of
    its clips is usable in a lesson. Unusable clips inside a kept run are dropped.
    """
    lessons: list[TalkLesson] = []
    for grouping, segments in talks:
        if grouping.segment_ids != tuple(segment.segment_id for segment in segments):
            raise GroupingError(f"{grouping.video_id}: grouping is for different clips")
        for group in grouping.groups:
            if group.skip:
                continue
            usable = [s for s in segments[group.first - 1 : group.last] if s.usable_in_lessons]
            if not usable:
                continue
            lessons.append(
                TalkLesson(
                    lesson_no=len(lessons) + 1,
                    video_id=grouping.video_id,
                    segment_ids=tuple(segment.segment_id for segment in usable),
                    note=group.note,
                )
            )
    return TalkSequence(pack_id=pack_id, prompt_version=prompt_version, lessons=tuple(lessons))


def write_sequence(sequence: TalkSequence, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(sequence.model_dump(mode="json"), ensure_ascii=False, indent=1) + "\n"
    write_atomically(path, text.encode("utf-8"))


def read_sequence(path: Path) -> TalkSequence:
    return TalkSequence.model_validate_json(path.read_text(encoding="utf-8"))
