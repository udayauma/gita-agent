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
    MIN_CHARS_PER_SECOND,
    SparseWindowError,
    WindowParseError,
    chars_per_second,
    grade_against_video,
    lowest,
    parse_verse_refs,
    parse_window,
    script_grade,
    speech_chars,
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
from gita.models import Segment, VerseRef

INVENTED_SENTENCE = "ఇది పరీక్ష కోసం కల్పించిన వాక్యం మాత్రమే. "
INVENTED_ENGLISH = "This is a sentence invented only for a test."
SETTINGS = TranscriptionSettings(model_id="test-model", prompt_version="transcribe_v2")
VIDEO = Video(source_id="gita", video_id="vid123", duration_s=300, title="Invented title")
WINDOWS = plan_windows(300)


def telugu_for(seconds: int, chars_per_second: float = 10.0) -> str:
    """Invented Telugu of about the length real speech would have for a clip this long."""
    wanted = int(seconds * chars_per_second)
    text = ""
    while speech_chars(text) < wanted:
        text += INVENTED_SENTENCE
    return text.strip()


def output(window: Window, **overrides: Any) -> str:
    data: dict[str, Any] = {
        "telugu": telugu_for(window.clip_seconds),
        "english": INVENTED_ENGLISH,
        "verse_refs": [],
        "other_refs": [],
        "confidence": "high",
        "confidence_reason": "",
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def parse(raw: str, window: Window) -> Segment | None:
    return parse_window(
        raw,
        window=window,
        video_id="vid123",
        source_id="gita",
        model_id="test-model",
        prompt_version="transcribe_v2",
        transcript_version="test",
    )


def parsed(raw: str, window: Window) -> Segment:
    segment = parse(raw, window)
    assert segment is not None
    return segment


class TestPlanWindows:
    def test_two_minute_cores_tile_the_video_and_clips_overlap(self) -> None:
        windows = plan_windows(300)
        assert [(w.core_start_s, w.core_end_s) for w in windows] == [
            (0, 120),
            (120, 240),
            (240, 300),
        ]
        assert [(w.clip_start_s, w.clip_end_s) for w in windows] == [
            (0, 130),
            (110, 250),
            (230, 300),
        ]
        assert [w.name for w in windows] == ["w000", "w001", "w002"]
        assert windows[1].clip_seconds == 140

    def test_short_video_is_one_window(self) -> None:
        (window,) = plan_windows(90)
        assert (window.clip_start_s, window.clip_end_s) == (0, 90)

    def test_exact_multiple_has_no_empty_tail(self) -> None:
        assert len(plan_windows(240)) == 2

    def test_cores_leave_no_gap_between_windows(self) -> None:
        windows = plan_windows(3581)
        assert len(windows) == 30
        assert windows[0].core_start_s == 0
        assert windows[-1].core_end_s == 3581
        for earlier, later in zip(windows, windows[1:], strict=False):
            assert earlier.core_end_s == later.core_start_s
            assert later.clip_start_s < earlier.clip_end_s

    @pytest.mark.parametrize(
        ("duration", "window", "overlap"), [(0, 120, 10), (100, 0, 0), (100, 30, 30)]
    )
    def test_rejects_nonsense(self, duration: int, window: int, overlap: int) -> None:
        with pytest.raises(ValueError):
            plan_windows(duration, window, overlap)


class TestGrades:
    def test_lowest_grade_wins(self) -> None:
        assert lowest("high", "medium") == "medium"
        assert lowest("low", "high", "medium") == "low"

    def test_speech_chars_ignores_whitespace(self) -> None:
        assert speech_chars(" అ ఆ\n ఇ ") == 3

    def test_telugu_text_passes_the_script_check(self) -> None:
        assert telugu_fraction(INVENTED_SENTENCE) > 0.9
        assert script_grade(INVENTED_SENTENCE)[0] == "high"

    def test_code_switching_is_tolerated(self) -> None:
        assert script_grade(INVENTED_SENTENCE + " court oath")[0] == "high"

    def test_english_in_the_telugu_field_is_low(self) -> None:
        grade, reason = script_grade("This whole passage was written in English by mistake.")
        assert grade == "low"
        assert "Telugu script" in reason

    def test_very_short_text_is_not_judged(self) -> None:
        assert script_grade("OK")[0] == "high"

    def test_verse_refs_keep_valid_and_drop_the_rest(self) -> None:
        refs = parse_verse_refs(["2.47", "gita:2.48", "19.1", "2.47", " 18.66 ", 7])
        assert refs == (VerseRef(chapter=2, verse=47), VerseRef(chapter=18, verse=66))


class TestParseWindow:
    SECOND = WINDOWS[1]

    def test_times_come_from_the_window_not_the_model(self) -> None:
        segment = parsed(output(self.SECOND, start="07:00", end="09:00"), self.SECOND)
        assert (segment.start_s, segment.end_s) == (110.0, 250.0)
        assert segment.segment_id == "vid123:w001:00110"
        assert segment.link.endswith("v=vid123&t=110s")

    def test_carries_text_references_and_provenance(self) -> None:
        raw = output(self.SECOND, verse_refs=["2.47", "nonsense"], other_refs=["Ramayana"])
        segment = parsed(raw, self.SECOND)
        assert segment.telugu == telugu_for(140)
        assert segment.english == INVENTED_ENGLISH
        assert segment.verse_refs == (VerseRef(chapter=2, verse=47),)
        assert segment.other_refs == ("Ramayana",)
        assert (segment.model_id, segment.prompt_version, segment.transcript_version) == (
            "test-model",
            "transcribe_v2",
            "test",
        )

    def test_model_confidence_can_lower_the_grade(self) -> None:
        raw = output(self.SECOND, confidence="medium", confidence_reason="a quotation was unclear")
        segment = parsed(raw, self.SECOND)
        assert segment.confidence == "medium"
        assert segment.confidence_reason == "a quotation was unclear"

    def test_checks_can_lower_the_grade_below_the_models(self) -> None:
        english_only = "Entirely English text in the Telugu field here. " * 40
        segment = parsed(output(self.SECOND, telugu=english_only), self.SECOND)
        assert segment.confidence == "low"
        assert not segment.usable_in_lessons

    def test_a_clip_with_no_speech_gives_no_passage(self) -> None:
        assert parse(output(self.SECOND, telugu="[...]", english="[music]"), self.SECOND) is None

    def test_too_little_speech_for_the_clip_is_refused(self) -> None:
        # Seen in real output on long clips: the model thins out or stops early.
        thin = telugu_for(140, chars_per_second=MIN_CHARS_PER_SECOND - 1.5)
        with pytest.raises(
            WindowParseError, match="incomplete, .* characters of Telugu per second"
        ):
            parse(output(self.SECOND, telugu=thin), self.SECOND)

    def test_sparse_output_can_be_kept_at_low_when_asked(self) -> None:
        # A clip that really is mostly pause, music or an introduction.
        thin = telugu_for(140, chars_per_second=1.5)
        with pytest.raises(SparseWindowError):
            parse(output(self.SECOND, telugu=thin), self.SECOND)
        segment = parse_window(
            output(self.SECOND, telugu=thin),
            window=self.SECOND,
            video_id="vid123",
            source_id="gita",
            model_id="test-model",
            prompt_version="transcribe_v2",
            transcript_version="test",
            accept_sparse=True,
        )
        assert segment is not None
        assert segment.confidence == "low"
        assert "sparse" in segment.confidence_reason
        assert not segment.usable_in_lessons

    def test_speech_at_the_floor_is_accepted(self) -> None:
        enough = telugu_for(140, chars_per_second=MIN_CHARS_PER_SECOND + 0.5)
        assert parse(output(self.SECOND, telugu=enough), self.SECOND) is not None

    def test_a_very_short_clip_is_not_held_to_the_rate(self) -> None:
        (short,) = plan_windows(20)
        assert parse(output(short, telugu="చిన్న మాట"), short) is not None

    @pytest.mark.parametrize("field", ["telugu", "english"])
    def test_a_missing_transcript_or_translation_is_refused(self, field: str) -> None:
        with pytest.raises(WindowParseError, match="missing its transcript or translation"):
            parse(output(self.SECOND, **{field: "  "}), self.SECOND)

    @pytest.mark.parametrize(
        "raw",
        [
            "not json",
            "[]",
            json.dumps({"telugu": "x"}),
            json.dumps({"telugu": "x", "english": "y", "confidence": "certain"}),
            json.dumps({"telugu": "x", "english": "y", "confidence": "high", "verse_refs": "2.47"}),
            json.dumps({"telugu": "x", "english": "y", "confidence": "high", "other_refs": 3}),
        ],
    )
    def test_malformed_output_is_refused(self, raw: str) -> None:
        with pytest.raises(WindowParseError):
            parse(raw, self.SECOND)


class TestGradeAgainstVideo:
    def passages(self, *rates: float) -> list[Segment]:
        windows = plan_windows(120 * len(rates))
        return [
            parsed(output(window, telugu=telugu_for(window.clip_seconds, rate)), window)
            for window, rate in zip(windows, rates, strict=True)
        ]

    def test_a_passage_sparse_next_to_the_rest_is_capped_at_medium(self) -> None:
        graded = grade_against_video(self.passages(10, 10.5, 5, 11, 10))
        assert [s.confidence for s in graded] == ["high", "high", "medium", "high", "high"]
        assert "sparse" in graded[2].confidence_reason
        assert chars_per_second(graded[2]) < chars_per_second(graded[0])

    def test_even_speech_is_left_alone(self) -> None:
        passages = self.passages(9, 10, 11, 10.5)
        assert grade_against_video(passages) == passages

    def test_a_sparse_passage_keeps_a_lower_grade_and_its_reason(self) -> None:
        passages = self.passages(10, 10, 5, 10)
        passages[2] = passages[2].model_copy(
            update={"confidence": "low", "confidence_reason": "noisy"}
        )
        graded = grade_against_video(passages)
        assert graded[2].confidence == "low"
        assert graded[2].confidence_reason.startswith("noisy; sparse")

    def test_too_few_passages_to_compare_are_left_alone(self) -> None:
        passages = self.passages(10, 5)
        assert grade_against_video(passages) == passages


class FakeTranscriber:
    def __init__(self, bad_first: int = 0, bad_output: str = "not json") -> None:
        self.calls: list[tuple[str, str]] = []
        self.attempts = 0
        self.bad_first = bad_first
        self.bad_output = bad_output

    def transcribe(self, video_id: str, window: Window, prompt: str) -> WindowResult:
        self.calls.append((video_id, window.name))
        self.attempts += 1
        raw = (
            self.bad_output
            if self.attempts <= self.bad_first
            else output(window, verse_refs=["2.47"])
        )
        return WindowResult(raw_json=raw, input_tokens=1000, output_tokens=100, seconds=0.1)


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

    def test_one_passage_per_window_with_the_windows_times(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber()
        report = self.run(tmp_path, transcriber)
        assert (report.windows_total, report.windows_transcribed, report.segments) == (3, 3, 3)
        assert (report.input_tokens, report.output_tokens) == (3000, 300)
        segments = read_segments(segments_path(tmp_path, "vid123"))
        assert [(s.start_s, s.end_s) for s in segments] == [
            (0.0, 130.0),
            (110.0, 250.0),
            (230.0, 300.0),
        ]
        assert all(s.verse_refs == (VerseRef(chapter=2, verse=47),) for s in segments)

    def test_the_whole_video_is_covered(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        covered = 0.0
        for segment in read_segments(segments_path(tmp_path, "vid123")):
            assert segment.start_s <= covered
            covered = max(covered, segment.end_s)
        assert covered == VIDEO.duration_s

    def test_a_rerun_calls_the_model_for_nothing(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        again = FakeTranscriber()
        report = self.run(tmp_path, again)
        assert again.calls == []
        assert (report.windows_transcribed, report.windows_skipped) == (0, 3)
        assert (report.input_tokens, report.output_tokens) == (0, 0)
        assert report.segments == 3

    def test_only_missing_windows_are_transcribed(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        raw_path(tmp_path, "vid123", WINDOWS[1]).unlink()
        again = FakeTranscriber()
        self.run(tmp_path, again)
        assert again.calls == [("vid123", "w001")]

    def test_stored_raw_output_is_never_overwritten(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        path = raw_path(tmp_path, "vid123", WINDOWS[0])
        before = path.read_bytes()
        self.run(tmp_path, FakeTranscriber())
        assert path.read_bytes() == before

    def test_unusable_output_is_asked_for_again_and_its_tokens_counted(
        self, tmp_path: Path
    ) -> None:
        transcriber = FakeTranscriber(bad_first=2)
        report = self.run(tmp_path, transcriber, max_windows=1)
        assert transcriber.calls == [("vid123", "w000")] * 3
        assert report.segments == 1
        assert (report.input_tokens, report.output_tokens) == (3000, 300)

    def test_thin_output_is_asked_for_again(self, tmp_path: Path) -> None:
        thin = output(WINDOWS[0], telugu=telugu_for(130, chars_per_second=1.0))
        transcriber = FakeTranscriber(bad_first=1, bad_output=thin)
        self.run(tmp_path, transcriber, max_windows=1)
        assert len(transcriber.calls) == 2

    def test_a_clip_that_stays_sparse_is_kept_at_low_and_does_not_block(
        self, tmp_path: Path
    ) -> None:
        # The reviewer's case: 20 seconds of speech beside a long pause.
        mostly_pause = output(WINDOWS[0], telugu=telugu_for(20))
        transcriber = FakeTranscriber(bad_first=3, bad_output=mostly_pause)
        report = self.run(tmp_path, transcriber)
        assert transcriber.calls[:3] == [("vid123", "w000")] * 3
        assert (report.windows_missing, report.segments) == (0, 3)
        first = read_segments(segments_path(tmp_path, "vid123"))[0]
        assert first.confidence == "low"
        assert "sparse" in first.confidence_reason
        again = FakeTranscriber()
        self.run(tmp_path, again)
        assert again.calls == []

    def test_output_that_stays_unusable_is_never_saved(self, tmp_path: Path) -> None:
        transcriber = FakeTranscriber(bad_first=99)
        with pytest.raises(WindowParseError):
            self.run(tmp_path, transcriber, max_windows=1)
        assert len(transcriber.calls) == 3
        assert not raw_path(tmp_path, "vid123", WINDOWS[0]).exists()

    def test_a_silent_window_is_done_but_gives_no_passage(self, tmp_path: Path) -> None:
        silent = output(WINDOWS[0], telugu="[...]", english="[music]")
        report = self.run(tmp_path, FakeTranscriber(bad_first=1, bad_output=silent))
        assert (report.windows_missing, report.segments) == (0, 2)
        again = FakeTranscriber()
        self.run(tmp_path, again)
        assert again.calls == []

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
        assert report.segments == 3
        assert segments_path(tmp_path, "vid123").read_bytes() == before

    def test_a_run_with_nothing_stored_writes_no_segment_file(self, tmp_path: Path) -> None:
        report = self.run(tmp_path, FakeTranscriber(), max_windows=0)
        assert (report.segments, report.windows_missing) == (0, 3)
        assert not segments_path(tmp_path, "vid123").exists()

    def test_segments_are_labelled_with_what_produced_them(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber(), max_windows=1)
        newer = TranscriptionSettings(model_id="newer-model", prompt_version="transcribe_v3")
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
            ("w000", "test-model", "transcribe_v2"),
            ("w001", "newer-model", "transcribe_v3"),
            ("w002", "newer-model", "transcribe_v3"),
        }

    def test_stored_output_for_a_different_clip_is_refused(self, tmp_path: Path) -> None:
        self.run(tmp_path, FakeTranscriber())
        other = TranscriptionSettings(
            model_id="test-model", prompt_version="transcribe_v2", window_s=120, overlap_s=30
        )
        with pytest.raises(IngestError, match="stored output is for the clip"):
            ingest_video(
                VIDEO,
                settings=other,
                prompt="(prompt)",
                transcriber=FakeTranscriber(),
                data_dir=tmp_path,
                transcript_version="test",
            )

    def test_stale_stored_output_stops_the_run_before_any_paid_request(
        self, tmp_path: Path
    ) -> None:
        # The reviewer's case: six ten-minute windows saved, then the plan changes to
        # two-minute windows that reuse the same file names.
        long_video = Video(source_id="gita", video_id="vid123", duration_s=1500)
        old = TranscriptionSettings(
            model_id="test-model", prompt_version="transcribe_v1", window_s=600, overlap_s=30
        )
        ingest_video(
            long_video,
            settings=old,
            prompt="(prompt)",
            transcriber=FakeTranscriber(),
            data_dir=tmp_path,
            transcript_version="test",
        )
        transcriber = FakeTranscriber()
        with pytest.raises(IngestError, match="Nothing was requested"):
            ingest_video(
                long_video,
                settings=SETTINGS,
                prompt="(prompt)",
                transcriber=transcriber,
                data_dir=tmp_path,
                transcript_version="test",
            )
        assert transcriber.calls == []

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
        assert raw_path(tmp_path, "vid123", WINDOWS[0]).exists()
        assert not raw_path(tmp_path, "vid123", WINDOWS[1]).exists()
        assert not segments_path(tmp_path, "vid123").exists()


class TestManifest:
    MANIFEST = (
        Path(__file__).resolve().parents[2] / "packs" / "chaganti-gita-telugu" / "manifest.json"
    )

    def test_lists_the_seventeen_videos(self) -> None:
        manifest = read_manifest(self.MANIFEST)
        assert len(manifest.videos) == 17
        assert len({video.video_id for video in manifest.videos}) == 17
        assert {video.source_id for video in manifest.videos} == {
            source["id"] for source in manifest.sources
        }
        assert manifest.video("RqyK89v_ZWo").duration_s == 3581

    def test_uses_short_windows(self) -> None:
        settings = read_manifest(self.MANIFEST).transcription
        assert settings.window_s <= 180
        assert 0 < settings.overlap_s < settings.window_s

    def test_prompt_named_by_the_manifest_exists(self) -> None:
        manifest = read_manifest(self.MANIFEST)
        prompt = self.MANIFEST.parent / "prompts" / f"{manifest.transcription.prompt_version}.txt"
        text = prompt.read_text(encoding="utf-8")
        assert "Never guess" in text
        assert "Do not\nsummarise" in text or "Do not summarise" in text

    def test_names_the_embedding_model_and_a_threshold(self) -> None:
        retrieval = read_manifest(self.MANIFEST).retrieval
        assert retrieval.embedding_model_id
        assert 0.0 < retrieval.similarity_threshold < 1.0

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
    WINDOW = plan_windows(300)[1]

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
            "110s",
            "250s",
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

    def test_the_timeout_can_be_shortened_for_quick_requests(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, Any] = {}
        monkeypatch.setattr(genai, "Client", lambda **kwargs: seen.update(kwargs))
        transcribe_module.vertex_client("my-project", timeout_ms=120_000)
        assert seen["http_options"].timeout == 120_000
