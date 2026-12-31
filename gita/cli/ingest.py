"""`gita ingest`: transcribe the teacher's videos."""

import argparse
import os
from pathlib import Path

from gita.cli.setup import PACK_DIR
from gita.ingest.pipeline import ingest_video, read_manifest
from gita.ingest.transcribe import VertexTranscriber, vertex_client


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


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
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
