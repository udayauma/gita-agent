"""What several command groups share: folders, stored data, the talk setup, the store and mail."""

import argparse
import os
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from gita.canon import read_snapshot
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.compose.render import render_html, render_text, subject
from gita.compose.talk import TalkPrompts, compose_talk_lesson
from gita.deliver.mail import Mailer, SmtpMailer
from gita.deliver.run import Rendered
from gita.deliver.store import LocalObjectStore, ObjectStore, gcs_store
from gita.evals.faithfulness import doubt_about_thought
from gita.evals.question import doubt_about_opening_line, doubt_about_question
from gita.ingest.pipeline import Manifest, read_segments, segments_path
from gita.ingest.transcribe import vertex_client
from gita.models import LessonRecord, Segment, TalkSequence, VerseRef
from gita.retrieval.embed import EmbeddingSet
from gita.retrieval.match import Corpus, related_verse
from gita.sequence.group import read_sequence

DATA_DIR = Path("data")
PACK_DIR = Path("packs") / "chaganti-gita-telugu"


def canon_source_dir(data_dir: Path) -> Path:
    return data_dir / "canon" / "source"


def canon_snapshot_path(data_dir: Path) -> Path:
    return data_dir / "canon" / "canon.json"


def embeddings_dir(data_dir: Path) -> Path:
    return data_dir / "embeddings"


def sequence_path(pack_dir: Path) -> Path:
    return pack_dir / "talk_sequence.json"


def _all_segments(manifest: Manifest, data_dir: Path) -> list[Segment]:
    segments: list[Segment] = []
    for video in manifest.videos:
        path = segments_path(data_dir, video.video_id)
        if path.exists():
            segments.extend(read_segments(path))
    return segments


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


def _operator_mailer() -> Mailer | None:
    """A mailer for notices, if mail is configured; evals still run without one."""
    env = os.environ
    settings = [env.get(name, "") for name in MAIL_SETTINGS]
    if not all(settings):
        return None
    return SmtpMailer(sender=settings[1], recipient=settings[0], password=settings[2])


MAIL_SETTINGS = ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL", "GITA_SMTP_PASSWORD")


def _open_store(args: argparse.Namespace) -> ObjectStore | None:
    if args.store_dir:
        return LocalObjectStore(args.store_dir)
    bucket = args.bucket or os.environ.get("GITA_BUCKET", "")
    return gcs_store(bucket) if bucket else None


class NoMailer:
    """Stands in for the mailer on a dry run; it must never be asked to send."""

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        raise RuntimeError("a dry run does not send mail")


def _today(timezone: str, given: str | None) -> date:
    if given:
        return date.fromisoformat(given)
    return datetime.now(ZoneInfo(timezone)).date()


def store_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    parser.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    parser.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
    parser.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
    parser.add_argument(
        "--notify", action="store_true", help="email the operator if something needs a look"
    )
