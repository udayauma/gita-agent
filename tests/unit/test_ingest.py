"""Ingestion: windows, parsing and grading, and the idempotent pipeline.

All passage text here is invented; none of it is the teacher's.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from gita.ingest.parse import (
    WindowParseError,
    lowest,
    parse_timestamp,
    parse_verse_refs,
    parse_window,
    script_grade,
    telugu_fraction,
)
from gita.ingest.pipeline import (
    TranscriptionSettings,
    Video,
    ingest_video,
    raw_path,
    read_manifest,
    read_segments,
    segments_path,
)
from gita.ingest.transcribe import WindowResult, video_url
from gita.ingest.windows import Window, plan_windows
from gita.models import VerseRef

INVENTED_TELUGU = "ఇది పరీక్ష కోసం కల్పించిన వాక్యం మాత్రమే"
INVENTED_ENGLISH = "This is a sentence invented only for a test."
SETTINGS = TranscriptionSettings(model_id="test-model", prompt_version="transcribe_v1")
VIDEO = Video(source_id="gita", video_id="vid123", duration_s=1500, title="Invented title")


def passage(start: str, end: str, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "start": start,
        "end": end,
        "telugu": INVENTED_TELUGU,
        "english": INVENTED_ENGLISH,
        "verse_refs": [],
        "other_refs": [],
    }
    item.update(overrides)
    return item


def output(*passages: dict[str, Any], confidence: str = "high", reason: str = "") -> str:
    return json.dumps(
        {"confidence": confidence, "confidence_reason": reason, "segments": list(passages)},
        ensure_ascii=False,
    )


def parse(raw: str, window: Window) -> list[Any]:
    return parse_window(
        raw,
        window=window,
        video_id="vid123",
        source_id="gita",
        model_id="test-model",
        prompt_version="transcribe_v1",
        transcript_version="test",
    )


class TestPlanWindows:
    def test_cores_tile_the_video_and_clips_overlap(self) -> None:
        windows = plan_windows(1500, window_s=600, overlap_s=30)
        assert [(w.core_start_s, w.core_end_s) for w in windows] == [
            (0, 600),
            (600, 1200),
            (1200, 1500),
        ]
        assert [(w.clip_start_s, w.clip_end_s) for w in windows] == [
            (0, 630),
            (570, 1230),
            (1170, 1500),
        ]
        assert [w.name for w in windows] == ["w000", "w001", "w002"]

    def test_short_video_is_one_window(self) -> None:
        (window,) = plan_windows(240)
        assert (window.clip_start_s, window.clip_end_s) == (0, 240)

    def test_exact_multiple_has_no_empty_tail(self) -> None:
        assert len(plan_windows(1200)) == 2

    def test_every_moment_is_owned_by_exactly_one_window(self) -> None:
        windows = plan_windows(1500)
        for moment in (0, 599.5, 600, 1199.9, 1200, 1499):
            assert sum(window.owns(moment) for window in windows) == 1

    @pytest.mark.parametrize(
        ("duration", "window", "overlap"), [(0, 600, 30), (100, 0, 0), (100, 30, 30)]
    )
    def test_rejects_nonsense(self, duration: int, window: int, overlap: int) -> None:
        with pytest.raises(ValueError):
            plan_windows(duration, window, overlap)


class TestTimestampsAndGrades:
    @pytest.mark.parametrize(
        ("text", "seconds"), [("00:00", 0), ("09:25", 565), ("1:02:03", 3723), (" 10:31 ", 631)]
    )
    def test_parses(self, text: str, seconds: float) -> None:
        assert parse_timestamp(text) == seconds

    @pytest.mark.parametrize("text", ["", "5", "1:75", "ab:cd", "1:2:3:4"])
    def test_rejects(self, text: str) -> None:
        with pytest.raises(WindowParseError):
            parse_timestamp(text)

    def test_lowest_grade_wins(self) -> None:
        assert lowest("high", "medium") == "medium"
        assert lowest("low", "high", "medium") == "low"

    def test_telugu_text_passes_the_script_check(self) -> None:
        assert telugu_fraction(INVENTED_TELUGU) == 1.0
        assert script_grade(INVENTED_TELUGU)[0] == "high"

    def test_code_switching_is_tolerated(self) -> None:
        assert script_grade(INVENTED_TELUGU + " court oath")[0] == "high"

    def test_english_in_the_telugu_field_is_low(self) -> None:
        grade, reason = script_grade("This whole passage was written in English by mistake.")
        assert grade == "low"
        assert "Telugu script" in reason

    def test_very_short_text_is_not_judged(self) -> None:
        assert script_grade("OK")[0] == "high"

    def test_verse_refs_keep_valid_and_drop_the_rest(self) -> None:
        refs = parse_verse_refs(["2.47", "gita:2.48", "19.1", "2.47", " 18.66 ", 7])
        assert refs == (VerseRef(chapter=2, verse=47), VerseRef(chapter=18, verse=66))


FILLER = "(invented filler)"


def at(seconds: int) -> str:
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def covering(window: Window, *passages: dict[str, Any], **kwargs: Any) -> str:
    """Model output that accounts for the whole clip, with filler around the passages."""
    length = window.clip_end_s - window.clip_start_s
    items = list(passages)
    if parse_timestamp(items[0]["start"]) > 0:
        items.insert(0, passage("00:00", items[0]["start"], english=FILLER))
    if parse_timestamp(items[-1]["end"]) < length:
        items.append(passage(items[-1]["end"], at(length), english=FILLER))
    return output(*items, **kwargs)


def kept(raw: str, window: Window) -> list[Any]:
    return [segment for segment in parse(raw, window) if segment.english != FILLER]


class TestParseWindow:
    FIRST = plan_windows(1500)[0]
    SECOND = plan_windows(1500)[1]

    def test_times_are_measured_from_the_start_of_the_video(self) -> None:
        (segment,) = kept(covering(self.SECOND, passage("00:40", "01:40")), self.SECOND)
        assert (segment.start_s, segment.end_s) == (610.0, 670.0)
        assert segment.segment_id == "vid123:w001:00610"
        assert segment.link.endswith("v=vid123&t=610s")

    def test_passage_in_the_overlap_belongs_to_one_window_only(self) -> None:
        # The same stretch of video, 580s to 620s, heard by both windows.
        from_first = kept(covering(self.FIRST, passage("09:40", "10:20")), self.FIRST)
        from_second = kept(covering(self.SECOND, passage("00:10", "00:50")), self.SECOND)
        assert len(from_first) + len(from_second) == 1
        assert from_second[0].start_s == 580.0

    def test_carries_references_and_provenance(self) -> None:
        raw = covering(
            self.SECOND,
            passage("00:40", "01:40", verse_refs=["2.47", "nonsense"], other_refs=["Ramayana"]),
        )
        (segment,) = kept(raw, self.SECOND)
        assert segment.verse_refs == (VerseRef(chapter=2, verse=47),)
        assert segment.other_refs == ("Ramayana",)
        assert (segment.model_id, segment.prompt_version, segment.transcript_version) == (
            "test-model",
            "transcribe_v1",
            "test",
        )

    def test_model_confidence_can_lower_the_grade(self) -> None:
        raw = covering(
            self.SECOND,
            passage("00:40", "01:40"),
            confidence="medium",
            reason="a quotation was unclear",
        )
        (segment,) = kept(raw, self.SECOND)
        assert segment.confidence == "medium"
        assert segment.confidence_reason == "a quotation was unclear"

    def test_checks_can_lower_the_grade_below_the_models(self) -> None:
        raw = covering(
            self.SECOND,
            passage("00:40", "01:40", telugu="Entirely English text in the Telugu field here."),
        )
        (segment,) = kept(raw, self.SECOND)
        assert segment.confidence == "low"
        assert not segment.usable_in_lessons

    def test_silence_and_empty_passages_are_dropped(self) -> None:
        raw = covering(
            self.SECOND,
            passage("00:40", "01:00", telugu="[...]", english="[music]"),
            passage("01:00", "01:30", english="  "),
            passage("01:30", "02:10"),
        )
        assert len(kept(raw, self.SECOND)) == 1

    def test_an_end_time_slightly_past_the_clip_is_clamped(self) -> None:
        # Seen in real output: an 11:00 end on a 10:30 clip.
        raw = output(passage("00:00", "09:31"), passage("09:31", "11:00"))
        segments = parse(raw, self.FIRST)
        assert segments[-1].end_s <= self.FIRST.clip_end_s

    def test_output_that_stops_early_is_refused(self) -> None:
        # Seen in real output: three passages covering two minutes of an eleven-minute clip.
        raw = output(
            passage("00:00", "00:42"), passage("00:42", "01:40"), passage("01:40", "02:00")
        )
        with pytest.raises(WindowParseError, match="incomplete, stops at 120s"):
            parse(raw, self.FIRST)

    def test_output_with_a_hole_in_it_is_refused(self) -> None:
        raw = output(passage("00:00", "02:00"), passage("06:00", "10:30"))
        with pytest.raises(WindowParseError, match="nothing between 120s and 360s"):
            parse(raw, self.FIRST)

    def test_output_that_starts_late_is_refused(self) -> None:
        with pytest.raises(WindowParseError, match="incomplete"):
            parse(output(passage("03:00", "10:30")), self.FIRST)

    @pytest.mark.parametrize(
        "raw",
        [
            "not json",
            json.dumps({"segments": []}),
            output(),
            json.dumps(
                {
                    "confidence": "certain",
                    "confidence_reason": "",
                    "segments": [passage("00:00", "10:30")],
                }
            ),
            output(passage("01:00", "00:30")),
            output(passage("00:00", "06:00"), passage("05:30", "10:30")),
            output(passage("00:00", "30:00")),
            output(passage("0", "1")),
            json.dumps(
                {"confidence": "high", "confidence_reason": "", "segments": [{"telugu": "x"}]}
            ),
        ],
    )
    def test_unusable_output_is_refused(self, raw: str) -> None:
        with pytest.raises(WindowParseError):
            parse(raw, self.FIRST)


class FakeTranscriber:
    def __init__(self, bad_first: int = 0, bad_output: str = "not json") -> None:
        self.calls: list[tuple[str, str]] = []
        self.attempts = 0
        self.bad_first = bad_first
        self.bad_output = bad_output

    def transcribe(self, video_id: str, window: Window, prompt: str) -> WindowResult:
        self.calls.append((video_id, window.name))
        self.attempts += 1
        if self.attempts <= self.bad_first:
            return WindowResult(
                raw_json=self.bad_output, input_tokens=1000, output_tokens=100, seconds=0.1
            )
        length = window.clip_end_s - window.clip_start_s
        offset = window.core_start_s - window.clip_start_s

        passages = []
        if offset:
            passages.append(passage("00:00", at(offset)))
        passages.append(passage(at(offset), at(offset + 120), verse_refs=["2.47"]))
        passages.append(passage(at(offset + 120), at(length)))
        return WindowResult(
            raw_json=output(*passages),
            input_tokens=1000,
            output_tokens=100,
            seconds=0.1,
        )


class TestIngestVideo:
    def run(self, tmp_path: Path, transcriber: FakeTranscriber, **kwargs: Any) -> Any:
        return ingest_video(
            VIDEO,
            settings=SETTINGS,
            prompt="(prompt)",
            transcriber=transcriber,
            data_dir=tmp_path,
            transcript_version="test",
            **kwargs,
        )

    def test_transcribes_every_window_and_writes_segments(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber()
        report = self.run(tmp_path, transcriber)
        assert report.windows_total == 3
        assert report.windows_transcribed == 3
        assert report.segments == 6
        assert (report.input_tokens, report.output_tokens) == (3000, 300)
        segments = read_segments(segments_path(tmp_path, "vid123"))
        assert [segment.start_s for segment in segments] == [
            0.0,
            120.0,
            600.0,
            720.0,
            1200.0,
            1320.0,
        ]
        assert all(segment.telugu == INVENTED_TELUGU for segment in segments)

    def test_a_rerun_calls_the_model_for_nothing(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        again = FakeTranscriber()
        report = self.run(tmp_path, again)
        assert again.calls == []
        assert (report.windows_transcribed, report.windows_skipped) == (0, 3)
        assert (report.input_tokens, report.output_tokens) == (0, 0)
        assert report.segments == 6

    def test_only_missing_windows_are_transcribed(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        raw_path(tmp_path, "vid123", plan_windows(1500)[1]).unlink()
        again = FakeTranscriber()
        self.run(tmp_path, again)
        assert again.calls == [("vid123", "w001")]

    def test_stored_raw_output_is_never_overwritten(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        path = raw_path(tmp_path, "vid123", plan_windows(1500)[0])
        before = path.read_bytes()
        self.run(tmp_path, FakeTranscriber())
        assert path.read_bytes() == before

    def test_unusable_output_is_asked_for_again_and_its_tokens_counted(
        self, tmp_path: Path
    ) -> None:
        transcriber = FakeTranscriber(bad_first=2)
        report = self.run(tmp_path, transcriber, max_windows=1)
        assert transcriber.calls == [("vid123", "w000")] * 3
        assert report.segments == 2
        assert (report.input_tokens, report.output_tokens) == (3000, 300)

    def test_incomplete_output_is_asked_for_again(self, tmp_path: Path) -> None:
        stops_early = output(passage("00:00", "02:00"))
        transcriber = FakeTranscriber(bad_first=1, bad_output=stops_early)
        self.run(tmp_path, transcriber, max_windows=1)
        assert len(transcriber.calls) == 2

    def test_output_that_stays_unusable_is_never_saved(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber(bad_first=99)
        with pytest.raises(WindowParseError):
            self.run(tmp_path, transcriber, max_windows=1)
        assert len(transcriber.calls) == 3
        assert not raw_path(tmp_path, "vid123", plan_windows(1500)[0]).exists()

    def test_max_windows_limits_the_run(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber()
        report = self.run(tmp_path, transcriber, max_windows=1)
        assert transcriber.calls == [("vid123", "w000")]
        assert report.windows_total == 1

    def test_parallel_run_gives_the_same_segments(self, tmp_path: Path) -> None:
        self.run(tmp_path / "a", FakeTranscriber())
        self.run(tmp_path / "b", FakeTranscriber(), parallel=3)
        assert read_segments(segments_path(tmp_path / "a", "vid123")) == read_segments(
            segments_path(tmp_path / "b", "vid123")
        )

    def test_a_failed_window_keeps_the_finished_ones(self, tmp_path: Path) -> None:
        class FailsOnSecond(FakeTranscriber):
            def transcribe(self, video_id: str, window: Window, prompt: str) -> WindowResult:
                if window.index == 1:
                    raise RuntimeError("model unavailable")
                return super().transcribe(video_id, window, prompt)

        with pytest.raises(RuntimeError, match="model unavailable"):
            self.run(tmp_path, FailsOnSecond())
        windows = plan_windows(1500)
        assert raw_path(tmp_path, "vid123", windows[0]).exists()
        assert not raw_path(tmp_path, "vid123", windows[1]).exists()
        assert not segments_path(tmp_path, "vid123").exists()


class TestManifest:
    MANIFEST = (
        Path(__file__).resolve().parents[2] / "packs" / "chaganti-gita-telugu" / "manifest.json"
    )

    def test_lists_the_seventeen_videos_with_ids_and_durations_only(self) -> None:
        manifest = read_manifest(self.MANIFEST)
        assert len(manifest.videos) == 17
        assert len({video.video_id for video in manifest.videos}) == 17
        assert {video.source_id for video in manifest.videos} == {
            source["id"] for source in manifest.sources
        }
        assert manifest.video("RqyK89v_ZWo").duration_s == 3581

    def test_prompt_named_by_the_manifest_exists(self) -> None:
        manifest = read_manifest(self.MANIFEST)
        prompt = self.MANIFEST.parent / "prompts" / f"{manifest.transcription.prompt_version}.txt"
        assert "Never guess" in prompt.read_text(encoding="utf-8")

    def test_unknown_video_is_an_error(self) -> None:
        with pytest.raises(KeyError):
            read_manifest(self.MANIFEST).video("nope")


def test_video_url() -> None:
    assert video_url("vid123") == "https://www.youtube.com/watch?v=vid123"
