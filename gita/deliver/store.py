"""Where the learner's position and the sent lessons live.

Two kinds of object, both small JSON:

* ``state.json`` — the next lesson number and the date of the last send;
* ``lessons/<date>.json`` — what was sent that day. Created only if absent and never
  written again (M-10). These records are the truth about what was sent; the state is
  a convenience that every run reconciles against them (mvp_spec 6.3).

``ObjectStore`` is the seam. ``LocalObjectStore`` keeps objects in a folder, for tests
and local runs; ``GcsObjectStore`` keeps them in the private bucket.
"""

import logging
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from gita.files import write_atomically
from gita.models import LearnerState, LessonRecord

logger = logging.getLogger(__name__)

STATE_KEY = "state.json"
LESSONS_PREFIX = "lessons/"


class AlreadyExists(RuntimeError):
    """An object that may be written only once already exists."""


class ObjectStore(Protocol):
    def read(self, key: str) -> bytes | None: ...

    def write(self, key: str, data: bytes) -> None: ...

    def create(self, key: str, data: bytes) -> None:
        """Write only if nothing is there; raise ``AlreadyExists`` otherwise."""
        ...

    def list(self, prefix: str) -> list[str]: ...


class LocalObjectStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, key: str) -> Path:
        return self._root / key

    def read(self, key: str) -> bytes | None:
        path = self._path(key)
        return path.read_bytes() if path.exists() else None

    def write(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomically(path, data)

    def create(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as handle:
                handle.write(data)
        except FileExistsError as error:
            raise AlreadyExists(key) from error

    def list(self, prefix: str) -> list[str]:
        # A prefix is matched against the key as text, as a bucket does: "canon/canon.json"
        # names one object and "segments/" names many.
        if not self._root.exists():
            return []
        keys = (
            path.relative_to(self._root).as_posix()
            for path in self._root.rglob("*")
            if path.is_file()
        )
        return sorted(key for key in keys if key.startswith(prefix))


class GcsObjectStore:
    """Objects in a Cloud Storage bucket. The client is passed in so tests can fake it."""

    TIMEOUT_S = 60

    def __init__(self, client: Any, bucket: str, precondition_failed: type[Exception]) -> None:
        self._bucket = client.bucket(bucket)
        self._client = client
        self._bucket_name = bucket
        self._precondition_failed = precondition_failed

    def read(self, key: str) -> bytes | None:
        blob = self._bucket.blob(key)
        if not blob.exists(timeout=self.TIMEOUT_S):
            return None
        data: bytes = blob.download_as_bytes(timeout=self.TIMEOUT_S)
        return data

    def write(self, key: str, data: bytes) -> None:
        self._bucket.blob(key).upload_from_string(
            data, content_type="application/json", timeout=self.TIMEOUT_S
        )

    def create(self, key: str, data: bytes) -> None:
        try:
            # Generation 0 means "only if no object exists": the bucket enforces it.
            self._bucket.blob(key).upload_from_string(
                data,
                content_type="application/json",
                if_generation_match=0,
                timeout=self.TIMEOUT_S,
            )
        except self._precondition_failed as error:
            raise AlreadyExists(key) from error

    def list(self, prefix: str) -> list[str]:
        blobs = self._client.list_blobs(self._bucket_name, prefix=prefix, timeout=self.TIMEOUT_S)
        return sorted(blob.name for blob in blobs)


def gcs_store(bucket: str) -> GcsObjectStore:
    """The real bucket, authenticated by Application Default Credentials."""
    from google.api_core.exceptions import PreconditionFailed
    from google.cloud import storage  # type: ignore[import-untyped]

    return GcsObjectStore(storage.Client(), bucket, PreconditionFailed)


def lesson_key(day: date) -> str:
    return f"{LESSONS_PREFIX}{day.isoformat()}.json"


class LessonStore:
    """The learner's position and the lesson records, on top of an object store."""

    def __init__(self, objects: ObjectStore) -> None:
        self._objects = objects

    def read_state(self) -> LearnerState:
        data = self._objects.read(STATE_KEY)
        return LearnerState.model_validate_json(data) if data else LearnerState()

    def write_state(self, state: LearnerState) -> None:
        self._objects.write(STATE_KEY, state.model_dump_json().encode("utf-8"))

    def lesson_for(self, day: date) -> LessonRecord | None:
        data = self._objects.read(lesson_key(day))
        return LessonRecord.model_validate_json(data) if data else None

    def record_lesson(self, record: LessonRecord) -> None:
        """Save what was sent. Raises ``AlreadyExists`` rather than replace a record."""
        self._objects.create(
            lesson_key(record.lesson_date), record.model_dump_json().encode("utf-8")
        )

    def newest_lesson(self) -> LessonRecord | None:
        keys = [key for key in self._objects.list(LESSONS_PREFIX) if key.endswith(".json")]
        if not keys:
            return None
        data = self._objects.read(max(keys))
        return LessonRecord.model_validate_json(data) if data else None

    def reconciled_state(self, save: bool = True) -> LearnerState:
        """The state, repaired from the lesson records if it has fallen behind them.

        With ``save=False`` the repaired position is returned but nothing is written,
        so a dry run previews exactly the lesson a real run would send.

        If a run saved its lesson record but failed to save the state, the state still
        points at the lesson already sent. The newest record corrects it, so that lesson
        is not sent a second time (M-2).
        """
        state = self.read_state()
        newest = self.newest_lesson()
        if newest is not None and newest.lesson_no >= state.next_lesson_no:
            repaired = LearnerState(
                next_lesson_no=newest.lesson_no + 1, last_sent_date=newest.lesson_date
            )
            logger.warning(
                "state was behind the lesson records; repaired to lesson %d",
                repaired.next_lesson_no,
            )
            if save:
                self.write_state(repaired)
            return repaired
        return state


# What the daily job needs from the bucket before it can compose a lesson.
DATA_PREFIXES = ("canon/canon.json", "segments/", "embeddings/")


def sync_down(
    objects: ObjectStore, data_dir: Path, prefixes: tuple[str, ...] = DATA_PREFIXES
) -> int:
    """Copy the canon, transcripts and embeddings from the store into ``data_dir``.

    Files already present are left alone. Returns how many were downloaded.
    """
    downloaded = 0
    for prefix in prefixes:
        for key in objects.list(prefix):
            target = data_dir / key
            if target.exists():
                continue
            data = objects.read(key)
            if data is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            write_atomically(target, data)
            downloaded += 1
    return downloaded
