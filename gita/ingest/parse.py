"""Turn one window's model output into one passage, and grade how far to trust it.

One window, one passage. The passage's start and end are the window's clip, taken
from the plan and never from the model, because the model's own timestamps proved to
be invented (see ``gita.ingest.windows``).

Completeness is judged from outside the model too. The amount of Telugu per second of
clip is compared with a floor here, and with the rest of the video when it is
assembled (``grade_against_video``). The model's own confidence can lower a grade,
never raise one above what these checks allow (docs/content_spec.md section 4.4).
"""

import json
import statistics
from typing import Any

from gita.ingest.windows import Window
from gita.models import Confidence, Segment, VerseRef

_GRADES: tuple[Confidence, ...] = ("low", "medium", "high")

# Share of non-space characters in the Telugu field that must be Telugu script.
# He code-switches into English and quotes Sanskrit, so this is well below one.
MIN_TELUGU_FRACTION = 0.6
MIN_SCRIPT_SAMPLE = 20
SILENCE_MARKER = "[...]"

# Measured on the first video: about 11 non-space Telugu characters per second of
# speech. A clip far below this was cut short or thinned out, and is asked for again.
MIN_CHARS_PER_SECOND = 4.0
# Only clips long enough for the rate to mean something are held to the floor.
MIN_SECONDS_FOR_RATE = 30
# Against the video's own median: below this share a passage is marked down.
SPARSE_SHARE_OF_MEDIAN = 0.6


class WindowParseError(ValueError):
    """The model's output for a window cannot be used at all."""


class SparseWindowError(WindowParseError):
    """Well-formed output with too little speech for its clip.

    Either the model thinned it out, or the clip really is mostly pause, music or
    someone else's introduction. Asking again separates the two often enough; if it
    stays sparse it is kept at ``low`` so that ingestion is never blocked by a pause.
    """


def lowest(*grades: Confidence) -> Confidence:
    return min(grades, key=_GRADES.index)


def speech_chars(text: str) -> int:
    return sum(not char.isspace() for char in text)


def telugu_fraction(text: str) -> float:
    letters = [char for char in text if not char.isspace()]
    if not letters:
        return 0.0
    return sum("\u0c00" <= char <= "\u0c7f" for char in letters) / len(letters)


def script_grade(telugu: str) -> tuple[Confidence, str]:
    if speech_chars(telugu) < MIN_SCRIPT_SAMPLE:
        return "high", ""
    if telugu_fraction(telugu) < MIN_TELUGU_FRACTION:
        return "low", "telugu field is mostly not in Telugu script"
    return "high", ""


def parse_verse_refs(raw: list[Any]) -> tuple[VerseRef, ...]:
    """Keep the references that are well-formed verse addresses; drop the rest."""
    refs: list[VerseRef] = []
    for item in raw:
        try:
            ref = VerseRef.parse(str(item))
        except ValueError:
            continue
        if ref not in refs:
            refs.append(ref)
    return tuple(refs)


def parse_window(
    raw_json: str,
    *,
    window: Window,
    video_id: str,
    source_id: str,
    model_id: str,
    prompt_version: str,
    transcript_version: str,
    accept_sparse: bool = False,
) -> Segment | None:
    """The passage for this window, or ``None`` if the clip holds no speech of his.

    Raises ``WindowParseError`` when the output is malformed or lacks a transcript or
    a translation, and ``SparseWindowError`` when it holds too little speech for the
    length of the clip. With ``accept_sparse`` a sparse passage is returned graded
    ``low`` instead, which keeps it out of lessons.
    """
    where = f"{video_id} {window.name}"
    try:
        data = json.loads(raw_json)
        model_grade: Confidence = data["confidence"]
        model_reason = str(data.get("confidence_reason", ""))
        telugu = str(data["telugu"]).strip()
        english = str(data["english"]).strip()
        verse_refs = data.get("verse_refs", [])
        other_refs = data.get("other_refs", [])
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise WindowParseError(f"{where}: output is not the expected JSON") from error
    if model_grade not in _GRADES or not isinstance(verse_refs, list):
        raise WindowParseError(f"{where}: output is not the expected JSON")
    if not isinstance(other_refs, list):
        raise WindowParseError(f"{where}: output is not the expected JSON")

    if telugu == SILENCE_MARKER:
        return None
    if not telugu or not english:
        raise WindowParseError(f"{where}: the passage is missing its transcript or translation")

    grade, reason = script_grade(telugu)
    rate = speech_chars(telugu) / window.clip_seconds
    if window.clip_seconds >= MIN_SECONDS_FOR_RATE and rate < MIN_CHARS_PER_SECOND:
        sparse = (
            f"sparse: {rate:.1f} characters of Telugu per second for a {window.clip_seconds}s clip"
        )
        if not accept_sparse:
            raise SparseWindowError(f"{where}: incomplete, {sparse}")
        grade, reason = "low", "; ".join(part for part in (reason, sparse) if part)

    return Segment(
        segment_id=f"{video_id}:{window.name}:{window.clip_start_s:05d}",
        source_id=source_id,
        video_id=video_id,
        start_s=float(window.clip_start_s),
        end_s=float(window.clip_end_s),
        telugu=telugu,
        english=english,
        verse_refs=parse_verse_refs(verse_refs),
        other_refs=tuple(str(ref) for ref in other_refs),
        confidence=lowest(model_grade, grade),
        confidence_reason=reason or model_reason,
        model_id=model_id,
        prompt_version=prompt_version,
        transcript_version=transcript_version,
    )


def chars_per_second(segment: Segment) -> float:
    return speech_chars(segment.telugu) / (segment.end_s - segment.start_s)


def grade_against_video(segments: list[Segment]) -> list[Segment]:
    """Mark down passages that are sparse next to the rest of the same video.

    A passage well below the video's median rate of speech may be a real pause or a
    recitation, or the model may have thinned it out. It cannot be told which from
    here, so the passage is kept and capped at ``medium`` with the reason recorded.
    """
    rated = [s for s in segments if s.end_s - s.start_s >= MIN_SECONDS_FOR_RATE]
    if len(rated) < 3:
        return list(segments)
    median = statistics.median(chars_per_second(segment) for segment in rated)
    graded: list[Segment] = []
    for segment in segments:
        rate = chars_per_second(segment)
        is_rated = segment.end_s - segment.start_s >= MIN_SECONDS_FOR_RATE
        if is_rated and rate < SPARSE_SHARE_OF_MEDIAN * median:
            note = f"sparse: {rate:.1f} characters per second against a median of {median:.1f}"
            segment = segment.model_copy(
                update={
                    "confidence": lowest(segment.confidence, "medium"),
                    "confidence_reason": "; ".join(
                        part for part in (segment.confidence_reason, note) if part
                    ),
                }
            )
        graded.append(segment)
    return graded
