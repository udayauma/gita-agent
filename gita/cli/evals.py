"""`gita eval`: measure lesson quality."""

import argparse
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from gita.cli.setup import TalkSetup, _open_store, _operator_mailer, store_options
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.evals.faithfulness import JudgeError, LessonFaithfulness, judge_condensation
from gita.evals.report import (
    compare_with_baseline,
    describe_report,
    faithfulness_report,
    not_comparable,
    read_baseline,
    save_report,
    set_baseline,
)
from gita.ingest.pipeline import read_manifest
from gita.ingest.transcribe import vertex_client


def _eval_faithfulness(args: argparse.Namespace) -> int:
    """Compose a fixed set of lessons and have the judge check each against its source."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("eval: set --project or GCP_PROJECT_ID")
        return 2
    settings = manifest.evaluation
    writer = args.writer or manifest.composition.model_id
    if writer == settings.judge_model_id:
        print("eval: the writer and the judge must be different models")
        return 2
    objects = _open_store(args)
    if args.set_baseline and objects is None:
        # Checked before any model is called: a baseline with nowhere to live is lost.
        print(
            "eval: --set-baseline needs somewhere to save it: --bucket, GITA_BUCKET or --store-dir"
        )
        return 2
    # The baseline is read before any model is called, so one that cannot be read stops
    # the run before it costs anything.
    try:
        baseline = read_baseline(objects, "faithfulness") if objects is not None else None
    except ValueError as error:
        print(f"eval: the stored baseline cannot be read ({type(error).__name__})")
        return 1
    setup = TalkSetup(args.pack_dir, args.data_dir, manifest, project, writer_model=writer)
    numbers = args.lessons or list(settings.faithfulness_lessons)
    if any(not 1 <= n <= len(setup.sequence.lessons) for n in numbers):
        print(f"eval: lesson numbers run from 1 to {len(setup.sequence.lessons)}")
        return 2
    judge = VertexGenerator(
        vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS), settings.judge_model_id
    )
    template = (
        args.pack_dir / "prompts" / f"judge_faithfulness_{settings.judge_prompt_version}.txt"
    ).read_text(encoding="utf-8")
    today = date.today()
    results: list[LessonFaithfulness] = []
    skipped: list[int] = []
    for number in numbers:
        record = setup.compose(number, today)
        if record is None or record.teacher is None:
            skipped.append(number)
            continue
        try:
            results.append(
                judge_condensation(
                    lesson_no=number,
                    source_clips=setup.source_clips(number),
                    condensation=record.teacher.paraphrase,
                    prompt_template=template,
                    judge=judge,
                    thought=record.thought,
                )
            )
        except JudgeError as error:
            print(f"eval: lesson {number} could not be judged ({error})")
            return 1
        print(f"eval: lesson {number}: {results[-1].score:.0%}")
    if not results:
        print("eval: none of the lessons could be composed")
        return 1
    report = faithfulness_report(
        results,
        run_on=today,
        run_at=datetime.now(ZoneInfo("UTC")),
        writer_model=writer,
        judge_model=settings.judge_model_id,
        prompt_version=manifest.composition.prompt_version,
        judge_prompt_version=settings.judge_prompt_version,
        skipped=tuple(skipped),
    )
    drift = None
    mismatch = ""
    if baseline is not None:
        mismatch = not_comparable(report, baseline)
        if not mismatch:
            drift = compare_with_baseline(report, baseline, settings.drift_tolerance)
    summary = describe_report(report, drift)
    print()
    print(summary)
    if mismatch:
        print(f"\neval: not compared with the baseline ({mismatch})")
    if objects is not None:
        print(f"\neval: report saved as {save_report(objects, report)}")
        if args.set_baseline:
            set_baseline(objects, report)
            print("eval: this run is now the baseline")
    alarming = report.unsupported > 0 or (drift is not None and drift.alarming)
    mailer = _operator_mailer() if args.notify and alarming else None
    if mailer is not None:
        mailer.send(
            subject=f"Gita agent: lesson quality needs a look ({today.isoformat()})", text=summary
        )
        print("eval: the operator has been emailed")
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    evals = commands.add_parser("eval", help="measure lesson quality (costs a little)")
    eval_commands = evals.add_subparsers(dest="eval_command", metavar="<suite>", required=True)
    faithfulness = eval_commands.add_parser(
        "faithfulness", help="is every statement in his condensed passage in the source?"
    )
    store_options(faithfulness)
    faithfulness.add_argument("--lessons", nargs="*", type=int, default=None, metavar="LESSON_NO")
    faithfulness.add_argument("--writer", default="", help="try a different model as the writer")
    faithfulness.add_argument(
        "--set-baseline", action="store_true", help="make this run the baseline for drift checks"
    )
    faithfulness.set_defaults(run=_eval_faithfulness)
