from pathlib import Path

import pytest

from gita import __version__
from gita.canon import build_snapshot
from gita.canon.loader import write_snapshot
from gita.cli import main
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
