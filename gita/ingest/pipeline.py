"""Ingest one video: transcribe each window once, then assemble its segments.

Idempotent by construction (M-11). A window's model output is saved, together with the
settings and clip that produced it, as soon as it has passed the checks. A saved window
is the record that the window is done: a rerun skips it and pays nothing. Segments are
always rebuilt from every saved window, so a partial or limited run never discards work
that an earlier run stored.
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import Field

from gita.files import write_atomically
from gita.ingest.parse import (
    SparseWindowError,
    WindowParseError,
    grade_against_video,
    parse_window,
)
from gita.ingest.transcribe import Transcriber, WindowResult
from gita.ingest.windows import Window, plan_windows
from gita.models import Record, Segment

logger = logging.getLogger(__name__)

PARSE_ATTEMPTS = 3


class Video(Record):
    source_id: str = Field(min_length=1)
    video_id: str = Field(min_length=1)
    duration_s: int = Field(gt=0)
    title: str = ""


class TranscriptionSettings(Record):
    model_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    window_s: int = Field(default=120, gt=0)
    overlap_s: int = Field(default=10, ge=0)


class RetrievalSettings(Record):
    embedding_model_id: str = Field(min_length=1)
    # Centred cosine similarity a passage must reach to be offered without a citation.
    similarity_threshold: float = Field(ge=-1.0, le=1.0)
    # Whether a talk-led lesson in which he names no verse is given the verse closest
    # in meaning. Off since 2026-12-31: the owner found the choice arbitrary, and the
    # threshold was never tuned. A verse is shown only when he names one.
    suggest_verses: bool = False


class CompositionSettings(Record):
    model_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    # Prompt version for grouping a talk's clips into lessons.
    grouping_prompt_version: str = Field(min_length=1)


class EvaluationSettings(Record):
    # The judge scores what the writer produced; it must be a different model.
    judge_model_id: str = Field(min_length=1)
    judge_prompt_version: str = Field(min_length=1)
    # The prompt for the reader's check on the question before a lesson is sent.
    question_judge_prompt_version: str = "v1"
    # The prompt for checking the line at the top of a lesson against his clips.
    about_judge_prompt_version: str = "v1"
    # A fixed set of lessons, so that runs can be compared with one another.
    faithfulness_lessons: tuple[int, ...] = Field(min_length=1)
    # How far the score may fall below the baseline before it counts as drift.
    drift_tolerance: float = Field(ge=0.0, le=1.0)


class Manifest(Record):
    pack_id: str
    teacher: str
    teacher_honorific: str
    language: str
    sources: tuple[dict[str, str], ...]
    transcription: TranscriptionSettings
    retrieval: RetrievalSettings
    composition: CompositionSettings
    evaluation: EvaluationSettings
    videos: tuple[Video, ...]

    def models_in_use(self) -> dict[str, str]:
        return {
            "transcription": self.transcription.model_id,
            "composition": self.composition.model_id,
            "matching": self.retrieval.embedding_model_id,
            "judging": self.evaluation.judge_model_id,
        }

    def video(self, video_id: str) -> Video:
        for video in self.videos:
            if video.video_id == video_id:
                return video
        raise KeyError(video_id)


class StoredWindow(Record):
    """One window's accepted output, with what produced it. Written once."""

    result: WindowResult
    model_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    clip_start_s: int = Field(ge=0)
    clip_end_s: int = Field(gt=0)
    # True when every attempt came back with little speech and the last was kept anyway.
    sparse: bool = False


class IngestReport(Record):
    video_id: str
    windows_total: int
    windows_transcribed: int
    windows_skipped: int
    windows_missing: int
    segments: int
    input_tokens: int
    output_tokens: int


class IngestError(RuntimeError):
    """Stored output does not fit the current plan and must not be silently reused."""


def read_manifest(path: Path) -> Manifest:
    return Manifest.model_validate_json(path.read_text(encoding="utf-8"))


def raw_path(data_dir: Path, video_id: str, window: Window) -> Path:
    return data_dir / "raw" / video_id / f"{window.name}.json"


def segments_path(data_dir: Path, video_id: str) -> Path:
    return data_dir / "segments" / f"{video_id}.jsonl"


def _check_clip(stored: StoredWindow, video: Video, window: Window) -> None:
    if (stored.clip_start_s, stored.clip_end_s) != (window.clip_start_s, window.clip_end_s):
        raise IngestError(
            f"{video.video_id} {window.name}: stored output is for the clip "
            f"{stored.clip_start_s}-{stored.clip_end_s}s but the plan now says "
            f"{window.clip_start_s}-{window.clip_end_s}s. Nothing was requested. Move "
            f"the raw folder for {video.video_id} aside and ingest this video again."
        )


def _parse(
    stored: StoredWindow, video: Video, window: Window, transcript_version: str
) -> Segment | None:
    _check_clip(stored, video, window)
    return parse_window(
        stored.result.raw_json,
        window=window,
        video_id=video.video_id,
        source_id=video.source_id,
        model_id=stored.model_id,
        prompt_version=stored.prompt_version,
        transcript_version=transcript_version,
        accept_sparse=stored.sparse,
    )


def _read_stored(data_dir: Path, video: Video, window: Window) -> StoredWindow | None:
    path = raw_path(data_dir, video.video_id, window)
    if not path.exists():
        return None
    return StoredWindow.model_validate_json(path.read_text(encoding="utf-8"))


def _transcribe_window(
    transcriber: Transcriber,
    video: Video,
    window: Window,
    prompt: str,
    data_dir: Path,
    settings: TranscriptionSettings,
) -> list[WindowResult]:
    """Transcribe one window, asking again if the output is unusable or incomplete.

    Only output that parses and holds enough speech for its clip is saved, because a saved window is
    never asked for again. Every attempt is returned so its tokens are counted.
    """
    attempts: list[WindowResult] = []
    for attempt in range(1, PARSE_ATTEMPTS + 1):
        result = transcriber.transcribe(video.video_id, window, prompt)
        attempts.append(result)
        stored = StoredWindow(
            result=result,
            model_id=settings.model_id,
            prompt_version=settings.prompt_version,
            clip_start_s=window.clip_start_s,
            clip_end_s=window.clip_end_s,
        )
        try:
            _parse(stored, video, window, "check")
        except SparseWindowError as error:
            logger.warning("attempt %d of %d sparse: %s", attempt, PARSE_ATTEMPTS, error)
            if attempt < PARSE_ATTEMPTS:
                continue
            # Still sparse after every attempt: most likely a real pause. Keep it,
            # marked, so the video can finish; it is graded low and stays out of lessons.
            stored = stored.model_copy(update={"sparse": True})
        except WindowParseError as error:
            logger.warning("attempt %d of %d unusable: %s", attempt, PARSE_ATTEMPTS, error)
            if attempt == PARSE_ATTEMPTS:
                raise
            continue
        path = raw_path(data_dir, video.video_id, window)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomically(path, stored.model_dump_json().encode("utf-8"))
        logger.info(
            "transcribed %s %s in %.0fs (%d tokens in, %d out)",
            video.video_id,
            window.name,
            result.seconds,
            result.input_tokens,
            result.output_tokens,
        )
        break
    return attempts


def ingest_video(
    video: Video,
    *,
    settings: TranscriptionSettings,
    prompt: str,
    transcriber: Transcriber,
    data_dir: Path,
    transcript_version: str,
    max_windows: int | None = None,
    parallel: int = 1,
) -> IngestReport:
    """Transcribe up to ``max_windows`` missing windows, then rebuild the segment file.

    ``max_windows`` limits new model calls only. The segment file is always assembled
    from every window that has stored output, including those from earlier runs.
    """
    windows = plan_windows(video.duration_s, settings.window_s, settings.overlap_s)
    # Before spending anything: stored output from a different plan must stop the run.
    for window in windows:
        existing = _read_stored(data_dir, video, window)
        if existing is not None:
            _check_clip(existing, video, window)
    missing = [w for w in windows if not raw_path(data_dir, video.video_id, w).exists()]
    pending = missing if max_windows is None else missing[: max(0, max_windows)]

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        results = list(
            pool.map(
                lambda window: _transcribe_window(
                    transcriber, video, window, prompt, data_dir, settings
                ),
                pending,
            )
        )

    stored_windows = 0
    passages: list[Segment] = []
    for window in windows:
        stored = _read_stored(data_dir, video, window)
        if stored is None:
            continue
        stored_windows += 1
        passage = _parse(stored, video, window, transcript_version)
        if passage is not None:
            passages.append(passage)
    segments = grade_against_video(passages)
    if stored_windows:
        write_segments(segments, segments_path(data_dir, video.video_id))
    return IngestReport(
        video_id=video.video_id,
        windows_total=len(windows),
        windows_transcribed=len(pending),
        windows_skipped=len(windows) - len(missing),
        windows_missing=len(windows) - stored_windows,
        segments=len(segments),
        input_tokens=sum(r.input_tokens for attempts in results for r in attempts),
        output_tokens=sum(r.output_tokens for attempts in results for r in attempts),
    )


def write_segments(segments: list[Segment], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(
        json.dumps(segment.model_dump(mode="json"), ensure_ascii=False) + "\n"
        for segment in segments
    )
    write_atomically(path, lines.encode("utf-8"))


def read_segments(path: Path) -> list[Segment]:
    return [
        Segment.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
