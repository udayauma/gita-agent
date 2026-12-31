"""`gita lesson`: compose a lesson and print it. Nothing is sent or saved."""

import argparse
import os
from datetime import date
from pathlib import Path

from gita.canon import read_snapshot
from gita.cli.setup import PACK_DIR, TalkSetup, _all_segments, canon_snapshot_path, embeddings_dir
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.compose.lesson import Prompts, compose_lesson
from gita.compose.render import render_text
from gita.ingest.pipeline import read_manifest
from gita.ingest.transcribe import vertex_client
from gita.models import SequenceEntry, VerseRef
from gita.retrieval.embed import EmbeddingSet
from gita.retrieval.match import Corpus, find_passages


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


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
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
