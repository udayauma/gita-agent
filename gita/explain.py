"""Where a sent lesson came from (docs/mvp_spec.md M-12).

``gita explain <date>`` prints the lesson record for that day beside the stored clips
it was made from: his Telugu, its English, the clip IDs and the times. Everything here
is read-only and pure: a record and the stored clips go in, text comes out. No model
is called and nothing is written.
"""

import re
from collections.abc import Mapping
from datetime import date

from gita.compose.render import mmss, subject
from gita.models import LessonRecord, Segment, TeacherPassage

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")

WRITTEN_BY_A_MODEL = "written by a model"

_VERSE_SOURCES = {
    "subject": "the lesson is about them",
    "cited": "he named them in this stretch of his talk",
    "related": "chosen by the system as close in meaning; he did not name them",
}


def parse_day(text: str) -> date | None:
    """A date written as YYYY-MM-DD, or ``None`` if it is anything else."""
    if not _DAY.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _labelled(label: str, text: str, generated: bool = True) -> list[str]:
    mark = f" ({WRITTEN_BY_A_MODEL})" if generated else ""
    return [f"{label}{mark}:", f"  {text.strip()}", ""]


def _verse_lines(record: LessonRecord) -> list[str]:
    if not record.verses:
        return ["Verses shown: none (verse_source: none)"]
    refs = ", ".join(str(verse.ref) for verse in record.verses)
    lines = [f"Verses shown: {refs} (verse_source: {record.verse_source})"]
    lines.append(f"  {_VERSE_SOURCES[record.verse_source]}")
    if record.also_cited:
        also = ", ".join(str(ref) for ref in record.also_cited)
        lines.append(f"  He also names, not shown in full: {also}")
    return lines


def _clip_lines(
    number: int, segment_id: str, segment: Segment | None, lesson_transcript: str
) -> list[str]:
    lines = [f"{number}. {segment_id}"]
    if segment is None:
        lines += ["   MISSING: this clip is not among the stored segments", ""]
        return lines
    lines += [
        f"   Time: {mmss(segment.start_s)} to {mmss(segment.end_s)}",
        f"   Link: {segment.link}",
    ]
    if segment.transcript_version != lesson_transcript:
        lines.append(
            f"   Note: the stored clip is transcript version {segment.transcript_version}; "
            f"the lesson was made from {lesson_transcript}"
        )
    lines += [f"   Telugu: {segment.telugu.strip()}", f"   English: {segment.english.strip()}", ""]
    return lines


def _teacher_lines(
    teacher: TeacherPassage, segments: Mapping[str, Segment], lesson_transcript: str
) -> list[str]:
    span = mmss(teacher.start_s)
    if teacher.end_s is not None:
        span = f"{span} to {mmss(teacher.end_s)}"
    count = len(teacher.segment_ids)
    lines = [
        f"His clips: {count} from video {teacher.video_id}, {span}",
        f"  {teacher.link}",
        "",
    ]
    for number, segment_id in enumerate(teacher.segment_ids, start=1):
        lines += _clip_lines(number, segment_id, segments.get(segment_id), lesson_transcript)
    return lines


def explain_lesson(record: LessonRecord, segments: Mapping[str, Segment]) -> str:
    """The lesson's sources as text: what it was made from, then what was sent."""
    made = record.provenance
    lines = [
        f"Lesson {record.lesson_no}, sent on {record.lesson_date.isoformat()}",
        f"Subject: {subject(record)}",
        "",
        "Made with",
        f"  Model: {made.model_id}",
        f"  Prompt version: {made.prompt_version}",
        f"  Canon commit: {made.canon_commit[:7]}",
        f"  Transcript version: {made.transcript_version}",
        "",
        *_verse_lines(record),
        "",
    ]
    if record.teacher is None:
        lines += ["No teacher passage: this lesson was sent from the canon alone.", ""]
    else:
        lines += _teacher_lines(record.teacher, segments, made.transcript_version)

    lines += ["What was sent", ""]
    if record.teacher is not None:
        lines += _labelled("His passage, condensed", record.teacher.paraphrase)
    if record.about.strip():
        lines += _labelled("Today's lesson", record.about)
    if record.what_it_means.strip():
        lines += _labelled("What it means", record.what_it_means)
    if record.thought.strip():
        lines += _labelled("Thought", record.thought)
    lines += _labelled("Question", record.question)
    return "\n".join(lines).rstrip() + "\n"
