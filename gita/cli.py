"""Command-line entry point. Subcommands are added as their modules land."""

import argparse
import logging
import os
from collections.abc import Sequence
from pathlib import Path

from gita import __version__
from gita.canon import CHAPTERS, build_snapshot, fetch_source, read_snapshot
from gita.canon.loader import DEFAULT_TRANSLATOR, write_snapshot
from gita.ingest.pipeline import ingest_video, read_manifest
from gita.ingest.transcribe import VertexTranscriber, vertex_client
from gita.models import VerseRef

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
