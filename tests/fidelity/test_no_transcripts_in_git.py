"""M-13: no transcript text exists anywhere in the git repository.

The teacher's transcripts and translations are his content. They live in a private
bucket and in the git-ignored ``data/`` folder. Git history is permanent and this
repository is public, so nothing of his may ever be tracked.

This file is a fidelity test (docs/mvp_spec.md section 9.4): strengthen it freely,
weaken it only by the owner's decision.
"""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# File kinds that hold transcript segments or their embeddings.
FORBIDDEN_SUFFIXES = (".jsonl", ".npy", ".npz", ".parquet")


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    return result.stdout


def tracked_files() -> list[str]:
    # -z gives raw NUL-separated paths. Without it git wraps non-ASCII names
    # (a Telugu filename, say) in quotes and escapes them, hiding them from the checks.
    return [path for path in git("ls-files", "-z").split("\0") if path]


def under_data(paths: list[str]) -> list[str]:
    return [path for path in paths if path.startswith("data/")]


def segment_or_embedding_files(paths: list[str]) -> list[str]:
    return [path for path in paths if path.lower().endswith(FORBIDDEN_SUFFIXES)]


def test_nothing_under_data_is_tracked() -> None:
    assert under_data(tracked_files()) == []


def test_no_segment_or_embedding_files_are_tracked() -> None:
    assert segment_or_embedding_files(tracked_files()) == []


def test_checks_catch_non_ascii_and_uppercase_names() -> None:
    paths = ["data/తెలుగు.jsonl", "packs/గీత.JSONL", "notes/embeddings.NPY", "gita/models.py"]
    assert under_data(paths) == ["data/తెలుగు.jsonl"]
    assert segment_or_embedding_files(paths) == [
        "data/తెలుగు.jsonl",
        "packs/గీత.JSONL",
        "notes/embeddings.NPY",
    ]


def test_tracked_file_listing_is_not_quoted() -> None:
    assert all(not path.startswith('"') for path in tracked_files())


def test_data_folder_is_ignored_by_git() -> None:
    for probe in ("data/segments/probe.jsonl", "data/segments/తెలుగు.jsonl"):
        result = subprocess.run(
            ["git", "check-ignore", "--quiet", probe], cwd=REPO_ROOT, check=False
        )
        assert result.returncode == 0, "data/ must be git-ignored"
