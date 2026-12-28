"""Where the canon comes from: four files of ``gita/gita`` at one pinned commit.

Each file is checked against a recorded SHA-256 after download, so the canon cannot
change underneath us. Moving the pin is a deliberate change to this file.

``data/translation.json`` is deliberately absent: it was machine-rewritten in 2023 and
is never loaded (docs/content_spec.md section 2.4).
"""

import hashlib
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)

CANON_REPO = "gita/gita"
CANON_COMMIT = "c6fce39595445768876ddbb8d1268a9c935e1d2b"

# Local file name -> (path in the repository, expected SHA-256).
SOURCE_FILES: dict[str, tuple[str, str]] = {
    "verse.json": (
        "data/verse.json",
        "bb599e666e552bd65080f1f8da6d488f067237f64091ab265978861cf3fadec7",
    ),
    "chapters.json": (
        "data/chapters.json",
        "d435d980cef34fcb5529b2fa4c3e3ff617df44080094d22481b884299cc14dc9",
    ),
    "authors.json": (
        "data/authors.json",
        "a900b3dde9e8c49d838786e2f3aa8bb8c8973f188a045f85b945e73b5648d957",
    ),
    "translation_old.json": (
        "archive/translation_old.json",
        "5851dd393e0a45cfa4b1aed11402221092abc9ddcdf4b9ab54998366f67da8ff",
    ),
}

TIMEOUT_S = 60
ATTEMPTS = 3

Download = Callable[[str], bytes]


class SourceError(RuntimeError):
    """The canon source could not be fetched, or is not the pinned content."""


def source_url(repo_path: str) -> str:
    return f"https://raw.githubusercontent.com/{CANON_REPO}/{CANON_COMMIT}/{repo_path}"


def _download(url: str) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:  # noqa: S310
                data: bytes = response.read()
                return data
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            logger.warning("canon download attempt %d of %d failed", attempt, ATTEMPTS)
            if attempt < ATTEMPTS:
                time.sleep(2**attempt)
    raise SourceError(f"could not download {url}") from last_error


def verify(name: str, data: bytes) -> None:
    expected = SOURCE_FILES[name][1]
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise SourceError(
            f"{name} does not match the pinned canon (sha256 {actual}, expected {expected})"
        )


def write_atomically(path: Path, data: bytes) -> None:
    """Write beside the destination, then swap in, so a reader never sees half a file."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def fetch_source(dest: Path, download: Download = _download) -> None:
    """Download the pinned files into ``dest``, skipping any already present and correct.

    A file left behind that does not match the pin (a partial download, a hand edit) is
    replaced by a fresh download rather than blocking every later build.
    """
    dest.mkdir(parents=True, exist_ok=True)
    for name, (repo_path, expected) in SOURCE_FILES.items():
        target = dest / name
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() == expected:
                continue
            logger.warning("canon file %s does not match the pin; fetching it again", name)
        data = download(source_url(repo_path))
        verify(name, data)
        write_atomically(target, data)
        logger.info("fetched canon file %s (%d bytes)", name, len(data))
