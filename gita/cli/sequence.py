"""`gita sequence`: group each talk's clips into lessons."""

import argparse
import os
from pathlib import Path

from gita.cli.setup import PACK_DIR, sequence_path
from gita.compose.generate import REQUEST_TIMEOUT_MS, VertexGenerator
from gita.ingest.pipeline import read_manifest, read_segments, segments_path
from gita.ingest.transcribe import vertex_client
from gita.sequence.group import build_sequence, grouping_for_talk, write_sequence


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


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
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
