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
    return [line for line in git("ls-files").splitlines() if line]


def test_nothing_under_data_is_tracked() -> None:
    offenders = [path for path in tracked_files() if path.startswith("data/")]
    assert offenders == []


def test_no_segment_or_embedding_files_are_tracked() -> None:
    offenders = [path for path in tracked_files() if path.endswith(FORBIDDEN_SUFFIXES)]
    assert offenders == []


def test_data_folder_is_ignored_by_git() -> None:
    probe = "data/segments/probe.jsonl"
    result = subprocess.run(["git", "check-ignore", "--quiet", probe], cwd=REPO_ROOT, check=False)
    assert result.returncode == 0, "data/ must be git-ignored"
