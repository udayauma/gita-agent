"""Choose the teacher's passage for a lesson.

A passage he explicitly ties to the verse always beats one that merely sounds
similar. Among cited passages the one closest in meaning to the verse comes first,
because he often names a verse in passing while talking about something else.
Low-confidence passages are never offered (M-7).

Similarity is measured on centred embeddings (``EmbeddingSet.centred``); pass centred
sets for both passages and verses. The threshold is a pack setting tuned on the
owner's reading of real matches, not a constant of the method.
"""

from collections.abc import Sequence
from typing import Literal

import numpy as np
from pydantic import Field

from gita.models import Record, Segment, VerseRef
from gita.retrieval.embed import EmbeddingSet, Matrix

MatchKind = Literal["cited", "similar", "none"]


class Candidate(Record):
    segment_id: str
    score: float
    cited: bool


class Match(Record):
    """What retrieval found for a lesson, with the evidence kept for ``gita explain``."""

    kind: MatchKind
    verses: tuple[VerseRef, ...]
    candidates: tuple[Candidate, ...] = ()
    threshold: float = Field(ge=-1.0, le=1.0)

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


class Corpus:
    """Every usable passage, the verses each one cites, and their embeddings."""

    def __init__(self, segments: Sequence[Segment], embeddings: EmbeddingSet) -> None:
        self.segments = {s.segment_id: s for s in segments if s.usable_in_lessons}
        missing = [segment_id for segment_id in self.segments if segment_id not in embeddings]
        if missing:
            raise ValueError(f"{len(missing)} passages have no embedding, e.g. {missing[0]}")
        self.ids = list(self.segments)
        self.vectors: Matrix = (
            np.stack([embeddings.vector(i) for i in self.ids])
            if self.ids
            else np.zeros((0, embeddings.vectors.shape[1]), dtype=np.float32)
        )
        self.by_verse: dict[VerseRef, list[str]] = {}
        for segment in self.segments.values():
            for ref in segment.verse_refs:
                self.by_verse.setdefault(ref, []).append(segment.segment_id)

    def __len__(self) -> int:
        return len(self.ids)


def find_passages(
    verses: Sequence[VerseRef],
    *,
    corpus: Corpus,
    verse_embeddings: EmbeddingSet,
    threshold: float,
    limit: int = 3,
) -> Match:
    """The best passages for a lesson covering ``verses``, most relevant first."""
    refs = tuple(verses)
    if not refs:
        raise ValueError("a lesson covers at least one verse")
    if len(corpus) == 0:
        return Match(kind="none", verses=refs, threshold=threshold)

    query = np.stack([verse_embeddings.vector(str(ref)) for ref in refs])
    # A passage's score for a multi-verse lesson is its best score against any verse.
    scores = (corpus.vectors @ query.T).max(axis=1)
    cited_ids = {segment_id for ref in refs for segment_id in corpus.by_verse.get(ref, [])}

    def ranked(indices: list[int]) -> tuple[Candidate, ...]:
        ordered = sorted(indices, key=lambda i: (-float(scores[i]), corpus.ids[i]))
        return tuple(
            Candidate(
                segment_id=corpus.ids[i],
                score=round(float(scores[i]), 4),
                cited=corpus.ids[i] in cited_ids,
            )
            for i in ordered[:limit]
        )

    cited = [i for i, segment_id in enumerate(corpus.ids) if segment_id in cited_ids]
    if cited:
        return Match(kind="cited", verses=refs, candidates=ranked(cited), threshold=threshold)
    similar = [i for i in range(len(corpus.ids)) if scores[i] >= threshold]
    if similar:
        return Match(kind="similar", verses=refs, candidates=ranked(similar), threshold=threshold)
    return Match(kind="none", verses=refs, threshold=threshold)


def related_verse(
    segment_ids: Sequence[str],
    *,
    corpus: Corpus,
    verse_embeddings: EmbeddingSet,
    threshold: float,
) -> tuple[VerseRef, float] | None:
    """The one verse closest in meaning to a stretch of the talk, if close enough.

    Used only when he names no verse there. The result is a suggestion by the system
    and must be labelled as such wherever it is shown (M-14). Pass centred embeddings.
    """
    known = [segment_id for segment_id in segment_ids if segment_id in corpus.segments]
    if not known or len(verse_embeddings) == 0:
        return None
    rows = [corpus.ids.index(segment_id) for segment_id in known]
    stretch = corpus.vectors[rows].mean(axis=0)
    norm = float(np.linalg.norm(stretch))
    if norm == 0.0:
        return None
    scores = verse_embeddings.vectors @ (stretch / norm)
    best = int(np.argmax(scores))
    score = float(scores[best])
    if score < threshold:
        return None
    return VerseRef.parse(verse_embeddings.ids[best]), round(score, 4)
