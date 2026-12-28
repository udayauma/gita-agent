"""The canon: the verses of the Bhagavad Gita, loaded once from a pinned public dataset.

Everything a lesson shows of a verse is copied from here and never generated (M-5).
Rules are in docs/content_spec.md section 2.
"""

from gita.canon.chapters import CHAPTERS, Chapter
from gita.canon.loader import CanonError, CanonSnapshot, build_snapshot, read_snapshot
from gita.canon.source import CANON_COMMIT, SOURCE_FILES, fetch_source

__all__ = [
    "CANON_COMMIT",
    "CHAPTERS",
    "SOURCE_FILES",
    "CanonError",
    "CanonSnapshot",
    "Chapter",
    "build_snapshot",
    "fetch_source",
    "read_snapshot",
]
