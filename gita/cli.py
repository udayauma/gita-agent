"""Command-line entry point. Subcommands are added as their modules land."""

import argparse
import logging
import os
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from gita import __version__
from gita.canon import CHAPTERS, build_snapshot, fetch_source, read_snapshot
from gita.canon.loader import DEFAULT_TRANSLATOR, write_snapshot
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.compose.lesson import Prompts, compose_lesson
from gita.compose.render import render_html, render_text, subject
from gita.compose.talk import TalkPrompts, compose_talk_lesson
from gita.deliver.feedback import ImapInbox, Inbox, collect_feedback
from gita.deliver.mail import Mailer, SmtpMailer
from gita.deliver.recipients import (
    RecipientError,
    add_recipient,
    masked,
    read_recipients,
    remove_recipient,
)
from gita.deliver.reviewers import send_to_reviewers
from gita.deliver.run import DeliveryError, Rendered, deliver_once, notify_failure
from gita.deliver.store import LessonStore, LocalObjectStore, ObjectStore, gcs_store, sync_down
from gita.deliver.welcome import WELCOME_KEY, render_welcome, send_welcome
from gita.evals.faithfulness import (
    JudgeError,
    LessonFaithfulness,
    doubt_about_thought,
    judge_condensation,
)
from gita.evals.models import (
    Catalogue,
    CatalogueError,
    compare,
    describe,
    fetch_catalogue,
    in_use_problems,
)
from gita.evals.question import doubt_about_opening_line, doubt_about_question
from gita.evals.report import (
    compare_with_baseline,
    describe_report,
    faithfulness_report,
    not_comparable,
    read_baseline,
    save_report,
    set_baseline,
)
from gita.explain import explain_lesson, parse_day
from gita.ingest.pipeline import Manifest, ingest_video, read_manifest, read_segments, segments_path
from gita.ingest.transcribe import VertexTranscriber, vertex_client
from gita.models import LessonRecord, Segment, SequenceEntry, TalkSequence, VerseRef
from gita.retrieval.embed import EmbeddingSet, VertexEmbedder, build_embeddings
from gita.retrieval.match import Corpus, find_passages, related_verse
from gita.sequence.group import build_sequence, grouping_for_talk, read_sequence, write_sequence

DATA_DIR = Path("data")
PACK_DIR = Path("packs") / "chaganti-gita-telugu"


def canon_source_dir(data_dir: Path) -> Path:
    return data_dir / "canon" / "source"


def canon_snapshot_path(data_dir: Path) -> Path:
    return data_dir / "canon" / "canon.json"


def _canon_build(args: argparse.Namespace) -> int:
    source_dir = canon_source_dir(args.data_dir)
    fetch_source(source_dir)
    snapshot = build_snapshot(source_dir, translator=args.translator)
    path = canon_snapshot_path(args.data_dir)
    write_snapshot(snapshot, path)
    print(f"canon: {len(snapshot.verses)} verses, translation by {snapshot.translator}")
    print(f"canon: pinned at {snapshot.canon_commit[:7]}, written to {path}")
    return 0


def _canon_show(args: argparse.Namespace) -> int:
    snapshot = read_snapshot(canon_snapshot_path(args.data_dir))
    for text in args.refs:
        ref = VerseRef.parse(text)
        verse = snapshot.get(ref)
        chapter = CHAPTERS[ref.chapter - 1]
        print(f"Chapter {ref.chapter}, {chapter.name} ({chapter.meaning}) - verse {ref.verse}")
        print()
        print(verse.sanskrit.strip())
        print()
        print(verse.transliteration.strip())
        print()
        print(verse.translation)
        print(f"  - {verse.translator}")
        print()
        print("-" * 60)
    return 0


def _ingest_video(args: argparse.Namespace) -> int:
    manifest = read_manifest(args.pack_dir / "manifest.json")
    settings = manifest.transcription
    prompt = (args.pack_dir / "prompts" / f"{settings.prompt_version}.txt").read_text(
        encoding="utf-8"
    )
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("ingest: set --project or GCP_PROJECT_ID")
        return 2
    transcriber = VertexTranscriber(vertex_client(project), model_id=settings.model_id)
    for video_id in args.video_ids:
        report = ingest_video(
            manifest.video(video_id),
            settings=settings,
            prompt=prompt,
            transcriber=transcriber,
            data_dir=args.data_dir,
            transcript_version=args.transcript_version,
            max_windows=args.max_windows,
            parallel=args.parallel,
        )
        print(
            f"ingest: {report.video_id}: {report.windows_transcribed} windows transcribed, "
            f"{report.windows_skipped} already done, {report.windows_missing} still missing, "
            f"{report.segments} segments"
        )
        print(f"ingest: tokens this run: {report.input_tokens} in, {report.output_tokens} out")
    return 0


def embeddings_dir(data_dir: Path) -> Path:
    return data_dir / "embeddings"


def _all_segments(manifest: Manifest, data_dir: Path) -> list[Segment]:
    segments: list[Segment] = []
    for video in manifest.videos:
        path = segments_path(data_dir, video.video_id)
        if path.exists():
            segments.extend(read_segments(path))
    return segments


def _embed(args: argparse.Namespace) -> int:
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("embed: set --project or GCP_PROJECT_ID")
        return 2
    embedder = VertexEmbedder(vertex_client(project), manifest.retrieval.embedding_model_id)
    snapshot = read_snapshot(canon_snapshot_path(args.data_dir))
    passages, new_passages = build_embeddings(
        [(s.segment_id, s.english) for s in _all_segments(manifest, args.data_dir)],
        task="RETRIEVAL_DOCUMENT",
        model_id=manifest.retrieval.embedding_model_id,
        embedder=embedder,
        cache_path=embeddings_dir(args.data_dir) / "passages.json",
        parallel=args.parallel,
    )
    verses, new_verses = build_embeddings(
        [(str(v.ref), v.translation) for v in snapshot.verses],
        task="RETRIEVAL_QUERY",
        model_id=manifest.retrieval.embedding_model_id,
        embedder=embedder,
        cache_path=embeddings_dir(args.data_dir) / "verses.json",
        parallel=args.parallel,
    )
    print(f"embed: {len(passages)} passages ({new_passages} new)")
    print(f"embed: {len(verses)} verses ({new_verses} new)")
    return 0


def _match(args: argparse.Namespace) -> int:
    manifest = read_manifest(args.pack_dir / "manifest.json")
    segments = _all_segments(manifest, args.data_dir)
    corpus = Corpus(
        segments, EmbeddingSet.load(embeddings_dir(args.data_dir) / "passages.json").centred()
    )
    verses = EmbeddingSet.load(embeddings_dir(args.data_dir) / "verses.json").centred()
    match = find_passages(
        [VerseRef.parse(text) for text in args.refs],
        corpus=corpus,
        verse_embeddings=verses,
        threshold=manifest.retrieval.similarity_threshold,
    )
    print(f"match: {', '.join(str(v) for v in match.verses)}: {match.kind}")
    for candidate in match.candidates:
        segment = corpus.segments[candidate.segment_id]
        how = "cites the verse" if candidate.cited else "similar in meaning"
        print(f"  {candidate.score:.3f}  {how}  {segment.link}")
    return 0


def read_prompts(pack_dir: Path, version: str) -> Prompts:
    folder = pack_dir / "prompts"
    return Prompts(
        paraphrase=(folder / f"paraphrase_{version}.txt").read_text(encoding="utf-8"),
        # The verse-led preview has its own prompt: it writes no thought, so it must not
        # be asked for a question that follows from one.
        compose=(folder / f"verse_{version}.txt").read_text(encoding="utf-8"),
        version=version,
    )


def _lesson_preview(args: argparse.Namespace) -> int:
    """Compose a lesson for the given verses and print it. Nothing is sent or saved."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("lesson: set --project or GCP_PROJECT_ID")
        return 2
    try:
        refs = [VerseRef.parse(text) for text in args.refs]
        SequenceEntry(lesson_no=1, verses=tuple(refs))
    except ValueError:
        # Checked before anything is loaded or any model is called.
        print("lesson: give one verse, or consecutive verses of one chapter (e.g. 2.47 2.48)")
        return 2
    snapshot = read_snapshot(canon_snapshot_path(args.data_dir))
    segments = _all_segments(manifest, args.data_dir)
    corpus = Corpus(
        segments, EmbeddingSet.load(embeddings_dir(args.data_dir) / "passages.json").centred()
    )
    match = find_passages(
        refs,
        corpus=corpus,
        verse_embeddings=EmbeddingSet.load(embeddings_dir(args.data_dir) / "verses.json").centred(),
        threshold=manifest.retrieval.similarity_threshold,
    )
    record = compose_lesson(
        lesson_no=1,
        lesson_date=date.today(),
        verses=[snapshot.get(ref) for ref in refs],
        match=match,
        segment_for=corpus.segments.get,
        prompts=read_prompts(args.pack_dir, manifest.composition.prompt_version),
        generator=VertexGenerator(
            vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS), manifest.composition.model_id
        ),
        model_id=manifest.composition.model_id,
        canon_commit=snapshot.canon_commit,
    )
    print(
        render_text(
            record,
            honorific=manifest.teacher_honorific,
            teacher_name=manifest.teacher,
            video_titles={video.video_id: video.title for video in manifest.videos},
        )
    )
    return 0


def sequence_path(pack_dir: Path) -> Path:
    return pack_dir / "talk_sequence.json"


def _sequence_draft(args: argparse.Namespace) -> int:
    """Group every talk's clips into lessons and write the pack's talk sequence."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("sequence: set --project or GCP_PROJECT_ID")
        return 2
    version = manifest.composition.grouping_prompt_version
    template = (args.pack_dir / "prompts" / f"group_{version}.txt").read_text(encoding="utf-8")
    generator = VertexGenerator(
        vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS), manifest.composition.model_id
    )
    talks = []
    drafted = 0
    for video in manifest.videos:
        path = segments_path(args.data_dir, video.video_id)
        if not path.exists():
            print(f"sequence: {video.video_id} has no transcript yet; left out")
            continue
        segments = read_segments(path)
        grouping, was_drafted = grouping_for_talk(
            video.video_id,
            segments,
            prompt_template=template,
            prompt_version=version,
            generator=generator,
            data_dir=args.data_dir,
        )
        drafted += was_drafted
        talks.append((grouping, segments))
    sequence = build_sequence(manifest.pack_id, version, talks)
    write_sequence(sequence, sequence_path(args.pack_dir))
    print(f"sequence: {len(sequence.lessons)} lessons from {len(talks)} talks ({drafted} drafted)")
    return 0


class TalkSetup:
    """Everything needed to compose and render talk-led lessons, loaded once."""

    def __init__(
        self,
        pack_dir: Path,
        data_dir: Path,
        manifest: Manifest,
        project: str,
        writer_model: str | None = None,
    ) -> None:
        self.manifest = manifest
        # The model that writes lessons; an eval may try a different one.
        self.writer_model = writer_model or manifest.composition.model_id
        self.sequence: TalkSequence = read_sequence(sequence_path(pack_dir))
        self._snapshot = read_snapshot(canon_snapshot_path(data_dir))
        self._segments = {s.segment_id: s for s in _all_segments(manifest, data_dir)}
        self._corpus = Corpus(
            list(self._segments.values()),
            EmbeddingSet.load(embeddings_dir(data_dir) / "passages.json").centred(),
        )
        self._verse_embeddings = EmbeddingSet.load(
            embeddings_dir(data_dir) / "verses.json"
        ).centred()
        folder = pack_dir / "prompts"
        version = manifest.composition.prompt_version
        self._prompts = TalkPrompts(
            talk=(folder / f"talk_{version}.txt").read_text(encoding="utf-8"),
            compose=(folder / f"compose_{version}.txt").read_text(encoding="utf-8"),
            question=(folder / f"question_{version}.txt").read_text(encoding="utf-8"),
            version=version,
        )
        self._generator = VertexGenerator(
            vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS), self.writer_model
        )
        # The judge confirms the thought against his words before a lesson may carry it.
        self._judge = VertexGenerator(
            vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS),
            manifest.evaluation.judge_model_id,
        )
        self._judge_prompt = (
            folder / f"judge_faithfulness_{manifest.evaluation.judge_prompt_version}.txt"
        ).read_text(encoding="utf-8")
        self._question_judge_prompt = (
            folder / f"judge_question_{manifest.evaluation.question_judge_prompt_version}.txt"
        ).read_text(encoding="utf-8")
        self._about_judge_prompt = (
            folder / f"judge_about_{manifest.evaluation.about_judge_prompt_version}.txt"
        ).read_text(encoding="utf-8")
        self._titles = {video.video_id: video.title for video in manifest.videos}

    def missing_clips(self, number: int) -> list[str]:
        return [i for i in self.sequence.lesson(number).segment_ids if i not in self._segments]

    def _related(self, segment_ids: Sequence[str]) -> VerseRef | None:
        if not self.manifest.retrieval.suggest_verses:
            return None
        found = related_verse(
            segment_ids,
            corpus=self._corpus,
            verse_embeddings=self._verse_embeddings,
            threshold=self.manifest.retrieval.similarity_threshold,
        )
        return found[0] if found else None

    def compose(self, number: int, day: date) -> LessonRecord | None:
        # A lesson missing its conclusion must not be sent as if it were whole.
        missing = self.missing_clips(number)
        if missing:
            raise ValueError(
                f"lesson {number}: {len(missing)} of its clips are not transcribed yet "
                f"(first missing: {missing[0]}); ingest that talk and try again"
            )
        return compose_talk_lesson(
            lesson_no=number,
            lesson_date=day,
            segments=[self._segments[i] for i in self.sequence.lesson(number).segment_ids],
            verse_for=self._snapshot.find,
            related=self._related,
            prompts=self._prompts,
            generator=self._generator,
            model_id=self.writer_model,
            canon_commit=self._snapshot.canon_commit,
            thought_check=lambda thought, condensed: doubt_about_thought(
                source_clips=self.source_clips(number),
                condensation=condensed,
                thought=thought,
                prompt_template=self._judge_prompt,
                judge=self._judge,
            ),
            # The opening line describes his talk, so it is checked against the clips.
            about_check=lambda about, condensed: doubt_about_opening_line(
                source_clips=self.source_clips(number),
                line=about,
                prompt_template=self._about_judge_prompt,
                judge=self._judge,
            ),
            question_check=lambda thought, question, condensed: doubt_about_question(
                passage=condensed,
                thought=thought,
                question=question,
                prompt_template=self._question_judge_prompt,
                judge=self._judge,
            ),
        )

    def source_clips(self, number: int) -> list[str]:
        """The English of the clips a lesson is condensed from, for a judge to read."""
        return [self._segments[i].english for i in self.sequence.lesson(number).segment_ids]

    def text(self, record: LessonRecord) -> str:
        return render_text(
            record,
            honorific=self.manifest.teacher_honorific,
            teacher_name=self.manifest.teacher,
            video_titles=self._titles,
            total_lessons=len(self.sequence.lessons),
        )

    def rendered(self, record: LessonRecord) -> Rendered:
        return Rendered(
            subject=subject(record),
            text=self.text(record),
            html=render_html(
                record,
                honorific=self.manifest.teacher_honorific,
                teacher_name=self.manifest.teacher,
                video_titles=self._titles,
                total_lessons=len(self.sequence.lessons),
            ),
        )


def _lesson_talk(args: argparse.Namespace) -> int:
    """Compose talk-led lessons by number and print them. Nothing is sent or saved."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("lesson: set --project or GCP_PROJECT_ID")
        return 2
    setup = TalkSetup(args.pack_dir, args.data_dir, manifest, project)
    if any(not 1 <= number <= len(setup.sequence.lessons) for number in args.numbers):
        print(f"lesson: lesson numbers run from 1 to {len(setup.sequence.lessons)}")
        return 2
    # Every clip of every requested lesson must be stored before anything is composed.
    for number in args.numbers:
        missing = setup.missing_clips(number)
        if missing:
            print(
                f"lesson {number}: {len(missing)} of its clips are not transcribed yet "
                f"(first missing: {missing[0]}); ingest that talk and try again"
            )
            return 2
    for number in args.numbers:
        record = setup.compose(number, date.today())
        if record is None:
            print(f"lesson {number}: no teaching in this stretch; it would be skipped\n")
            continue
        print(setup.text(record))
    return 0


def _access_token() -> str:
    import google.auth
    import google.auth.transport.requests

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(google.auth.transport.requests.Request())  # type: ignore[no-untyped-call]
    return str(credentials.token)


def _operator_mailer() -> Mailer | None:
    """A mailer for notices, if mail is configured; evals still run without one."""
    env = os.environ
    settings = [env.get(name, "") for name in MAIL_SETTINGS]
    if not all(settings):
        return None
    return SmtpMailer(sender=settings[1], recipient=settings[0], password=settings[2])


MAIL_SETTINGS = ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL", "GITA_SMTP_PASSWORD")
MODELS_KEY = "evals/models.json"


def _open_store(args: argparse.Namespace) -> ObjectStore | None:
    if args.store_dir:
        return LocalObjectStore(args.store_dir)
    bucket = args.bucket or os.environ.get("GITA_BUCKET", "")
    return gcs_store(bucket) if bucket else None


def _models_watch(
    args: argparse.Namespace,
    fetch: Callable[[str, date], Catalogue] | None = None,
) -> int:
    """Compare today's model catalogue with the saved copy and report what changed."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    objects = _open_store(args)
    if not project or objects is None:
        print("models: set --project or GCP_PROJECT_ID, and --bucket, GITA_BUCKET or --store-dir")
        return 2
    today = date.today()
    try:
        now = fetch(project, today) if fetch else fetch_catalogue(_access_token, project, today)
    except CatalogueError as error:
        print(f"models: {error}")
        return 1
    saved = objects.read(MODELS_KEY)
    problems = in_use_problems(now, manifest.models_in_use())
    mailer = _operator_mailer() if args.notify else None
    if saved is None:
        objects.write(MODELS_KEY, now.model_dump_json().encode("utf-8"))
        ga = sum(model.generally_available for model in now.models)
        print(f"models: first look; saved {len(now.models)} models ({ga} generally available)")
        if problems:
            warning = describe(compare(now, now), problems)
            print(warning)
            if mailer is not None:
                mailer.send(
                    subject=f"Gita agent: a model we depend on needs a look ({today.isoformat()})",
                    text=warning,
                )
                print("models: the operator has been emailed")
        return 0
    change = compare(Catalogue.model_validate_json(saved), now)
    summary = describe(change, problems)
    if not change.anything and not problems:
        print(f"models: no change since the last look ({len(now.models)} models)")
        return 0
    print(summary)
    if mailer is not None:
        mailer.send(
            subject=f"Gita agent: model catalogue changed ({today.isoformat()})", text=summary
        )
        print("models: the operator has been emailed")
    objects.write(MODELS_KEY, now.model_dump_json().encode("utf-8"))
    return 0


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


class NoMailer:
    """Stands in for the mailer on a dry run; it must never be asked to send."""

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        raise RuntimeError("a dry run does not send mail")


def _today(timezone: str, given: str | None) -> date:
    if given:
        return date.fromisoformat(given)
    return datetime.now(ZoneInfo(timezone)).date()


def _open_imap() -> Inbox:
    return ImapInbox(
        address=os.environ["GITA_SENDER_EMAIL"], password=os.environ["GITA_SMTP_PASSWORD"]
    )


def _collect_feedback(
    objects: ObjectStore, mailer: Mailer, today: date, open_inbox: Callable[[], Inbox]
) -> None:
    """File replies from the learner and the reviewers. Never holds up the lesson."""
    try:
        owner = os.environ["GITA_LEARNER_EMAIL"].strip().lower()
        people = {r.email: r.shown_as for r in read_recipients(objects)}
        people[owner] = "the learner"
        inbox = open_inbox()
        try:
            summary = collect_feedback(
                inbox=inbox, store=objects, people=people, owner=owner, forward=mailer, today=today
            )
        finally:
            inbox.close()
    except Exception as error:
        print(f"deliver: feedback was not collected ({type(error).__name__}); the lesson goes on")
        return
    print(
        f"deliver: feedback: {summary.stored} stored, {summary.ignored} from others left "
        f"alone, {summary.failed} failed"
        + (f", {summary.left_for_later} left for tomorrow" if summary.left_for_later else "")
    )


def _reviewer_mailer(address: str) -> Mailer:
    return SmtpMailer(
        sender=os.environ["GITA_SENDER_EMAIL"],
        recipient=address,
        password=os.environ["GITA_SMTP_PASSWORD"],
    )


def _send_to_reviewers(
    args: argparse.Namespace,
    objects: ObjectStore,
    mailer: Mailer,
    lesson: Rendered,
    setup: TalkSetup,
    today: date,
) -> None:
    """Send the lesson on to reviewers. The learner's lesson is already sent and saved."""
    try:
        # The learner already has the lesson and the sender must not mail itself. The
        # list is checked here as well as when someone is added, because whoever adds
        # a reviewer may not have these addresses set on their machine.
        own = {
            os.environ.get(name, "").strip().lower()
            for name in ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL")
        }
        reviewers = [r for r in read_recipients(objects) if r.email not in own]
        if not reviewers:
            return
        note = (args.pack_dir / "reviewer_note.txt").read_text(encoding="utf-8")
        welcome = render_welcome(
            (args.pack_dir / "welcome.txt").read_text(encoding="utf-8").rstrip()
            + "\n\n## Giving feedback\n\n"
            + note,
            teacher=setup.manifest.teacher,
            honorific=setup.manifest.teacher_honorific,
            total_lessons=str(len(setup.sequence.lessons)),
        )
        problems = send_to_reviewers(
            store=objects,
            reviewers=reviewers,
            mailer_for=_reviewer_mailer,
            lesson=lesson,
            welcome=welcome,
            note=note,
            today=today,
        )
    except Exception as error:
        problems = [f"the reviewers' lesson could not be prepared ({type(error).__name__})"]
        print(f"deliver: reviewers: none reached; {problems[0]}")
    else:
        print(f"deliver: reviewers: {len(reviewers) - len(problems)} of {len(reviewers)} reached")
    if problems:
        try:
            mailer.send(
                subject=f"Gita lesson on {today.isoformat()}: a reviewer was not reached",
                text="Your own lesson was sent as usual.\n\nNot reached:\n"
                + "\n".join(f"- {problem}" for problem in problems)
                + "\n\nThey are not tried again today.",
            )
        except Exception:
            print("deliver: the notice about reviewers could not be sent")


def _recipients(args: argparse.Namespace) -> int:
    """Add, remove or list reviewers. The list lives in the private store only."""
    objects = _open_store(args)
    if objects is None:
        print("recipients: set --bucket, GITA_BUCKET or --store-dir")
        return 2
    env = os.environ
    try:
        if args.recipients_command == "add":
            added = add_recipient(
                objects,
                args.email,
                args.name,
                _today(env.get("GITA_TIMEZONE", "America/New_York"), None),
                not_allowed=(env.get("GITA_LEARNER_EMAIL", ""), env.get("GITA_SENDER_EMAIL", "")),
            )
            print(f"recipients: added {added.shown_as} ({masked(added.email)})")
        elif args.recipients_command == "remove":
            removed = remove_recipient(objects, args.email)
            print(f"recipients: removed {removed.shown_as} ({masked(removed.email)})")
        else:
            reviewers = read_recipients(objects)
            print(f"recipients: {len(reviewers)} reviewer(s)")
            for reviewer in reviewers:
                name = reviewer.name or "(no name)"
                print(f"  {name}  {masked(reviewer.email)}  {reviewer.added_on}")
    except RecipientError as error:
        print(f"recipients: {error}")
        return 1
    return 0


def _deliver(
    args: argparse.Namespace,
    open_bucket: Callable[[str], ObjectStore] = gcs_store,
    open_inbox: Callable[[], Inbox] = _open_imap,
) -> int:
    """Send today's lesson once. With --dry-run, compose it and send or save nothing."""
    env = os.environ
    project = args.project or env.get("GCP_PROJECT_ID", "")
    bucket = args.bucket or env.get("GITA_BUCKET", "")
    needed = {"--project or GCP_PROJECT_ID": project}
    if not args.store_dir:
        needed["--bucket or GITA_BUCKET (or --store-dir)"] = bucket
    if not args.dry_run:
        needed["GITA_LEARNER_EMAIL"] = env.get("GITA_LEARNER_EMAIL", "")
        needed["GITA_SENDER_EMAIL"] = env.get("GITA_SENDER_EMAIL", "")
        needed["GITA_SMTP_PASSWORD"] = env.get("GITA_SMTP_PASSWORD", "")
    missing = [name for name, value in needed.items() if not value]
    if missing:
        print("deliver: not configured: " + "; ".join(missing))
        return 2

    # The mailer comes first, so that a failure while fetching or loading data can
    # still be reported to the operator (M-3).
    mailer: Mailer = (
        NoMailer()
        if args.dry_run
        else SmtpMailer(
            sender=env["GITA_SENDER_EMAIL"],
            recipient=env["GITA_LEARNER_EMAIL"],
            password=env["GITA_SMTP_PASSWORD"],
        )
    )
    if args.welcome:
        return _welcome(args, mailer, bucket, open_bucket)
    # Until the configured date is known, a failure notice is dated by the machine's
    # clock. Everything from here on that can fail is inside the reporting below.
    today = date.today()
    try:
        today = _today(env.get("GITA_TIMEZONE", "America/New_York"), args.date)
        manifest = read_manifest(args.pack_dir / "manifest.json")
        objects: ObjectStore
        if args.store_dir:
            objects = LocalObjectStore(args.store_dir)
        else:
            objects = open_bucket(bucket)
            fetched = sync_down(objects, args.data_dir)
            print(f"deliver: {fetched} data files fetched from the bucket")
        setup = TalkSetup(args.pack_dir, args.data_dir, manifest, project)
    except Exception as error:
        problem = f"could not prepare the run ({type(error).__name__}: {error})"
        if not args.dry_run:
            notify_failure(mailer, today, problem)
        print(f"deliver: FAILED for {today}: {problem}")
        return 1
    if args.resend is not None:
        return _resend(args.resend, today, setup, mailer, dry_run=args.dry_run)
    printed: list[str] = []
    sent_as: list[Rendered] = []

    def render(record: LessonRecord) -> Rendered:
        rendered = setup.rendered(record)
        printed.append(rendered.text)
        sent_as.append(rendered)
        return rendered

    if not args.dry_run:
        _collect_feedback(objects, mailer, today, open_inbox)

    try:
        result = deliver_once(
            today=today,
            store=LessonStore(objects),
            total_lessons=len(setup.sequence.lessons),
            compose=setup.compose,
            render=render,
            mailer=mailer,
            dry_run=args.dry_run,
        )
    except DeliveryError as error:
        print(f"deliver: FAILED for {today}: {error}")
        return 1
    skipped = f", skipped {list(result.skipped)}" if result.skipped else ""
    print(f"deliver: {today}: {result.outcome}, lesson {result.lesson_no}{skipped}")
    if result.outcome == "sent" and sent_as:
        _send_to_reviewers(args, objects, mailer, sent_as[-1], setup, today)
    if args.dry_run and printed:
        print()
        print(printed[-1])
    return 0


def _resend(number: int, today: date, setup: TalkSetup, mailer: Mailer, *, dry_run: bool) -> int:
    """Compose a lesson again and email it, outside the daily sequence.

    For looking at a lesson after the prompts or the layout have changed. Nothing is
    recorded and the position does not move, so the record of what was first sent on
    its day stays as it was (M-10), and the daily run is unaffected.
    """
    try:
        if not 1 <= number <= len(setup.sequence.lessons):
            raise ValueError(f"there is no lesson {number}")
        record = setup.compose(number, today)
        if record is None:
            print(f"deliver: lesson {number} holds no teaching; nothing to send again")
            return 0
        rendered = setup.rendered(record)
        subject_line = f"{rendered.subject} (sent again)"
        if dry_run:
            print(f"deliver: lesson {number} composed again; a dry run sends nothing\n")
            print(f"Subject: {subject_line}\n\n{rendered.text}")
            return 0
        mailer.send(subject=subject_line, text=rendered.text, html=rendered.html)
    except Exception as error:
        print(f"deliver: sending lesson {number} again FAILED ({type(error).__name__}: {error})")
        return 1
    print(f"deliver: lesson {number} sent again; nothing recorded, position unchanged")
    return 0


def _welcome(
    args: argparse.Namespace,
    mailer: Mailer,
    bucket: str,
    open_bucket: Callable[[str], ObjectStore],
) -> int:
    """Send the one-time welcome. With --dry-run, print it and send or save nothing."""
    try:
        today = _today(os.environ.get("GITA_TIMEZONE", "America/New_York"), args.date)
        manifest = read_manifest(args.pack_dir / "manifest.json")
        sequence = read_sequence(sequence_path(args.pack_dir))
        rendered = render_welcome(
            (args.pack_dir / "welcome.txt").read_text(encoding="utf-8"),
            teacher=manifest.teacher,
            honorific=manifest.teacher_honorific,
            total_lessons=str(len(sequence.lessons)),
        )
        objects: ObjectStore = (
            LocalObjectStore(args.store_dir) if args.store_dir else open_bucket(bucket)
        )
        outcome = send_welcome(
            store=objects, mailer=mailer, rendered=rendered, today=today, dry_run=args.dry_run
        )
    except Exception as error:
        print(f"deliver: the welcome FAILED ({type(error).__name__}: {error})")
        return 1
    print(f"deliver: welcome: {outcome} (recorded as {WELCOME_KEY})")
    if outcome == "unconfirmed":
        print(
            "deliver: an earlier run began sending the welcome and did not confirm it. "
            f"Check the inbox; to send it again, delete {WELCOME_KEY} from the store."
        )
        return 1
    if args.dry_run:
        print()
        print(f"Subject: {rendered.subject}")
        print()
        print(rendered.text)
    return 0


def _explain(args: argparse.Namespace) -> int:
    """Print where the lesson sent on one day came from (M-12). Reads; never writes."""
    day = parse_day(args.date)
    if day is None:
        print(f"explain: not a date: {args.date!r} (write it as YYYY-MM-DD)")
        return 1
    objects = _open_store(args)
    if objects is None:
        print("explain: set --bucket, GITA_BUCKET or --store-dir")
        return 2
    record = LessonStore(objects).lesson_for(day)
    if record is None:
        print(f"explain: no lesson was sent on {day.isoformat()}")
        return 1
    manifest = read_manifest(args.pack_dir / "manifest.json")
    stored = {s.segment_id: s for s in _all_segments(manifest, args.data_dir)}
    print(explain_lesson(record, stored), end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gita",
        description="One short Bhagavad Gita lesson by email each morning.",
    )
    parser.add_argument("--version", action="version", version=f"gita {__version__}")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA_DIR,
        help="private working folder, never committed (default: data)",
    )
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    canon = commands.add_parser("canon", help="the verses, from the pinned public dataset")
    canon_commands = canon.add_subparsers(dest="canon_command", metavar="<action>", required=True)

    build = canon_commands.add_parser("build", help="download the pinned canon and build it")
    build.add_argument("--translator", default=DEFAULT_TRANSLATOR)
    build.set_defaults(run=_canon_build)

    show = canon_commands.add_parser("show", help="print verses, e.g. gita canon show 2.47")
    show.add_argument("refs", nargs="+", metavar="CHAPTER.VERSE")
    show.set_defaults(run=_canon_show)

    ingest = commands.add_parser("ingest", help="transcribe the teacher's videos (costs money)")
    ingest_commands = ingest.add_subparsers(
        dest="ingest_command", metavar="<action>", required=True
    )
    video = ingest_commands.add_parser("video", help="transcribe one or more videos by ID")
    video.add_argument("video_ids", nargs="+", metavar="VIDEO_ID")
    video.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    video.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    video.add_argument("--transcript-version", required=True, help="a label, e.g. today's date")
    video.add_argument(
        "--max-windows",
        type=int,
        default=None,
        help="transcribe at most N missing windows this run",
    )
    video.add_argument("--parallel", type=int, default=1, help="windows in flight at once")
    video.set_defaults(run=_ingest_video)

    embed = commands.add_parser("embed", help="embed passages and verses for matching")
    embed.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    embed.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    embed.add_argument("--parallel", type=int, default=4)
    embed.set_defaults(run=_embed)

    match = commands.add_parser("match", help="show the teacher's passages for a lesson's verses")
    match.add_argument("refs", nargs="+", metavar="CHAPTER.VERSE")
    match.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    match.set_defaults(run=_match)

    lesson = commands.add_parser("lesson", help="compose lessons")
    lesson_commands = lesson.add_subparsers(
        dest="lesson_command", metavar="<action>", required=True
    )
    preview = lesson_commands.add_parser(
        "preview", help="compose and print a lesson for these verses; sends nothing"
    )
    preview.add_argument("refs", nargs="+", metavar="CHAPTER.VERSE")
    preview.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    preview.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    preview.set_defaults(run=_lesson_preview)

    talk = lesson_commands.add_parser(
        "talk", help="compose and print talk-led lessons by number; sends nothing"
    )
    talk.add_argument("numbers", nargs="+", type=int, metavar="LESSON_NO")
    talk.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    talk.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    talk.set_defaults(run=_lesson_talk)

    deliver = commands.add_parser(
        "deliver", help="send today's lesson once (the daily job); --dry-run sends nothing"
    )
    deliver.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    deliver.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    deliver.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
    deliver.add_argument(
        "--store-dir", type=Path, default=None, help="keep state and records in a folder instead"
    )
    deliver.add_argument(
        "--date", default=None, help="YYYY-MM-DD; default is today in GITA_TIMEZONE"
    )
    deliver.add_argument(
        "--dry-run", action="store_true", help="compose and print; send and save nothing"
    )
    deliver.add_argument(
        "--resend",
        type=int,
        default=None,
        metavar="LESSON_NO",
        help="compose that lesson again and email it; records nothing, moves nothing",
    )
    deliver.add_argument(
        "--welcome",
        action="store_true",
        help="send the one-time welcome instead of a lesson; it is never sent twice",
    )
    deliver.set_defaults(run=_deliver)

    def store_options(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--pack-dir", type=Path, default=PACK_DIR)
        parser.add_argument(
            "--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)"
        )
        parser.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
        parser.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
        parser.add_argument(
            "--notify", action="store_true", help="email the operator if something needs a look"
        )

    recipients = commands.add_parser(
        "recipients", help="the reviewers who also receive each lesson (kept privately)"
    )
    recipient_commands = recipients.add_subparsers(
        dest="recipients_command", metavar="<action>", required=True
    )
    for action, text in (
        ("add", "register a reviewer"),
        ("remove", "stop sending to a reviewer"),
        ("list", "show who is registered, with addresses masked"),
    ):
        sub = recipient_commands.add_parser(action, help=text)
        sub.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
        sub.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
        if action != "list":
            sub.add_argument("email")
        if action == "add":
            sub.add_argument("--name", default="", help="how to refer to them in notes to you")
        sub.set_defaults(run=_recipients)

    models = commands.add_parser("models", help="the catalogue of models on Vertex AI")
    models_commands = models.add_subparsers(
        dest="models_command", metavar="<action>", required=True
    )
    watch = models_commands.add_parser(
        "watch", help="compare the catalogue with the saved copy and report what changed"
    )
    store_options(watch)
    watch.set_defaults(run=_models_watch)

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

    sequence = commands.add_parser("sequence", help="the order of lessons through his talks")
    sequence_commands = sequence.add_subparsers(
        dest="sequence_command", metavar="<action>", required=True
    )
    draft = sequence_commands.add_parser(
        "draft", help="group each talk's clips into lessons and write the talk sequence"
    )
    draft.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    draft.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    draft.set_defaults(run=_sequence_draft)

    explain = commands.add_parser("explain", help="show where the lesson sent on a date came from")
    explain.add_argument("date", metavar="DATE", help="the day it was sent, as YYYY-MM-DD")
    explain.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    explain.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
    explain.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
    explain.set_defaults(run=_explain)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    run = args.run
    result: int = run(args)
    return result
