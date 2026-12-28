"""Command-line entry point. Subcommands are added as their modules land."""

import argparse
import logging
import os
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from gita import __version__
from gita.canon import CHAPTERS, build_snapshot, fetch_source, read_snapshot
from gita.canon.loader import DEFAULT_TRANSLATOR, write_snapshot
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.compose.lesson import Prompts, compose_lesson
from gita.compose.render import render_text
from gita.compose.talk import TalkPrompts, compose_talk_lesson
from gita.ingest.pipeline import Manifest, ingest_video, read_manifest, read_segments, segments_path
from gita.ingest.transcribe import VertexTranscriber, vertex_client
from gita.models import Segment, SequenceEntry, VerseRef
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
        compose=(folder / f"compose_{version}.txt").read_text(encoding="utf-8"),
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


def _lesson_talk(args: argparse.Namespace) -> int:
    """Compose talk-led lessons by number and print them. Nothing is sent or saved."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    if not project:
        print("lesson: set --project or GCP_PROJECT_ID")
        return 2
    sequence = read_sequence(sequence_path(args.pack_dir))
    if any(not 1 <= number <= len(sequence.lessons) for number in args.numbers):
        print(f"lesson: lesson numbers run from 1 to {len(sequence.lessons)}")
        return 2
    snapshot = read_snapshot(canon_snapshot_path(args.data_dir))
    segments = {s.segment_id: s for s in _all_segments(manifest, args.data_dir)}
    corpus = Corpus(
        list(segments.values()),
        EmbeddingSet.load(embeddings_dir(args.data_dir) / "passages.json").centred(),
    )
    verse_embeddings = EmbeddingSet.load(embeddings_dir(args.data_dir) / "verses.json").centred()
    folder = args.pack_dir / "prompts"
    version = manifest.composition.prompt_version
    prompts = TalkPrompts(
        talk=(folder / f"talk_{version}.txt").read_text(encoding="utf-8"),
        compose=(folder / f"compose_{version}.txt").read_text(encoding="utf-8"),
        question=(folder / f"question_{version}.txt").read_text(encoding="utf-8"),
        version=version,
    )
    generator = VertexGenerator(
        vertex_client(project, timeout_ms=REQUEST_TIMEOUT_MS), manifest.composition.model_id
    )

    def related(segment_ids: Sequence[str]) -> VerseRef | None:
        found = related_verse(
            segment_ids,
            corpus=corpus,
            verse_embeddings=verse_embeddings,
            threshold=manifest.retrieval.similarity_threshold,
        )
        return found[0] if found else None

    # Every clip of every requested lesson must be stored before anything is composed:
    # a lesson missing its conclusion must not be printed as if it were whole.
    for number in args.numbers:
        missing = [i for i in sequence.lesson(number).segment_ids if i not in segments]
        if missing:
            print(
                f"lesson {number}: {len(missing)} of its clips are not transcribed yet "
                f"(first missing: {missing[0]}); ingest that talk and try again"
            )
            return 2

    for number in args.numbers:
        entry = sequence.lesson(number)
        record = compose_talk_lesson(
            lesson_no=number,
            lesson_date=date.today(),
            segments=[segments[i] for i in entry.segment_ids],
            verse_for=snapshot.find,
            related=related,
            prompts=prompts,
            generator=generator,
            model_id=manifest.composition.model_id,
            canon_commit=snapshot.canon_commit,
        )
        if record is None:
            print(f"lesson {number}: no teaching in this stretch; it would be skipped\n")
            continue
        print(
            render_text(
                record,
                honorific=manifest.teacher_honorific,
                teacher_name=manifest.teacher,
                video_titles={video.video_id: video.title for video in manifest.videos},
                total_lessons=len(sequence.lessons),
            )
        )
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
