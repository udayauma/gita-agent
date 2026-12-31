"""Evaluation: the model watch, the faithfulness judge, reports and drift. Invented text."""

import json
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from gita.deliver.store import LocalObjectStore
from gita.evals.faithfulness import (
    JudgeError,
    LessonFaithfulness,
    SentenceVerdict,
    doubt_about_thought,
    judge_condensation,
    split_sentences,
)
from gita.evals.models import (
    Catalogue,
    CatalogueError,
    ModelEntry,
    compare,
    describe,
    fetch_catalogue,
    in_use_problems,
    parse_catalogue,
)
from gita.evals.question import (
    QuestionJudgeError,
    doubt_about_opening_line,
    doubt_about_question,
)
from gita.evals.report import (
    SuiteReport,
    compare_with_baseline,
    describe_report,
    faithfulness_report,
    not_comparable,
    read_baseline,
    save_report,
    set_baseline,
)

DAY = date(2026, 12, 29)


def catalogue(**stages: str) -> Catalogue:
    return Catalogue(
        seen_on=DAY,
        models=tuple(
            ModelEntry(name=name.replace("_", "-"), launch_stage=stage)
            for name, stage in sorted(stages.items())
        ),
    )


class TestCatalogue:
    def test_parses_names_and_stages(self) -> None:
        payload: dict[str, object] = {
            "publisherModels": [
                {"name": "publishers/google/models/model-b", "launchStage": "GA"},
                {"name": "publishers/google/models/model-a", "launchStage": "PUBLIC_PREVIEW"},
                {"name": "publishers/google/models/model-c"},
                {"no-name": True},
                "junk",
            ]
        }
        parsed = parse_catalogue(payload, DAY)
        assert [(m.name, m.launch_stage) for m in parsed.models] == [
            ("model-a", "PUBLIC_PREVIEW"),
            ("model-b", "GA"),
            ("model-c", ""),
        ]
        assert [m.generally_available for m in parsed.models] == [False, True, False]

    @pytest.mark.parametrize("payload", [{}, {"publisherModels": "x"}, {"publisherModels": []}])
    def test_an_unusable_response_is_an_error(self, payload: dict[str, object]) -> None:
        with pytest.raises(CatalogueError):
            parse_catalogue(payload, DAY)

    def test_nothing_changed(self) -> None:
        same = catalogue(model_a="GA")
        change = compare(same, same)
        assert not change.anything
        assert change.new_candidates == ()

    def test_a_new_ga_model_is_a_candidate_and_a_preview_is_not(self) -> None:
        change = compare(
            catalogue(model_a="GA"),
            catalogue(model_a="GA", model_new="GA", model_preview="PUBLIC_PREVIEW"),
        )
        assert [m.name for m in change.added] == ["model-new", "model-preview"]
        assert change.new_candidates == ("model-new",)

    def test_a_model_promoted_to_ga_becomes_a_candidate(self) -> None:
        change = compare(catalogue(model_a="PUBLIC_PREVIEW"), catalogue(model_a="GA"))
        assert change.stage_changed == (("model-a", "PUBLIC_PREVIEW", "GA"),)
        assert change.new_candidates == ("model-a",)

    def test_a_removed_model_is_reported(self) -> None:
        change = compare(catalogue(model_a="GA", model_b="GA"), catalogue(model_a="GA"))
        assert [m.name for m in change.removed] == ["model-b"]
        assert change.anything

    def test_trouble_with_models_we_depend_on(self) -> None:
        now = catalogue(model_a="GA", model_b="PUBLIC_PREVIEW")
        problems = in_use_problems(
            now, {"composition": "model-a", "judging": "model-b", "matching": "model-gone"}
        )
        assert problems == [
            "judging uses model-b, whose stage is PUBLIC_PREVIEW",
            "matching uses model-gone, which is no longer in the catalogue",
        ]

    def test_a_stage_change_away_from_ga_is_named(self) -> None:
        change = compare(catalogue(model_a="GA"), catalogue(model_a="PUBLIC_PREVIEW"))
        assert change.anything
        assert describe(change, []) == "Launch stage changed:\n  - model-a: GA to PUBLIC_PREVIEW"

    def test_summary_names_each_kind_of_change(self) -> None:
        change = compare(
            catalogue(model_a="GA", model_old="GA"),
            catalogue(model_a="GA", model_new="GA", model_preview="PUBLIC_PREVIEW"),
        )
        text = describe(change, ["composition uses model-x, which is no longer in the catalogue"])
        assert "Models we depend on:" in text
        assert "New generally available models to evaluate:\n  - model-new" in text
        assert "model-preview (PUBLIC_PREVIEW)" in text
        assert "No longer listed:\n  - model-old" in text


class TestFetchCatalogue:
    def test_sends_a_token_and_project_and_parses(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, Any] = {}

        class Response:
            def __enter__(self) -> "Response":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return json.dumps(
                    {"publisherModels": [{"name": "x/model-a", "launchStage": "GA"}]}
                ).encode()

        def urlopen(request: Any, timeout: float) -> Response:
            seen.update(headers=dict(request.header_items()), timeout=timeout, url=request.full_url)
            return Response()

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        result = fetch_catalogue(lambda: "tok", "my-project", DAY)
        assert [m.name for m in result.models] == ["model-a"]
        assert seen["headers"]["Authorization"] == "Bearer tok"
        assert seen["headers"]["X-goog-user-project"] == "my-project"
        assert seen["timeout"] > 0

    @pytest.fixture
    def sleeps(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        recorded: list[float] = []
        monkeypatch.setattr(time, "sleep", recorded.append)
        return recorded

    def outcomes(self, monkeypatch: pytest.MonkeyPatch, *results: object) -> list[object]:
        queue = list(results)
        calls: list[object] = []

        class Response:
            def __init__(self, body: bytes) -> None:
                self.body = body

            def __enter__(self) -> "Response":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return self.body

        def urlopen(request: Any, timeout: float) -> Response:
            calls.append(request)
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            assert isinstance(outcome, bytes)
            return Response(outcome)

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        return calls

    GOOD = json.dumps({"publisherModels": [{"name": "x/model-a", "launchStage": "GA"}]}).encode()

    def http_error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("https://example.test", code, "x", {}, None)  # type: ignore[arg-type]

    def test_recovers_after_temporary_failures(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        calls = self.outcomes(
            monkeypatch, urllib.error.URLError("down"), self.http_error(503), self.GOOD
        )
        assert [m.name for m in fetch_catalogue(lambda: "tok", "p", DAY).models] == ["model-a"]
        assert (len(calls), sleeps) == (3, [3, 6])

    def test_gives_up_after_the_last_attempt_without_leaking_the_token(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        calls = self.outcomes(
            monkeypatch, *(urllib.error.URLError("down, token secret-token") for _ in range(3))
        )
        with pytest.raises(CatalogueError) as raised:
            fetch_catalogue(lambda: "secret-token", "p", DAY)
        assert "secret-token" not in str(raised.value)
        assert len(calls) == 3

    def test_a_refusal_is_not_retried(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        calls = self.outcomes(monkeypatch, self.http_error(403), self.GOOD)
        with pytest.raises(CatalogueError, match="HTTP 403"):
            fetch_catalogue(lambda: "tok", "p", DAY)
        assert (len(calls), sleeps) == (1, [])


class FakeJudge:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.prompts.append(prompt)
        answer: dict[str, Any] = self.answers.pop(0)
        return answer


def verdicts(*items: str) -> dict[str, Any]:
    return {
        "verdicts": [
            {"number": n, "verdict": verdict, "note": "" if verdict == "supported" else "a note"}
            for n, verdict in enumerate(items, 1)
        ]
    }


TEMPLATE = "SOURCE:\n{source}\nSENTENCES:\n{sentences}"
CONDENSATION = "He tells a story. He gives its point. He ends with a prayer."


def judged(
    judge: FakeJudge, condensation: str = CONDENSATION, thought: str = ""
) -> LessonFaithfulness:
    return judge_condensation(
        lesson_no=4,
        source_clips=["(invented clip one)", "(invented clip two)"],
        condensation=condensation,
        prompt_template=TEMPLATE,
        judge=judge,
        thought=thought,
    )


class TestFaithfulnessJudge:
    def test_splits_sentences(self) -> None:
        assert split_sentences(" One. Two?  Three! ") == ["One.", "Two?", "Three!"]
        assert split_sentences("") == []

    def test_scores_supported_partly_and_unsupported(self) -> None:
        judge = FakeJudge(verdicts("supported", "partly", "unsupported"))
        result = judged(judge)
        assert result.score == pytest.approx(0.5)
        assert [v.sentence for v in result.unsupported] == ["He ends with a prayer."]
        assert len(result.flagged) == 2
        assert "[1] He tells a story." in judge.prompts[0]
        assert "(invented clip two)" in judge.prompts[0]

    def test_all_supported_scores_one(self) -> None:
        assert judged(FakeJudge(verdicts("supported", "supported", "supported"))).score == 1.0

    @pytest.mark.parametrize(
        "bad",
        [
            {},
            {"verdicts": "x"},
            verdicts("supported", "supported"),
            verdicts("supported", "supported", "supported", "supported"),
            {"verdicts": [{"number": 1, "verdict": "maybe", "note": ""}]},
            {"verdicts": [{"verdict": "supported"}]},
        ],
    )
    def test_a_verdict_for_every_sentence_or_nothing(self, bad: dict[str, Any]) -> None:
        with pytest.raises(JudgeError):
            judged(FakeJudge(bad, bad))

    def test_one_bad_answer_is_asked_for_again(self) -> None:
        judge = FakeJudge(verdicts("supported"), verdicts("supported", "supported", "supported"))
        assert judged(judge).score == 1.0
        assert len(judge.prompts) == 2

    def test_the_thought_is_judged_as_one_more_sentence(self) -> None:
        judge = FakeJudge(verdicts("supported", "supported", "supported", "unsupported"))
        result = judged(judge, thought=" He says an invented thing. ")
        assert "[4] He says an invented thing." in judge.prompts[0]
        assert [v.sentence for v in result.unsupported] == ["He says an invented thing."]

    def test_a_thought_is_doubted_unless_fully_supported(self) -> None:
        def doubt(*given: str) -> str | None:
            return doubt_about_thought(
                source_clips=["(invented clip)"],
                condensation=CONDENSATION,
                thought="He says an invented thing.",
                prompt_template=TEMPLATE,
                judge=FakeJudge(verdicts(*given)),
            )

        # Only the thought's own verdict, the last one, decides.
        assert doubt("supported", "supported", "supported", "supported") is None
        assert doubt("partly", "unsupported", "supported", "supported") is None
        assert doubt("supported", "supported", "supported", "partly") == "partly: a note"
        assert doubt("supported", "supported", "supported", "unsupported") == "unsupported: a note"

    def test_nothing_to_judge_is_an_error(self) -> None:
        with pytest.raises(JudgeError, match="nothing to judge"):
            judged(FakeJudge(), condensation="  ")


def lesson_result(number: int, *items: str) -> LessonFaithfulness:
    return LessonFaithfulness(
        lesson_no=number,
        verdicts=tuple(
            SentenceVerdict(sentence=f"Sentence {n}.", verdict=v, note="why")
            for n, v in enumerate(items, 1)
        ),
    )


def report(
    *results: LessonFaithfulness,
    writer: str = "writer-a",
    judge: str = "judge-b",
    at: datetime = datetime(2026, 12, 29, 9, 30, 0, tzinfo=UTC),
) -> SuiteReport:
    return faithfulness_report(
        list(results),
        run_on=DAY,
        run_at=at,
        writer_model=writer,
        judge_model=judge,
        prompt_version="v2",
        judge_prompt_version="v1",
        skipped=(9,),
    )


class TestReports:
    def test_score_is_per_sentence_across_the_set(self) -> None:
        made = report(
            lesson_result(1, "supported", "supported", "supported"), lesson_result(2, "unsupported")
        )
        assert (made.score, made.sentences, made.unsupported) == (0.75, 4, 1)
        assert made.lessons == (1, 2)
        assert [(c.lesson_no, c.verdict) for c in made.flagged] == [(2, "unsupported")]

    def test_saved_and_read_back(self, tmp_path: Path) -> None:
        objects = LocalObjectStore(tmp_path)
        made = report(lesson_result(1, "supported"))
        assert (
            save_report(objects, made)
            == "evals/reports/faithfulness/2026-12-29T093000-writer-a.json"
        )
        assert read_baseline(objects, "faithfulness") is None
        set_baseline(objects, made)
        assert read_baseline(objects, "faithfulness") == made

    def test_a_second_run_the_same_day_does_not_replace_the_first(self, tmp_path: Path) -> None:
        objects = LocalObjectStore(tmp_path)
        morning = report(lesson_result(1, "supported"))
        evening = report(
            lesson_result(1, "unsupported"), at=datetime(2026, 12, 29, 18, 5, 0, tzinfo=UTC)
        )
        assert save_report(objects, morning) != save_report(objects, evening)
        assert len(objects.list("evals/reports/faithfulness/")) == 2

    def test_a_report_saved_before_run_times_existed_can_still_be_read(
        self, tmp_path: Path
    ) -> None:
        objects = LocalObjectStore(tmp_path)
        older = report(lesson_result(1, "supported")).model_dump(mode="json")
        del older["run_at"]
        objects.write("evals/baseline/faithfulness.json", json.dumps(older).encode())
        baseline = read_baseline(objects, "faithfulness")
        assert baseline is not None and baseline.run_at is None
        assert baseline.key == "evals/reports/faithfulness/2026-12-29-writer-a.json"
        now = report(lesson_result(1, "supported"))
        assert not_comparable(now, baseline) == ""
        assert not compare_with_baseline(now, baseline, tolerance=0.05).alarming

    def test_only_like_is_compared_with_like(self) -> None:
        base = report(lesson_result(1, "supported"), lesson_result(2, "supported"))
        assert (
            not_comparable(report(lesson_result(1, "supported"), lesson_result(2, "partly")), base)
            == ""
        )
        assert "different set of lessons" in not_comparable(
            report(lesson_result(1, "supported")), base
        )
        other_judge = report(
            lesson_result(1, "supported"), lesson_result(2, "supported"), judge="judge-c"
        )
        assert "the baseline's judge was judge-b" in not_comparable(other_judge, base)
        other_writer = report(
            lesson_result(1, "supported"), lesson_result(2, "supported"), writer="writer-z"
        )
        assert "the baseline's writer was writer-a" in not_comparable(other_writer, base)

    def test_a_lesson_skipped_this_time_is_still_the_same_set(self) -> None:
        base = report(lesson_result(1, "supported"), lesson_result(9, "supported"))
        base = base.model_copy(update={"skipped": ()})
        now = report(lesson_result(1, "supported"))  # lesson 9 came back with no teaching
        assert not_comparable(now, base) == ""

    def test_a_small_dip_is_not_drift(self) -> None:
        base = report(lesson_result(1, *["supported"] * 20))
        now = report(lesson_result(1, *["supported"] * 19, "partly"))
        drift = compare_with_baseline(now, base, tolerance=0.05)
        assert drift.drop == pytest.approx(0.025)
        assert not drift.alarming

    def test_a_fall_beyond_the_tolerance_is_drift(self) -> None:
        base = report(lesson_result(1, *["supported"] * 10))
        now = report(lesson_result(1, *["supported"] * 8, "partly", "partly", "partly", "partly"))
        drift = compare_with_baseline(now, base, tolerance=0.05)
        assert drift.alarming

    def test_any_new_unsupported_sentence_is_drift(self) -> None:
        base = report(lesson_result(1, *["supported"] * 40))
        now = report(lesson_result(1, *["supported"] * 39, "unsupported"))
        drift = compare_with_baseline(now, base, tolerance=0.05)
        assert (drift.new_unsupported, drift.alarming) == (1, True)

    def test_summary_reads_plainly(self) -> None:
        base = report(lesson_result(1, *["supported"] * 10))
        now = report(lesson_result(1, *["supported"] * 8, "unsupported", "unsupported"))
        text = describe_report(now, compare_with_baseline(now, base, tolerance=0.05))
        assert "Score: 80.0% of 10 sentences supported" in text
        assert "Unsupported sentences: 2" in text
        assert "down 20.0%" in text and "DRIFT" in text
        assert "lesson 1 [unsupported] Sentence 9." in text
        assert "skipped as holding no teaching: 1" in text


class OneAnswer:
    def __init__(self, answer: dict[str, object]) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def generate(self, prompt: str, schema: dict[str, object]) -> dict[str, object]:
        self.prompts.append(prompt)
        return self.answer


QUESTION_TEMPLATE = "P:{passage}\nT:{thought}\nQ:{question}"


def question_doubt(judge: OneAnswer, thought: str = "He says an invented thing.") -> str | None:
    return doubt_about_question(
        passage="(invented passage)",
        thought=thought,
        question="What do you notice?",
        prompt_template=QUESTION_TEMPLATE,
        judge=judge,
    )


class TestQuestionJudge:
    def test_a_clear_question_raises_no_doubt(self) -> None:
        judge = OneAnswer({"asks_about": "what she notices", "verdict": "clear", "note": ""})
        assert question_doubt(judge) is None
        assert judge.prompts == [
            "P:(invented passage)\nT:He says an invented thing.\nQ:What do you notice?"
        ]

    def test_an_unclear_question_comes_back_with_the_reason(self) -> None:
        judge = OneAnswer({"asks_about": "?", "verdict": "unclear", "note": " which  friend? "})
        assert question_doubt(judge) == "which friend?"

    def test_an_unclear_verdict_with_no_note_still_gives_a_reason(self) -> None:
        judge = OneAnswer({"asks_about": "?", "verdict": "unclear", "note": ""})
        assert "not plain" in str(question_doubt(judge))

    def test_a_lesson_without_a_thought_says_so_to_the_judge(self) -> None:
        judge = OneAnswer({"asks_about": "x", "verdict": "clear", "note": ""})
        question_doubt(judge, thought="  ")
        assert "T:(none)" in judge.prompts[0]

    def test_no_verdict_is_an_error(self) -> None:
        with pytest.raises(QuestionJudgeError):
            question_doubt(OneAnswer({"asks_about": "x"}))


def opening_doubt(judge: OneAnswer) -> str | None:
    return doubt_about_opening_line(
        source_clips=["(clip one)", "(clip two)"],
        line="He talks about an invented thing.",
        prompt_template="S:{source}\nL:{line}",
        judge=judge,
    )


class TestOpeningLineJudge:
    def test_an_accurate_line_raises_no_doubt_and_the_judge_sees_the_clips(self) -> None:
        judge = OneAnswer({"verdict": "accurate", "note": ""})
        assert opening_doubt(judge) is None
        assert judge.prompts == ["S:(clip one)\n\n(clip two)\nL:He talks about an invented thing."]

    def test_an_inaccurate_line_comes_back_with_the_reason(self) -> None:
        assert opening_doubt(OneAnswer({"verdict": "inaccurate", "note": "no such story"})) == (
            "no such story"
        )
        assert "not true" in str(opening_doubt(OneAnswer({"verdict": "inaccurate", "note": ""})))

    def test_no_verdict_is_an_error(self) -> None:
        with pytest.raises(QuestionJudgeError):
            opening_doubt(OneAnswer({"note": ""}))
