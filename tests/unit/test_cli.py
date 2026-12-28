import json
from pathlib import Path
from typing import Any

import pytest

from gita import __version__, cli
from gita.canon import build_snapshot
from gita.canon.loader import write_snapshot
from gita.cli import main
from gita.ingest.pipeline import write_segments
from gita.models import Segment, VerseRef
from gita.retrieval.embed import EmbeddingSet
from tests.support.canon_source import TRANSLATOR, write_source


def test_no_arguments_prints_help_and_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: gita" in capsys.readouterr().out


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_canon_show_prints_a_verse_from_the_snapshot(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    snapshot = build_snapshot(write_source(tmp_path / "src"), translator=TRANSLATOR)
    write_snapshot(snapshot, tmp_path / "canon" / "canon.json")
    assert main(["--data-dir", str(tmp_path), "canon", "show", "2.47"]) == 0
    out = capsys.readouterr().out
    assert "Chapter 2, Sāṅkhya Yoga" in out
    assert "(invented sanskrit 2.47)" in out
    assert "Invented translation of 2.47" in out
    assert TRANSLATOR in out


PACK_DIR = Path(__file__).resolve().parents[2] / "packs" / "chaganti-gita-telugu"
FIRST_VIDEO = json.loads((PACK_DIR / "manifest.json").read_text())["videos"][0]["video_id"]


def invented_segment(number: int, *refs: str) -> Segment:
    return Segment.model_validate(
        {
            "segment_id": f"{FIRST_VIDEO}:w{number:03d}:{number * 120:05d}",
            "source_id": "gita",
            "video_id": FIRST_VIDEO,
            "start_s": number * 120,
            "end_s": number * 120 + 130,
            "telugu": "(invented telugu)",
            "english": f"(invented passage {number}) " + "word " * number,
            "verse_refs": [VerseRef.parse(r) for r in refs],
            "confidence": "high",
            "model_id": "test-model",
            "prompt_version": "transcribe_v2",
            "transcript_version": "test",
        }
    )


class FakeEmbedder:
    calls = 0

    def __init__(self, client: Any, model_id: str) -> None:
        self.model_id = model_id

    def embed(self, text: str, task: str) -> list[float]:
        type(self).calls += 1
        return [float(len(text) % 7 + 1), float(len(text) % 3), 1.0]


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder with an invented canon and two invented passages; no network."""
    snapshot = build_snapshot(write_source(tmp_path / "src"), translator=TRANSLATOR)
    write_snapshot(snapshot, tmp_path / "canon" / "canon.json")
    write_segments(
        [invented_segment(1, "2.47"), invented_segment(2)],
        tmp_path / "segments" / f"{FIRST_VIDEO}.jsonl",
    )
    monkeypatch.setattr(cli, "vertex_client", lambda project: object())
    monkeypatch.setattr(cli, "VertexEmbedder", FakeEmbedder)
    FakeEmbedder.calls = 0
    return tmp_path


def test_embed_needs_a_project(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    assert main(["--data-dir", str(workspace), "embed"]) == 2
    assert "set --project or GCP_PROJECT_ID" in capsys.readouterr().out
    assert FakeEmbedder.calls == 0


def test_embed_builds_both_caches_and_a_rerun_embeds_nothing(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-dir", str(workspace), "embed", "--project", "p"]) == 0
    out = capsys.readouterr().out
    assert "2 passages (2 new)" in out
    assert "701 verses (701 new)" in out
    passages = EmbeddingSet.load(workspace / "embeddings" / "passages.json")
    assert (len(passages), passages.task) == (2, "RETRIEVAL_DOCUMENT")
    assert EmbeddingSet.load(workspace / "embeddings" / "verses.json").task == "RETRIEVAL_QUERY"

    before = FakeEmbedder.calls
    assert main(["--data-dir", str(workspace), "embed", "--project", "p"]) == 0
    assert FakeEmbedder.calls == before
    assert "2 passages (0 new)" in capsys.readouterr().out


def test_embed_reads_the_project_from_the_environment(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GCP_PROJECT_ID", "from-env")
    assert main(["--data-dir", str(workspace), "embed"]) == 0


def test_match_prefers_the_passage_that_cites_the_verse(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--data-dir", str(workspace), "embed", "--project", "p"])
    capsys.readouterr()
    assert main(["--data-dir", str(workspace), "match", "2.47"]) == 0
    out = capsys.readouterr().out
    assert "match: 2.47: cited" in out
    assert "cites the verse" in out
    assert f"watch?v={FIRST_VIDEO}&t=120s" in out
