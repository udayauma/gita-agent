"""`gita embed` and `gita match`: embeddings, and the passages that match a verse."""

import argparse
import os
from pathlib import Path

from gita.canon import read_snapshot
from gita.cli.setup import PACK_DIR, _all_segments, canon_snapshot_path, embeddings_dir
from gita.ingest.pipeline import read_manifest
from gita.ingest.transcribe import vertex_client
from gita.models import VerseRef
from gita.retrieval.embed import EmbeddingSet, VertexEmbedder, build_embeddings
from gita.retrieval.match import Corpus, find_passages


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


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    embed = commands.add_parser("embed", help="embed passages and verses for matching")
    embed.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    embed.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    embed.add_argument("--parallel", type=int, default=4)
    embed.set_defaults(run=_embed)

    match = commands.add_parser("match", help="show the teacher's passages for a lesson's verses")
    match.add_argument("refs", nargs="+", metavar="CHAPTER.VERSE")
    match.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    match.set_defaults(run=_match)
