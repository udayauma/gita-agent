"""Eval reports: what a run measured, where it is kept, and whether quality has moved.

A report holds scores, model names, prompt versions and short notes from the judge. It
holds none of the teacher's text beyond the single sentences the judge flagged, and it
is kept in the private bucket with everything else (M-13).
"""

from datetime import date, datetime

from pydantic import Field

from gita.deliver.store import ObjectStore
from gita.evals.faithfulness import LessonFaithfulness
from gita.models import Record

REPORTS_PREFIX = "evals/reports/"
BASELINE_PREFIX = "evals/baseline/"


class FlaggedCase(Record):
    lesson_no: int
    verdict: str
    sentence: str
    note: str = ""


class SuiteReport(Record):
    suite: str = Field(min_length=1)
    run_on: date
    # When the run finished; part of the report's key so that no run replaces another.
    # Absent only on reports saved before this field existed, which must still be readable.
    run_at: datetime | None = None
    writer_model: str = Field(min_length=1)
    judge_model: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    judge_prompt_version: str = Field(min_length=1)
    lessons: tuple[int, ...]
    skipped: tuple[int, ...] = ()
    score: float = Field(ge=0.0, le=1.0)
    sentences: int = Field(ge=0)
    unsupported: int = Field(ge=0)
    flagged: tuple[FlaggedCase, ...] = ()

    @property
    def key(self) -> str:
        stamp = (
            self.run_at.strftime("%Y-%m-%dT%H%M%S")
            if self.run_at is not None
            else self.run_on.isoformat()
        )
        return f"{REPORTS_PREFIX}{self.suite}/{stamp}-{self.writer_model}.json"


class Drift(Record):
    """How a report compares with the baseline for its suite."""

    suite: str
    baseline_score: float
    score: float
    tolerance: float
    new_unsupported: int

    @property
    def drop(self) -> float:
        return round(self.baseline_score - self.score, 4)

    @property
    def alarming(self) -> bool:
        return self.drop > self.tolerance or self.new_unsupported > 0


def faithfulness_report(
    results: list[LessonFaithfulness],
    *,
    run_on: date,
    run_at: datetime,
    writer_model: str,
    judge_model: str,
    prompt_version: str,
    judge_prompt_version: str,
    skipped: tuple[int, ...] = (),
) -> SuiteReport:
    verdicts = [verdict for result in results for verdict in result.verdicts]
    # The score is per sentence across the whole set, so a long lesson counts for more
    # than a short one, as it does for the reader.
    weight = {"supported": 1.0, "partly": 0.5, "unsupported": 0.0}
    score = sum(weight[v.verdict] for v in verdicts) / len(verdicts) if verdicts else 0.0
    return SuiteReport(
        suite="faithfulness",
        run_on=run_on,
        run_at=run_at,
        writer_model=writer_model,
        judge_model=judge_model,
        prompt_version=prompt_version,
        judge_prompt_version=judge_prompt_version,
        lessons=tuple(result.lesson_no for result in results),
        skipped=skipped,
        score=round(score, 4),
        sentences=len(verdicts),
        unsupported=sum(v.verdict == "unsupported" for v in verdicts),
        flagged=tuple(
            FlaggedCase(
                lesson_no=result.lesson_no,
                verdict=verdict.verdict,
                sentence=verdict.sentence,
                note=verdict.note,
            )
            for result in results
            for verdict in result.flagged
        ),
    )


def save_report(objects: ObjectStore, report: SuiteReport) -> str:
    objects.write(report.key, report.model_dump_json().encode("utf-8"))
    return report.key


def baseline_key(suite: str) -> str:
    return f"{BASELINE_PREFIX}{suite}.json"


def read_baseline(objects: ObjectStore, suite: str) -> SuiteReport | None:
    data = objects.read(baseline_key(suite))
    return SuiteReport.model_validate_json(data) if data else None


def set_baseline(objects: ObjectStore, report: SuiteReport) -> None:
    objects.write(baseline_key(report.suite), report.model_dump_json().encode("utf-8"))


def not_comparable(report: SuiteReport, baseline: SuiteReport) -> str:
    """Why a report cannot be measured against a baseline; empty if it can.

    Scores are comparable only when the same lessons were judged by the same judge.
    The writer's prompt version may differ: seeing what a prompt change did to the
    score is exactly what the comparison is for.
    """
    reasons: list[str] = []
    if report.suite != baseline.suite:
        reasons.append("a different suite")
    if report.writer_model != baseline.writer_model:
        reasons.append(f"the baseline's writer was {baseline.writer_model}")
    if set(report.lessons) | set(report.skipped) != set(baseline.lessons) | set(baseline.skipped):
        reasons.append("a different set of lessons")
    if (report.judge_model, report.judge_prompt_version) != (
        baseline.judge_model,
        baseline.judge_prompt_version,
    ):
        reasons.append(
            f"the baseline's judge was {baseline.judge_model} "
            f"(prompt {baseline.judge_prompt_version})"
        )
    return "; ".join(reasons)


def compare_with_baseline(report: SuiteReport, baseline: SuiteReport, tolerance: float) -> Drift:
    return Drift(
        suite=report.suite,
        baseline_score=baseline.score,
        score=report.score,
        tolerance=tolerance,
        new_unsupported=max(0, report.unsupported - baseline.unsupported),
    )


def describe_report(report: SuiteReport, drift: Drift | None = None) -> str:
    """A plain-text summary for the terminal or the operator's email."""
    lines = [
        f"Suite: {report.suite}, run on {report.run_on.isoformat()}",
        f"Writer model: {report.writer_model} (prompts {report.prompt_version})",
        f"Judge model: {report.judge_model} (prompt {report.judge_prompt_version})",
        f"Lessons judged: {len(report.lessons)}"
        + (f"; skipped as holding no teaching: {len(report.skipped)}" if report.skipped else ""),
        f"Score: {report.score:.1%} of {report.sentences} sentences supported "
        f"(a partly supported sentence counts half)",
        f"Unsupported sentences: {report.unsupported}",
    ]
    if drift is not None:
        direction = "down" if drift.drop > 0 else "up"
        lines.append(
            f"Against the baseline of {drift.baseline_score:.1%}: {direction} "
            f"{abs(drift.drop):.1%} (tolerance {drift.tolerance:.1%})"
            + ("  <-- DRIFT" if drift.alarming else "")
        )
    if report.flagged:
        lines += ["", "Flagged sentences:"]
        for case in report.flagged:
            lines.append(f"  lesson {case.lesson_no} [{case.verdict}] {case.sentence}")
            if case.note:
                lines.append(f"      judge: {case.note}")
    return "\n".join(lines)
