"""Embeddings for passages and verses, built once and cached on disk.

``Embedder`` is the seam: unit tests use a fake, and only ``VertexEmbedder`` touches
the network. The cache is keyed by an item's ID and a hash of its text, so a rerun
embeds only what is new or changed and pays for nothing else.
"""

import hashlib
import json
import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from google.genai import types
from numpy.typing import NDArray

from gita.files import write_atomically

logger = logging.getLogger(__name__)

Task = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]
Matrix = NDArray[np.float32]

DIMENSIONS = 768
ATTEMPTS = 4
RETRY_WAIT_S = 3


class EmbeddingError(RuntimeError):
    """The embedding model could not be reached after every attempt."""


class Embedder(Protocol):
    def embed(self, text: str, task: Task) -> list[float]: ...


class VertexEmbedder:
    """An embedding model on Vertex AI. The client is passed in so tests can fake it.

    The model returns one vector per request, so each text is its own call.
    """

    def __init__(self, client: Any, model_id: str) -> None:
        self._client = client
        self._model_id = model_id

    def embed(self, text: str, task: Task) -> list[float]:
        last_error: Exception | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = self._client.models.embed_content(
                    model=self._model_id,
                    contents=text,
                    config=types.EmbedContentConfig(
                        task_type=task, output_dimensionality=DIMENSIONS
                    ),
                )
                values = response.embeddings[0].values
                if not values:
                    raise EmbeddingError("the model returned no vector")
                return list(values)
            except Exception as error:  # any SDK failure is retried, then reported
                last_error = error
                logger.warning(
                    "embedding attempt %d of %d failed (%s)",
                    attempt,
                    ATTEMPTS,
                    type(error).__name__,
                )
                if attempt < ATTEMPTS:
                    time.sleep(RETRY_WAIT_S * attempt)
        raise EmbeddingError(f"no embedding after {ATTEMPTS} attempts") from last_error


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalise(rows: Matrix) -> Matrix:
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    unit: Matrix = (rows / norms).astype(np.float32)
    return unit


class EmbeddingSet:
    """Unit vectors for a set of items, in a fixed order, with the IDs they belong to."""

    def __init__(self, ids: Sequence[str], hashes: Sequence[str], vectors: Matrix) -> None:
        if not (len(ids) == len(hashes) == vectors.shape[0]):
            raise ValueError("ids, hashes and vectors must be the same length")
        self.ids = list(ids)
        self.hashes = list(hashes)
        self.vectors = vectors
        self._row = {item_id: row for row, item_id in enumerate(self.ids)}

    def __len__(self) -> int:
        return len(self.ids)

    def __contains__(self, item_id: str) -> bool:
        return item_id in self._row

    def vector(self, item_id: str) -> Matrix:
        row: Matrix = self.vectors[self._row[item_id]]
        return row

    def centred(self) -> "EmbeddingSet":
        """The same items with the set's average direction removed.

        Every passage of a discourse on the Gita, and every verse of it, points in
        roughly the same direction, so raw similarity between any verse and any
        passage is high and tells little. Removing what they all share leaves what
        distinguishes them. Measured on the real corpus, this moved the passage he
        actually cites into the top five for 41 of 46 cited verses, from 36.
        """
        if len(self) == 0:
            return self
        shifted = self.vectors - self.vectors.mean(axis=0, keepdims=True)
        return EmbeddingSet(self.ids, self.hashes, normalise(shifted.astype(np.float32)))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ids": self.ids,
            "hashes": self.hashes,
            "vectors": [[round(float(x), 6) for x in row] for row in self.vectors],
        }
        write_atomically(path, json.dumps(payload).encode("utf-8"))

    @classmethod
    def load(cls, path: Path) -> "EmbeddingSet":
        payload = json.loads(path.read_text(encoding="utf-8"))
        vectors = np.array(payload["vectors"], dtype=np.float32).reshape(len(payload["ids"]), -1)
        return cls(payload["ids"], payload["hashes"], vectors)


def build_embeddings(
    items: Sequence[tuple[str, str]],
    *,
    task: Task,
    embedder: Embedder,
    cache_path: Path,
    parallel: int = 1,
) -> tuple[EmbeddingSet, int]:
    """Embed ``(id, text)`` items, reusing the cache. Returns the set and how many were new.

    The result holds exactly the given items in the given order; cached entries for
    items no longer present are dropped.
    """
    cached = EmbeddingSet.load(cache_path) if cache_path.exists() else None
    reusable: dict[str, Matrix] = {}
    if cached is not None:
        for item_id, digest in zip(cached.ids, cached.hashes, strict=True):
            reusable[f"{item_id}\x00{digest}"] = cached.vector(item_id)

    keys = [f"{item_id}\x00{text_hash(text)}" for item_id, text in items]
    todo = [(key, text) for key, (_, text) in zip(keys, items, strict=True) if key not in reusable]

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        fresh = list(pool.map(lambda pair: embedder.embed(pair[1], task), todo))
    for (key, _), values in zip(todo, fresh, strict=True):
        reusable[key] = normalise(np.array([values], dtype=np.float32))[0]

    if items:
        vectors: Matrix = np.stack([reusable[key] for key in keys]).astype(np.float32)
    else:
        vectors = np.zeros((0, DIMENSIONS), dtype=np.float32)
    result = EmbeddingSet(
        [item_id for item_id, _ in items], [key.split("\x00")[1] for key in keys], vectors
    )
    if todo or cached is None or cached.ids != result.ids:
        result.save(cache_path)
    return result, len(todo)
