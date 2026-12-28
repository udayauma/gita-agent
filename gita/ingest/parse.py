"""Turn one window's model output into segments, and grade how far to trust it.

The model's own confidence is only a starting point; it can lower a grade, never raise
one above what the checks here allow (docs/content_spec.md section 4.4). The MVP uses
three signals: the model's self-report, whether the output parses cleanly, and whether
the Telugu field is actually in Telugu script.
"""

import json
import re
from typing import Any

from gita.ingest.windows import Window
from gita.models import Confidence, Segment, VerseRef

_TIMESTAMP = re.compile(r"^(?:(\d+):)?(\d{1,3}):(\d{2})$")
_GRADES: tuple[Confidence, ...] = ("low", "medium", "high")

# The model's timestamps are approximate. An end time a little past the clip is clamped
# to the clip; one far past it means the timestamps cannot be trusted at all.
CLIP_TOLERANCE_S = 90.0
# Real output has stopped minutes early or skipped stretches while reporting high
# confidence. A window must account for its whole clip, give or take this much.
COVERAGE_SLACK_S = 45.0
# Share of non-space characters in the Telugu field that must be Telugu script.
# He code-switches into English and quotes Sanskrit, so this is well below one.
MIN_TELUGU_FRACTION = 0.6
MIN_SCRIPT_SAMPLE = 20
SILENCE_MARKER = "[...]"


class WindowParseError(ValueError):
    """The model's output for a window cannot be used at all."""


def parse_timestamp(text: str) -> float:
    match = _TIMESTAMP.match(text.strip())
    if match is None:
        raise WindowParseError(f"not a timestamp: {text!r}")
    hours, minutes, seconds = match.group(1), int(match.group(2)), int(match.group(3))
    if seconds >= 60:
        raise WindowParseError(f"not a timestamp: {text!r}")
    return float((int(hours) if hours else 0) * 3600 + minutes * 60 + seconds)


def lowest(*grades: Confidence) -> Confidence:
    return min(grades, key=_GRADES.index)


def telugu_fraction(text: str) -> float:
    letters = [char for char in text if not char.isspace()]
    if not letters:
        return 0.0
    return sum("\u0c00" <= char <= "\u0c7f" for char in letters) / len(letters)


def script_grade(telugu: str) -> tuple[Confidence, str]:
    sample = "".join(char for char in telugu if not char.isspace())
    if len(sample) < MIN_SCRIPT_SAMPLE:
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
) -> list[Segment]:
    """Every passage in this window's clip, with times measured from the start of the video.

    Neighbouring windows overlap, so their passages are reconciled afterwards by
    ``stitch``; deciding here, one window at a time, can lose speech at a boundary.
    """
    try:
        data = json.loads(raw_json)
        model_grade: Confidence = data["confidence"]
        model_reason = str(data.get("confidence_reason", ""))
        raw_segments: list[dict[str, Any]] = data["segments"]
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise WindowParseError(
            f"{video_id} {window.name}: output is not the expected JSON"
        ) from error
    if model_grade not in _GRADES or not isinstance(raw_segments, list) or not raw_segments:
        raise WindowParseError(f"{video_id} {window.name}: no usable segments")

    clip_length = float(window.clip_end_s - window.clip_start_s)
    spans: list[tuple[float, float, dict[str, Any]]] = []
    previous_end = 0.0
    for item in raw_segments:
        try:
            start, end = parse_timestamp(str(item["start"])), parse_timestamp(str(item["end"]))
        except KeyError as error:
            raise WindowParseError(f"{video_id} {window.name}: passage without times") from error
        if end <= start or start < previous_end or end > clip_length + CLIP_TOLERANCE_S:
            raise WindowParseError(f"{video_id} {window.name}: timestamps out of order or range")
        if start - previous_end > COVERAGE_SLACK_S:
            raise WindowParseError(
                f"{video_id} {window.name}: incomplete, nothing between "
                f"{previous_end:.0f}s and {start:.0f}s of the clip"
            )
        previous_end = end
        spans.append((min(start, clip_length), min(end, clip_length), item))
    if previous_end < clip_length - COVERAGE_SLACK_S:
        raise WindowParseError(
            f"{video_id} {window.name}: incomplete, stops at {previous_end:.0f}s "
            f"of a {clip_length:.0f}s clip"
        )

    segments: list[Segment] = []
    for start, end, item in spans:
        telugu, english = str(item.get("telugu", "")).strip(), str(item.get("english", "")).strip()
        if telugu == SILENCE_MARKER:
            continue
        if not telugu or not english:
            raise WindowParseError(
                f"{video_id} {window.name}: a passage is missing its transcript or translation"
            )
        if end <= start:
            continue
        start_s, end_s = window.clip_start_s + start, window.clip_start_s + end
        grade, reason = script_grade(telugu)
        segments.append(
            Segment(
                segment_id=f"{video_id}:{window.name}:{int(start_s):05d}",
                source_id=source_id,
                video_id=video_id,
                start_s=start_s,
                end_s=end_s,
                telugu=telugu,
                english=english,
                verse_refs=parse_verse_refs(item.get("verse_refs", [])),
                other_refs=tuple(str(ref) for ref in item.get("other_refs", [])),
                confidence=lowest(model_grade, grade),
                confidence_reason=reason or model_reason,
                model_id=model_id,
                prompt_version=prompt_version,
                transcript_version=transcript_version,
            )
        )
    return segments


# When joining two windows, a passage from the later one is kept if it runs at least
# this far past what the earlier one already covered.
STITCH_TOLERANCE_S = 5.0


def stitch(per_window: list[tuple[Window, list[Segment]]]) -> list[Segment]:
    """Join the windows of one video so that no speech is lost at a boundary.

    Each window keeps the passages that start inside its core. The next window then
    contributes every passage that reaches past the end of what has been kept so far.
    Because each window accounts for its whole clip, this leaves no hole; at worst one
    passage at a boundary repeats part of its neighbour.
    """
    kept: list[Segment] = []
    covered_until = 0.0
    for window, segments in sorted(per_window, key=lambda pair: pair[0].index):
        for segment in sorted(segments, key=lambda item: item.start_s):
            if segment.start_s >= window.core_end_s:
                continue
            if kept and segment.end_s <= covered_until + STITCH_TOLERANCE_S:
                continue
            kept.append(segment)
            covered_until = max(covered_until, segment.end_s)
    return kept
