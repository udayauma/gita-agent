"""`gita explain`: show where the lesson sent on a date came from."""

import argparse
from pathlib import Path

from gita.cli.setup import PACK_DIR, _all_segments, _open_store
from gita.deliver.store import LessonStore
from gita.explain import explain_lesson, parse_day
from gita.ingest.pipeline import read_manifest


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


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    explain = commands.add_parser("explain", help="show where the lesson sent on a date came from")
    explain.add_argument("date", metavar="DATE", help="the day it was sent, as YYYY-MM-DD")
    explain.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    explain.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
    explain.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
    explain.set_defaults(run=_explain)
