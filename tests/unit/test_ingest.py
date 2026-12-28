"""Ingestion: windows, parsing and grading, and the idempotent pipeline.

All passage text here is invented; none of it is the teacher's.
"""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from google import genai

from gita.ingest import transcribe as transcribe_module
from gita.ingest.parse import (
    WindowParseError,
    lowest,
    parse_timestamp,
    parse_verse_refs,
    parse_window,
    script_grade,
    stitch,
    telugu_fraction,
)
from gita.ingest.pipeline import (
    IngestError,
    TranscriptionSettings,
    Video,
    ingest_video,
    raw_path,
    read_manifest,
    read_segments,
    segments_path,
)
from gita.ingest.transcribe import (
    ATTEMPTS,
    TranscriptionError,
    VertexTranscriber,
    WindowResult,
    video_url,
)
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

    def test_cores_leave_no_gap_between_windows(self) -> None:
        windows = plan_windows(1500)
        assert windows[0].core_start_s == 0
        assert windows[-1].core_end_s == 1500
        for earlier, later in zip(windows, windows[1:], strict=False):
            assert earlier.core_end_s == later.core_start_s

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

    def test_returns_every_passage_in_the_clip_for_stitching(self) -> None:
        segments = parse(covering(self.SECOND, passage("00:10", "00:50")), self.SECOND)
        assert [(s.start_s, s.end_s) for s in segments] == [
            (570.0, 580.0),
            (580.0, 620.0),
            (620.0, 1230.0),
        ]

    def test_a_passage_without_a_translation_is_refused(self) -> None:
        raw = covering(self.SECOND, passage("00:40", "01:40", english="  "))
        with pytest.raises(WindowParseError, match="missing its transcript or translation"):
            parse(raw, self.SECOND)

    def test_a_passage_without_a_transcript_is_refused(self) -> None:
        raw = covering(self.SECOND, passage("00:40", "01:40", telugu=""))
        with pytest.raises(WindowParseError, match="missing its transcript or translation"):
            parse(raw, self.SECOND)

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

    def test_marked_silence_is_dropped(self) -> None:
        raw = covering(
            self.SECOND,
            passage("00:40", "01:00", telugu="[...]", english="[music]"),
            passage("01:00", "02:10"),
        )
        assert [s.start_s for s in kept(raw, self.SECOND)] == [630.0]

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


class TestStitch:
    WINDOWS = plan_windows(1500)

    def segments(self, window: Window, *spans: tuple[int, int]) -> tuple[Window, list[Any]]:
        """Passages given in video seconds, as that window's model output would hold them."""
        raw = output(
            *(passage(at(a - window.clip_start_s), at(b - window.clip_start_s)) for a, b in spans)
        )
        return window, parse(raw, window)

    def spans(self, stitched: list[Any]) -> list[tuple[float, float]]:
        return [(s.start_s, s.end_s) for s in stitched]

    def test_no_speech_is_lost_when_neighbours_cut_the_boundary_differently(self) -> None:
        # The reviewer's case: a midpoint rule drops 580-630 from the first window and
        # 570-620 from the second, losing 580-620 altogether.
        first = self.segments(self.WINDOWS[0], (0, 580), (580, 630))
        second = self.segments(self.WINDOWS[1], (570, 620), (620, 1230))
        stitched = stitch([first, second])
        assert self.spans(stitched) == [(0.0, 580.0), (580.0, 630.0), (620.0, 1230.0)]

    def test_every_second_of_the_video_is_covered(self) -> None:
        per_window = [
            self.segments(self.WINDOWS[0], (0, 300), (300, 560), (560, 630)),
            self.segments(self.WINDOWS[1], (570, 640), (640, 1190), (1190, 1230)),
            self.segments(self.WINDOWS[2], (1170, 1210), (1210, 1500)),
        ]
        stitched = stitch(per_window)
        covered = 0.0
        for start, end in self.spans(stitched):
            assert start <= covered
            covered = max(covered, end)
        assert covered == 1500.0

    def test_a_passage_already_covered_is_not_repeated(self) -> None:
        first = self.segments(self.WINDOWS[0], (0, 600), (600, 630))
        second = self.segments(self.WINDOWS[1], (570, 600), (600, 1230))
        assert self.spans(stitch([first, second])) == [(0.0, 600.0), (600.0, 1230.0)]

    def test_short_passages_within_a_window_are_kept(self) -> None:
        # The reviewer's case: 0-57 then 57-60 in one short clip; the tail must survive.
        (window,) = plan_windows(60)
        only = self.segments(window, (0, 57), (57, 60))
        assert self.spans(stitch([only])) == [(0.0, 57.0), (57.0, 60.0)]

    def test_short_passages_after_a_boundary_are_kept(self) -> None:
        first = self.segments(self.WINDOWS[0], (0, 580), (580, 630))
        second = self.segments(self.WINDOWS[1], (570, 628), (628, 632), (632, 1230))
        assert self.spans(stitch([first, second])) == [
            (0.0, 580.0),
            (580.0, 630.0),
            (628.0, 632.0),
            (632.0, 1230.0),
        ]

    def test_order_of_windows_given_does_not_matter(self) -> None:
        first = self.segments(self.WINDOWS[0], (0, 580), (580, 630))
        second = self.segments(self.WINDOWS[1], (570, 620), (620, 1230))
        assert stitch([second, first]) == stitch([first, second])

    def test_nothing_in_gives_nothing_out(self) -> None:
        assert stitch([]) == []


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

    def test_max_windows_limits_new_calls_only(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber()
        report = self.run(tmp_path, transcriber, max_windows=1)
        assert transcriber.calls == [("vid123", "w000")]
        assert (report.windows_total, report.windows_missing) == (3, 2)
        again = FakeTranscriber()
        report = self.run(tmp_path, again, max_windows=1)
        assert again.calls == [("vid123", "w001")]
        assert (report.windows_skipped, report.windows_missing) == (1, 1)

    @pytest.mark.parametrize("limit", [0, 1])
    def test_a_limited_rerun_keeps_every_stored_passage(self, tmp_path: Path, limit: int) -> None:
        self.run(tmp_path, FakeTranscriber())
        before = segments_path(tmp_path, "vid123").read_bytes()
        again = FakeTranscriber()
        report = self.run(tmp_path, again, max_windows=limit)
        assert again.calls == []
        assert report.segments == 6
        assert segments_path(tmp_path, "vid123").read_bytes() == before

    def test_a_run_with_nothing_stored_writes_no_segment_file(self, tmp_path: Path) -> None:
        report = self.run(tmp_path, FakeTranscriber(), max_windows=0)
        assert (report.segments, report.windows_missing) == (0, 3)
        assert not segments_path(tmp_path, "vid123").exists()

    def test_segments_are_labelled_with_what_produced_them(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber(), max_windows=1)
        newer = TranscriptionSettings(model_id="newer-model", prompt_version="transcribe_v2")
        ingest_video(
            VIDEO,
            settings=newer,
            prompt="(prompt)",
            transcriber=FakeTranscriber(),
            data_dir=tmp_path,
            transcript_version="test",
        )
        labels = {
            (s.segment_id.split(":")[1], s.model_id, s.prompt_version)
            for s in read_segments(segments_path(tmp_path, "vid123"))
        }
        assert labels == {
            ("w000", "test-model", "transcribe_v1"),
            ("w001", "newer-model", "transcribe_v2"),
            ("w002", "newer-model", "transcribe_v2"),
        }

    def test_stored_output_for_a_different_clip_is_refused(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        shorter = TranscriptionSettings(
            model_id="test-model", prompt_version="transcribe_v1", window_s=600, overlap_s=10
        )
        with pytest.raises(IngestError, match="stored output is for the clip"):
            ingest_video(
                VIDEO,
                settings=shorter,
                prompt="(prompt)",
                transcriber=FakeTranscriber(),
                data_dir=tmp_path,
                transcript_version="test",
            )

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


class FakeUsage:
    prompt_token_count = 60000
    candidates_token_count = 5000
    thoughts_token_count = 700


class FakeResponse:
    def __init__(self, text: str | None, usage: object | None = None) -> None:
        self.text = text
        self.usage_metadata = usage if usage is not None else FakeUsage()


class FakeModels:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.requests: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> object:
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, *outcomes: object) -> None:
        self.models = FakeModels(list(outcomes))


class TestVertexTranscriber:
    WINDOW = plan_windows(1500)[1]

    @pytest.fixture
    def sleeps(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        recorded: list[float] = []
        monkeypatch.setattr(time, "sleep", recorded.append)
        return recorded

    def test_sends_the_clip_by_url_and_offsets(self, sleeps: list[float]) -> None:
        client = FakeClient(FakeResponse("{}"))
        VertexTranscriber(client, "test-model").transcribe("vid123", self.WINDOW, "(prompt)")
        (request,) = client.models.requests
        assert request["model"] == "test-model"
        clip, text = request["contents"][0].parts
        assert clip.file_data.file_uri == "https://www.youtube.com/watch?v=vid123"
        assert (clip.video_metadata.start_offset, clip.video_metadata.end_offset) == (
            "570s",
            "1230s",
        )
        assert text.text == "(prompt)"
        assert request["config"].response_mime_type == "application/json"
        assert request["config"].temperature == 0
        assert sleeps == []

    def test_counts_reasoning_tokens_as_output(self, sleeps: list[float]) -> None:
        client = FakeClient(FakeResponse("{}"))
        result = VertexTranscriber(client, "m").transcribe("vid123", self.WINDOW, "p")
        assert (result.raw_json, result.input_tokens, result.output_tokens) == ("{}", 60000, 5700)

    def test_missing_usage_counts_as_zero(self, sleeps: list[float]) -> None:
        response = FakeResponse("{}")
        response.usage_metadata = None
        result = VertexTranscriber(FakeClient(response), "m").transcribe("vid123", self.WINDOW, "p")
        assert (result.input_tokens, result.output_tokens) == (0, 0)

    def test_recovers_after_failures_with_backoff(self, sleeps: list[float]) -> None:
        client = FakeClient(RuntimeError("unavailable"), FakeResponse(None), FakeResponse("{}"))
        result = VertexTranscriber(client, "m").transcribe("vid123", self.WINDOW, "p")
        assert result.raw_json == "{}"
        assert len(client.models.requests) == 3
        assert sleeps == [10, 20]

    def test_an_empty_response_is_a_failure(self, sleeps: list[float]) -> None:
        client = FakeClient(*(FakeResponse("") for _ in range(ATTEMPTS)))
        with pytest.raises(TranscriptionError, match="no result after"):
            VertexTranscriber(client, "m").transcribe("vid123", self.WINDOW, "p")

    def test_gives_up_after_the_last_attempt(self, sleeps: list[float]) -> None:
        client = FakeClient(*(RuntimeError("unavailable") for _ in range(ATTEMPTS)))
        with pytest.raises(TranscriptionError) as raised:
            VertexTranscriber(client, "m").transcribe("vid123", self.WINDOW, "p")
        assert isinstance(raised.value.__cause__, RuntimeError)
        assert len(client.models.requests) == ATTEMPTS
        assert len(sleeps) == ATTEMPTS - 1

    def test_the_client_is_built_with_a_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, Any] = {}
        monkeypatch.setattr(genai, "Client", lambda **kwargs: seen.update(kwargs))
        transcribe_module.vertex_client("my-project")
        assert seen["vertexai"] is True
        assert seen["project"] == "my-project"
        assert seen["http_options"].timeout == transcribe_module.TIMEOUT_MS
