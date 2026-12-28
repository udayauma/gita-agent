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
    """Unit vectors for a set of items, in a fixed order, with the IDs they belong to.

    ``model_id`` and ``task`` say what produced the vectors. Vectors from different
    models or tasks are not comparable, so a cache made by one is never reused by another.
    """

    def __init__(
        self,
        ids: Sequence[str],
        hashes: Sequence[str],
        vectors: Matrix,
        *,
        model_id: str = "",
        task: str = "",
    ) -> None:
        if not (len(ids) == len(hashes) == vectors.shape[0]):
            raise ValueError("ids, hashes and vectors must be the same length")
        self.ids = list(ids)
        self.hashes = list(hashes)
        self.vectors = vectors
        self.model_id = model_id
        self.task = task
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
        return EmbeddingSet(
            self.ids,
            self.hashes,
            normalise(shifted.astype(np.float32)),
            model_id=self.model_id,
            task=self.task,
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "model_id": self.model_id,
            "task": self.task,
            "dimensions": int(self.vectors.shape[1]),
            "ids": self.ids,
            "hashes": self.hashes,
            "vectors": [[round(float(x), 6) for x in row] for row in self.vectors],
        }
        write_atomically(path, json.dumps(payload).encode("utf-8"))

    @classmethod
    def load(cls, path: Path) -> "EmbeddingSet":
        payload = json.loads(path.read_text(encoding="utf-8"))
        # The width is stored so that an empty set still has a shape.
        dimensions = int(payload.get("dimensions", DIMENSIONS))
        vectors = np.array(payload["vectors"], dtype=np.float32).reshape(
            len(payload["ids"]), dimensions
        )
        return cls(
            payload["ids"],
            payload["hashes"],
            vectors,
            model_id=str(payload.get("model_id", "")),
            task=str(payload.get("task", "")),
        )


def _key(item_id: str, text: str) -> str:
    return f"{item_id}\x00{text_hash(text)}"


def build_embeddings(
    items: Sequence[tuple[str, str]],
    *,
    task: Task,
    model_id: str,
    embedder: Embedder,
    cache_path: Path,
    parallel: int = 1,
) -> tuple[EmbeddingSet, int]:
    """Embed ``(id, text)`` items, reusing the cache. Returns the set and how many were new.

    The result holds exactly the given items in the given order; cached entries for
    items no longer present are dropped. A cache made by a different model or task is
    ignored and rebuilt. If some requests fail, every vector that did arrive is saved
    before the error is raised, so a retry pays only for what is still missing.
    """
    cached = EmbeddingSet.load(cache_path) if cache_path.exists() else None
    if cached is not None and (cached.model_id, cached.task) != (model_id, task):
        logger.info("embedding cache was made by a different model or task; rebuilding")
        cached = None
    known: dict[str, Matrix] = {}
    if cached is not None:
        for item_id, digest in zip(cached.ids, cached.hashes, strict=True):
            known[f"{item_id}\x00{digest}"] = cached.vector(item_id)

    keys = [_key(item_id, text) for item_id, text in items]
    todo = [(key, text) for key, (_, text) in zip(keys, items, strict=True) if key not in known]

    def attempt(pair: tuple[str, str]) -> tuple[str, list[float] | None]:
        try:
            return pair[0], embedder.embed(pair[1], task)
        except Exception:  # collected below so that finished work is kept
            logger.warning("an item could not be embedded")
            return pair[0], None

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        outcomes = list(pool.map(attempt, todo))
    failed = 0
    for key, values in outcomes:
        if values is None:
            failed += 1
        else:
            known[key] = normalise(np.array([values], dtype=np.float32))[0]

    have = [(item_id, key) for (item_id, _), key in zip(items, keys, strict=True) if key in known]
    width = next(iter(known.values())).shape[0] if known else DIMENSIONS
    vectors: Matrix = (
        np.stack([known[key] for _, key in have]).astype(np.float32)
        if have
        else np.zeros((0, width), dtype=np.float32)
    )
    result = EmbeddingSet(
        [item_id for item_id, _ in have],
        [key.split("\x00")[1] for _, key in have],
        vectors,
        model_id=model_id,
        task=task,
    )
    unchanged = cached is not None and not todo and cached.ids == result.ids
    if not unchanged:
        result.save(cache_path)
    if failed:
        raise EmbeddingError(
            f"{failed} of {len(todo)} items could not be embedded; "
            f"the {len(todo) - failed} that succeeded are saved, so run again to finish"
        )
    return result, len(todo)
