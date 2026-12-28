"""Retrieval: the embedding cache and the choice of passage. All text is invented."""

import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from gita.models import Segment, VerseRef
from gita.retrieval.embed import (
    ATTEMPTS,
    EmbeddingError,
    EmbeddingSet,
    Task,
    VertexEmbedder,
    build_embeddings,
    normalise,
    text_hash,
)
from gita.retrieval.match import Corpus, find_passages

# A tiny meaning-space for tests: each axis is a topic.
TOPICS = {"duty": (1, 0, 0), "devotion": (0, 1, 0), "fear": (0, 0, 1)}


def vector(**weights: float) -> list[float]:
    total = np.zeros(3)
    for topic, weight in weights.items():
        total += weight * np.array(TOPICS[topic], dtype=float)
    return [float(x) for x in total]


def ref(text: str) -> VerseRef:
    return VerseRef.parse(text)


def segment(segment_id: str, *refs: str, confidence: str = "high") -> Segment:
    return Segment.model_validate(
        {
            "segment_id": segment_id,
            "source_id": "gita",
            "video_id": "vid123",
            "start_s": 0,
            "end_s": 130,
            "telugu": "(invented telugu)",
            "english": f"(invented passage {segment_id})",
            "verse_refs": [ref(r) for r in refs],
            "confidence": confidence,
            "model_id": "test-model",
            "prompt_version": "transcribe_v2",
            "transcript_version": "test",
        }
    )


def embedding_set(vectors: dict[str, list[float]]) -> EmbeddingSet:
    rows = normalise(np.array(list(vectors.values()), dtype=np.float32))
    return EmbeddingSet(list(vectors), ["h"] * len(vectors), rows)


class FakeEmbedder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Task]] = []

    def embed(self, text: str, task: Task) -> list[float]:
        self.calls.append((text, task))
        return [float(len(text)), 1.0, 0.0]


class TestBuildEmbeddings:
    ITEMS = [("a", "first text"), ("b", "second, longer text")]

    def build(
        self, tmp_path: Path, embedder: Any, items: Any = None, model_id: str = "embed-a"
    ) -> Any:
        return build_embeddings(
            self.ITEMS if items is None else items,
            task="RETRIEVAL_DOCUMENT",
            model_id=model_id,
            embedder=embedder,
            cache_path=tmp_path / "emb.json",
        )

    def test_embeds_every_item_as_a_unit_vector(self, tmp_path: Path) -> None:
        embedder = FakeEmbedder()
        result, new = self.build(tmp_path, embedder)
        assert (len(result), new) == (2, 2)
        assert result.ids == ["a", "b"]
        assert np.allclose(np.linalg.norm(result.vectors, axis=1), 1.0)
        assert [task for _, task in embedder.calls] == ["RETRIEVAL_DOCUMENT"] * 2

    def test_a_rerun_embeds_nothing(self, tmp_path: Path) -> None:
        first, _ = self.build(tmp_path, FakeEmbedder())
        again = FakeEmbedder()
        second, new = self.build(tmp_path, again)
        assert (again.calls, new) == ([], 0)
        assert np.allclose(first.vectors, second.vectors, atol=1e-5)

    def test_only_new_or_changed_text_is_embedded(self, tmp_path: Path) -> None:
        self.build(tmp_path, FakeEmbedder())
        again = FakeEmbedder()
        items = [("a", "first text"), ("b", "second text, edited"), ("c", "third")]
        result, new = self.build(tmp_path, again, items)
        assert sorted(text for text, _ in again.calls) == ["second text, edited", "third"]
        assert (new, result.ids) == (2, ["a", "b", "c"])

    def test_items_no_longer_present_are_dropped(self, tmp_path: Path) -> None:
        self.build(tmp_path, FakeEmbedder())
        result, new = self.build(tmp_path, FakeEmbedder(), [("b", "second, longer text")])
        assert (result.ids, new) == (["b"], 0)
        assert EmbeddingSet.load(tmp_path / "emb.json").ids == ["b"]

    def test_no_items_gives_an_empty_set(self, tmp_path: Path) -> None:
        result, new = self.build(tmp_path, FakeEmbedder(), [])
        assert (len(result), new) == (0, 0)

    def test_parallel_gives_the_same_result(self, tmp_path: Path) -> None:
        one, _ = self.build(tmp_path / "one", FakeEmbedder())
        many, _ = build_embeddings(
            self.ITEMS,
            task="RETRIEVAL_DOCUMENT",
            model_id="embed-a",
            embedder=FakeEmbedder(),
            cache_path=tmp_path / "many" / "emb.json",
            parallel=4,
        )
        assert np.allclose(one.vectors, many.vectors)

    def test_a_different_model_rebuilds_everything(self, tmp_path: Path) -> None:
        self.build(tmp_path, FakeEmbedder())
        again = FakeEmbedder()
        result, new = self.build(tmp_path, again, model_id="embed-b")
        assert (len(again.calls), new) == (2, 2)
        assert EmbeddingSet.load(tmp_path / "emb.json").model_id == "embed-b"
        assert result.model_id == "embed-b"

    def test_a_different_task_rebuilds_everything(self, tmp_path: Path) -> None:
        self.build(tmp_path, FakeEmbedder())
        again = FakeEmbedder()
        build_embeddings(
            self.ITEMS,
            task="RETRIEVAL_QUERY",
            model_id="embed-a",
            embedder=again,
            cache_path=tmp_path / "emb.json",
        )
        assert len(again.calls) == 2
        assert EmbeddingSet.load(tmp_path / "emb.json").task == "RETRIEVAL_QUERY"

    def test_an_empty_cache_can_be_loaded_and_built_on(self, tmp_path: Path) -> None:
        self.build(tmp_path, FakeEmbedder(), [])
        loaded = EmbeddingSet.load(tmp_path / "emb.json")
        assert (len(loaded), loaded.vectors.shape) == (0, (0, 768))
        result, new = self.build(tmp_path, FakeEmbedder())
        assert (len(result), new) == (2, 2)

    def test_a_failed_request_keeps_the_finished_ones(self, tmp_path: Path) -> None:
        class FailsOnSecond(FakeEmbedder):
            def embed(self, text: str, task: Task) -> list[float]:
                if text.startswith("second"):
                    raise RuntimeError("busy")
                return super().embed(text, task)

        with pytest.raises(EmbeddingError, match="1 of 2 items could not be embedded"):
            self.build(tmp_path, FailsOnSecond())
        assert EmbeddingSet.load(tmp_path / "emb.json").ids == ["a"]
        retry = FakeEmbedder()
        result, new = self.build(tmp_path, retry)
        assert [text for text, _ in retry.calls] == ["second, longer text"]
        assert (result.ids, new) == (["a", "b"], 1)

    def test_text_hash_changes_with_the_text(self) -> None:
        assert text_hash("a") != text_hash("b")
        assert text_hash("a") == text_hash("a")


class TestEmbeddingSet:
    def test_round_trips_through_its_file(self, tmp_path: Path) -> None:
        original = embedding_set({"x": vector(duty=1), "y": vector(devotion=1, fear=1)})
        original.save(tmp_path / "set.json")
        loaded = EmbeddingSet.load(tmp_path / "set.json")
        assert loaded.ids == ["x", "y"]
        assert "x" in loaded and "z" not in loaded
        assert np.allclose(loaded.vector("y"), original.vector("y"), atol=1e-5)

    def test_centring_removes_what_every_item_shares(self) -> None:
        # Everything leans heavily the same way, as verses and passages of one text do.
        shared = {"duty": 10.0}
        raw = embedding_set(
            {
                "a": vector(**shared, devotion=1.0),
                "b": vector(**shared, fear=1.0),
                "c": vector(**shared, devotion=0.9),
            }
        )
        assert float(raw.vector("a") @ raw.vector("b")) > 0.95
        centred = raw.centred()
        assert centred.ids == raw.ids
        assert np.allclose(np.linalg.norm(centred.vectors, axis=1), 1.0, atol=1e-5)
        assert float(centred.vector("a") @ centred.vector("c")) > 0.5
        assert float(centred.vector("a") @ centred.vector("b")) < 0.0

    def test_centring_an_empty_set_is_harmless(self) -> None:
        empty = EmbeddingSet([], [], np.zeros((0, 3), dtype=np.float32))
        assert len(empty.centred()) == 0

    def test_mismatched_lengths_are_refused(self) -> None:
        with pytest.raises(ValueError):
            EmbeddingSet(["a", "b"], ["h"], np.zeros((2, 3), dtype=np.float32))

    def test_a_zero_vector_does_not_divide_by_zero(self) -> None:
        assert np.all(np.isfinite(normalise(np.zeros((1, 3), dtype=np.float32))))


class FakeEmbedding:
    def __init__(self, values: list[float] | None) -> None:
        self.values = values


class FakeEmbedResponse:
    def __init__(self, values: list[float] | None) -> None:
        self.embeddings = [FakeEmbedding(values)]


class FakeModels:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.requests: list[dict[str, Any]] = []

    def embed_content(self, **kwargs: Any) -> object:
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, *outcomes: object) -> None:
        self.models = FakeModels(list(outcomes))


class TestVertexEmbedder:
    @pytest.fixture
    def sleeps(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        recorded: list[float] = []
        monkeypatch.setattr(time, "sleep", recorded.append)
        return recorded

    def test_sends_one_text_with_task_and_size(self, sleeps: list[float]) -> None:
        client = FakeClient(FakeEmbedResponse([0.1, 0.2]))
        values = VertexEmbedder(client, "embed-model").embed("some text", "RETRIEVAL_QUERY")
        assert values == [0.1, 0.2]
        (request,) = client.models.requests
        assert (request["model"], request["contents"]) == ("embed-model", "some text")
        assert request["config"].task_type == "RETRIEVAL_QUERY"
        assert request["config"].output_dimensionality == 768

    def test_recovers_after_failures_with_backoff(self, sleeps: list[float]) -> None:
        client = FakeClient(RuntimeError("busy"), FakeEmbedResponse(None), FakeEmbedResponse([1.0]))
        assert VertexEmbedder(client, "m").embed("t", "RETRIEVAL_DOCUMENT") == [1.0]
        assert sleeps == [3, 6]

    def test_gives_up_after_the_last_attempt(self, sleeps: list[float]) -> None:
        client = FakeClient(*(RuntimeError("busy") for _ in range(ATTEMPTS)))
        with pytest.raises(EmbeddingError, match="no embedding after"):
            VertexEmbedder(client, "m").embed("t", "RETRIEVAL_DOCUMENT")
        assert len(client.models.requests) == ATTEMPTS


class TestFindPassages:
    SEGMENTS = [
        segment("duty-cited", "2.47"),
        segment("duty-aside", "2.47"),
        segment("duty-uncited"),
        segment("devotion", "12.13"),
        segment("fear"),
    ]
    PASSAGES = embedding_set(
        {
            "duty-cited": vector(duty=1.0, fear=0.1),
            "duty-aside": vector(devotion=1.0, duty=0.2),
            "duty-uncited": vector(duty=1.0),
            "devotion": vector(devotion=1.0),
            "fear": vector(fear=1.0),
        }
    )
    VERSES = embedding_set(
        {
            "2.47": vector(duty=1.0),
            "2.48": vector(duty=0.9, devotion=0.3),
            "1.29": vector(fear=1.0),
            "12.13": vector(devotion=1.0),
            "10.1": vector(duty=0.5, devotion=0.5, fear=0.5),
        }
    )

    def find(self, *refs: str, threshold: float = 0.8, **kwargs: Any) -> Any:
        return find_passages(
            [ref(r) for r in refs],
            corpus=Corpus(self.SEGMENTS, self.PASSAGES),
            verse_embeddings=self.VERSES,
            threshold=threshold,
            **kwargs,
        )

    def test_a_cited_passage_beats_a_more_similar_uncited_one(self) -> None:
        match = self.find("2.47")
        assert match.kind == "cited"
        assert [c.segment_id for c in match.candidates] == ["duty-cited", "duty-aside"]
        assert all(c.cited for c in match.candidates)

    def test_among_cited_passages_the_closest_in_meaning_comes_first(self) -> None:
        match = self.find("2.47")
        assert match.best is not None
        assert match.best.segment_id == "duty-cited"
        assert match.candidates[0].score > match.candidates[1].score

    def test_without_a_citation_the_closest_passage_above_the_threshold(self) -> None:
        match = self.find("1.29")
        assert match.kind == "similar"
        assert [c.segment_id for c in match.candidates] == ["fear"]
        assert not match.candidates[0].cited

    def test_nothing_close_enough_gives_no_passage(self) -> None:
        match = self.find("10.1")
        assert (match.kind, match.candidates, match.best) == ("none", (), None)

    def test_the_threshold_decides(self) -> None:
        assert self.find("10.1", threshold=0.5).kind == "similar"
        assert self.find("1.29", threshold=1.0001 - 1).kind == "similar"

    def test_a_lesson_of_several_verses_uses_a_citation_of_any(self) -> None:
        match = self.find("2.48", "2.47")
        assert match.kind == "cited"
        assert match.verses == (ref("2.48"), ref("2.47"))

    def test_limit_caps_the_candidates(self) -> None:
        assert len(self.find("2.47", limit=1).candidates) == 1

    def test_low_confidence_passages_are_never_offered(self) -> None:
        segments = [segment("only", "2.47", confidence="low")]
        corpus = Corpus(segments, embedding_set({"only": vector(duty=1.0)}))
        match = find_passages(
            [ref("2.47")], corpus=corpus, verse_embeddings=self.VERSES, threshold=0.1
        )
        assert match.kind == "none"

    def test_a_passage_without_an_embedding_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="no embedding"):
            Corpus(self.SEGMENTS, embedding_set({"duty-cited": vector(duty=1.0)}))

    def test_a_lesson_needs_a_verse(self) -> None:
        with pytest.raises(ValueError):
            self.find()

    def test_ties_are_broken_the_same_way_every_time(self) -> None:
        segments = [segment("b"), segment("a")]
        passages = embedding_set({"b": vector(fear=1.0), "a": vector(fear=1.0)})
        match = find_passages(
            [ref("1.29")],
            corpus=Corpus(segments, passages),
            verse_embeddings=self.VERSES,
            threshold=0.5,
        )
        assert [c.segment_id for c in match.candidates] == ["a", "b"]
