import json
from pathlib import Path
from typing import Any

import pytest

from gita import __version__
from gita.canon import build_snapshot
from gita.canon.loader import write_snapshot
from gita.cli import build_parser, main
from gita.cli import deliver as deliver_cli
from gita.cli import evals as evals_cli
from gita.cli import ingest as ingest_cli
from gita.cli import lesson as lesson_cli
from gita.cli import models as models_cli
from gita.cli import retrieval as retrieval_cli
from gita.cli import sequence as sequence_cli
from gita.cli import setup as setup_cli
from gita.deliver.store import LocalObjectStore, sync_down
from gita.ingest.pipeline import read_manifest, write_segments
from gita.models import Segment, VerseRef
from gita.retrieval.embed import EmbeddingSet
from tests.support.canon_source import TRANSLATOR, write_source

# A stand-in only takes effect in the module that looks the name up, so each one is put
# in every command module that uses it.
VERTEX_CLIENT_USERS = (ingest_cli, retrieval_cli, lesson_cli, sequence_cli, setup_cli, evals_cli)
GENERATOR_USERS = (lesson_cli, sequence_cli, setup_cli, evals_cli)
MAILER_USERS = (deliver_cli, setup_cli)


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


PACK_DIR = Path(__file__).resolve().parents[2] / "packs" / "chaganti-gita-telugu"
FIRST_VIDEO = json.loads((PACK_DIR / "manifest.json").read_text())["videos"][0]["video_id"]


def invented_segment(number: int, *refs: str) -> Segment:
    return Segment.model_validate(
        {
            "segment_id": f"{FIRST_VIDEO}:w{number:03d}:{number * 120:05d}",
            "source_id": "gita",
            "video_id": FIRST_VIDEO,
            "start_s": number * 120,
            "end_s": number * 120 + 130,
            "telugu": "(invented telugu)",
            "english": f"(invented passage {number}) " + "word " * number,
            "verse_refs": [VerseRef.parse(r) for r in refs],
            "confidence": "high",
            "model_id": "test-model",
            "prompt_version": "transcribe_v2",
            "transcript_version": "test",
        }
    )


class FakeEmbedder:
    calls = 0

    def __init__(self, client: Any, model_id: str) -> None:
        self.model_id = model_id

    def embed(self, text: str, task: str) -> list[float]:
        type(self).calls += 1
        return [float(len(text) % 7 + 1), float(len(text) % 3), 1.0]


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder with an invented canon and two invented passages; no network."""
    snapshot = build_snapshot(write_source(tmp_path / "src"), translator=TRANSLATOR)
    write_snapshot(snapshot, tmp_path / "canon" / "canon.json")
    write_segments(
        [invented_segment(1, "2.47"), invented_segment(2)],
        tmp_path / "segments" / f"{FIRST_VIDEO}.jsonl",
    )
    for module in VERTEX_CLIENT_USERS:
        monkeypatch.setattr(module, "vertex_client", lambda project, **kwargs: object())
    monkeypatch.setattr(retrieval_cli, "VertexEmbedder", FakeEmbedder)
    FakeEmbedder.calls = 0
    return tmp_path


def test_embed_needs_a_project(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    assert main(["--data-dir", str(workspace), "embed"]) == 2
    assert "set --project or GCP_PROJECT_ID" in capsys.readouterr().out
    assert FakeEmbedder.calls == 0


def test_embed_builds_both_caches_and_a_rerun_embeds_nothing(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-dir", str(workspace), "embed", "--project", "p"]) == 0
    out = capsys.readouterr().out
    assert "2 passages (2 new)" in out
    assert "701 verses (701 new)" in out
    passages = EmbeddingSet.load(workspace / "embeddings" / "passages.json")
    assert (len(passages), passages.task) == (2, "RETRIEVAL_DOCUMENT")
    assert EmbeddingSet.load(workspace / "embeddings" / "verses.json").task == "RETRIEVAL_QUERY"

    before = FakeEmbedder.calls
    assert main(["--data-dir", str(workspace), "embed", "--project", "p"]) == 0
    assert FakeEmbedder.calls == before
    assert "2 passages (0 new)" in capsys.readouterr().out


def test_embed_reads_the_project_from_the_environment(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GCP_PROJECT_ID", "from-env")
    assert main(["--data-dir", str(workspace), "embed"]) == 0


def test_match_prefers_the_passage_that_cites_the_verse(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--data-dir", str(workspace), "embed", "--project", "p"])
    capsys.readouterr()
    assert main(["--data-dir", str(workspace), "match", "2.47"]) == 0
    out = capsys.readouterr().out
    assert "match: 2.47: cited" in out
    assert "cites the verse" in out
    assert f"watch?v={FIRST_VIDEO}&t=120s" in out


class FakeGenerator:
    calls = 0
    judge_verdict = "supported"

    def __init__(self, client: Any, model_id: str) -> None:
        self.model_id = model_id

    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        type(self).calls += 1
        if "verdicts" in schema["properties"]:
            count = prompt.split("CONDENSATION:")[-1].count("\n[")
            verdict = type(self).judge_verdict
            return {
                "verdicts": [
                    {"number": n, "verdict": verdict, "note": "invented note"}
                    for n in range(1, count + 1)
                ]
            }
        if schema["properties"].get("verdict", {}).get("enum") == ["accurate", "inaccurate"]:
            return {"verdict": "accurate", "note": ""}
        if "asks_about" in schema["properties"]:
            return {"asks_about": "what she notices", "verdict": "clear", "note": ""}
        if "lessons" in schema["properties"]:
            return {"lessons": [{"first": 1, "last": 2, "skip": False, "note": "invented note"}]}
        if "paraphrase" in schema["properties"]:
            return {"paraphrase": "He says an invented thing. " * 25, "usable": True}
        return {
            "about": "He tells an invented story about work.",
            "what_it_means": "The verse says an invented thing. He adds a point.",
            "thought": "He says an invented thing about work.",
            "question": "What do you notice?",
        }


@pytest.fixture
def preview_workspace(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    main(["--data-dir", str(workspace), "embed", "--project", "p"])
    for module in GENERATOR_USERS:
        monkeypatch.setattr(module, "VertexGenerator", FakeGenerator)
    FakeGenerator.calls = 0
    return workspace


def files_under(folder: Path) -> set[Path]:
    return {path for path in folder.rglob("*") if path.is_file()}


def test_lesson_preview_prints_a_lesson_and_writes_nothing(
    preview_workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    before = files_under(preview_workspace)
    assert (
        main(["--data-dir", str(preview_workspace), "lesson", "preview", "2.47", "--project", "p"])
        == 0
    )
    out = capsys.readouterr().out
    assert "Where we are" in out
    assert "Invented translation of 2.47" in out
    assert "From Chaganti garu" in out
    assert "He says an invented thing." in out
    assert f"watch?v={FIRST_VIDEO}&t=120s" in out
    assert files_under(preview_workspace) == before


def test_lesson_preview_needs_a_project(
    preview_workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    assert main(["--data-dir", str(preview_workspace), "lesson", "preview", "2.47"]) == 2
    assert "set --project or GCP_PROJECT_ID" in capsys.readouterr().out
    assert FakeGenerator.calls == 0


@pytest.mark.parametrize("refs", [["2.47", "3.1"], ["2.48", "2.47"], ["nonsense"]])
def test_lesson_preview_refuses_bad_verse_groups_before_any_model_call(
    preview_workspace: Path, capsys: pytest.CaptureFixture[str], refs: list[str]
) -> None:
    capsys.readouterr()
    args = ["--data-dir", str(preview_workspace), "lesson", "preview", *refs, "--project", "p"]
    assert main(args) == 2
    assert "consecutive verses of one chapter" in capsys.readouterr().out
    assert FakeGenerator.calls == 0


def test_lesson_preview_of_consecutive_verses(
    preview_workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    args = [
        "--data-dir",
        str(preview_workspace),
        "lesson",
        "preview",
        "2.47",
        "2.48",
        "--project",
        "p",
    ]
    assert main(args) == 0
    assert "Verses 47 to 48 of 72." in capsys.readouterr().out


@pytest.fixture
def talk_workspace(preview_workspace: Path, tmp_path: Path) -> tuple[Path, Path]:
    """The preview workspace plus a writable copy of the pack, so nothing real is touched."""
    pack = tmp_path / "pack"
    (pack / "prompts").mkdir(parents=True)
    (pack / "manifest.json").write_text((PACK_DIR / "manifest.json").read_text())
    for name in (
        "welcome.txt",
        "reviewer_note.txt",
        "reviewer_banner.txt",
        "reviewer_reminder.txt",
    ):
        (pack / name).write_text((PACK_DIR / name).read_text(encoding="utf-8"))
    for prompt in (PACK_DIR / "prompts").glob("*.txt"):
        (pack / "prompts" / prompt.name).write_text(prompt.read_text(encoding="utf-8"))
    return preview_workspace, pack


def run_cli(workspace: Path, pack: Path, *args: str) -> int:
    return main(["--data-dir", str(workspace), *args, "--pack-dir", str(pack), "--project", "p"])


def test_sequence_draft_writes_ids_and_notes_only_and_reuses_its_work(
    talk_workspace: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack = talk_workspace
    capsys.readouterr()
    assert run_cli(workspace, pack, "sequence", "draft") == 0
    assert "1 lessons from 1 talks (1 drafted)" in capsys.readouterr().out
    written = (pack / "talk_sequence.json").read_text(encoding="utf-8")
    assert "invented note" in written
    assert "invented passage" not in written and "invented telugu" not in written

    before = FakeGenerator.calls
    assert run_cli(workspace, pack, "sequence", "draft") == 0
    assert FakeGenerator.calls == before
    assert "(0 drafted)" in capsys.readouterr().out


def test_sequence_draft_needs_a_project(
    talk_workspace: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack = talk_workspace
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    args = ["--data-dir", str(workspace), "sequence", "draft", "--pack-dir", str(pack)]
    assert main(args) == 2
    assert "set --project or GCP_PROJECT_ID" in capsys.readouterr().out


def test_lesson_talk_prints_his_passage_then_the_verse_and_writes_nothing(
    talk_workspace: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack = talk_workspace
    run_cli(workspace, pack, "sequence", "draft")
    capsys.readouterr()
    before = files_under(workspace) | files_under(pack)
    assert run_cli(workspace, pack, "lesson", "talk", "1") == 0
    out = capsys.readouterr().out
    assert "Lesson 1 of 1." in out
    assert out.index("From Chaganti garu") < out.index("The verse he refers to")
    assert "Bhagavad Gita 2.47" in out
    assert files_under(workspace) | files_under(pack) == before


def test_lesson_talk_refuses_a_number_outside_the_sequence(
    talk_workspace: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack = talk_workspace
    run_cli(workspace, pack, "sequence", "draft")
    capsys.readouterr()
    before = FakeGenerator.calls
    assert run_cli(workspace, pack, "lesson", "talk", "5") == 2
    assert "lesson numbers run from 1 to 1" in capsys.readouterr().out
    assert FakeGenerator.calls == before


def test_lesson_talk_refuses_a_lesson_whose_clips_are_not_all_stored(
    talk_workspace: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack = talk_workspace
    run_cli(workspace, pack, "sequence", "draft")
    # The talk's conclusion goes missing, as it would after a partial ingestion.
    write_segments([invented_segment(1, "2.47")], workspace / "segments" / f"{FIRST_VIDEO}.jsonl")
    main(["--data-dir", str(workspace), "embed", "--project", "p"])
    capsys.readouterr()
    before = FakeGenerator.calls
    assert run_cli(workspace, pack, "lesson", "talk", "1") == 2
    out = capsys.readouterr().out
    assert "lesson 1: 1 of its clips are not transcribed yet" in out
    assert "From Chaganti garu" not in out
    assert FakeGenerator.calls == before


class SentMail:
    messages: list[dict[str, Any]] = []

    def __init__(self, *, sender: str, recipient: str, password: str) -> None:
        self.sender, self.recipient = sender, recipient

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        type(self).messages.append(
            {"to": self.recipient, "subject": subject, "text": text, "html": html}
        )
        return "<id@test>"


class NoNewMail:
    """Stands in for the mailbox so that no test signs in to a real one."""

    waiting: list[Any] = []
    marked: list[str] = []

    def __init__(self, *, address: str, password: str) -> None:
        self.address = address

    def unread(self) -> list[Any]:
        return [m for m in type(self).waiting if m.uid not in type(self).marked]

    def text(self, uid: str) -> str:
        return "He says more."

    def mark_read(self, uid: str) -> None:
        type(self).marked.append(uid)

    def close(self) -> None:
        pass


@pytest.fixture
def deliver_workspace(
    talk_workspace: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path, Path]:
    workspace, pack = talk_workspace
    run_cli(workspace, pack, "sequence", "draft")
    for module in MAILER_USERS:
        monkeypatch.setattr(module, "SmtpMailer", SentMail)
    monkeypatch.setattr(deliver_cli, "ImapInbox", NoNewMail)
    SentMail.messages = []
    NoNewMail.waiting = []
    NoNewMail.marked = []
    for name, value in {
        "GITA_LEARNER_EMAIL": "learner@example.com",
        "GITA_SENDER_EMAIL": "sender@example.com",
        "GITA_SMTP_PASSWORD": "app-password",
        "GITA_TIMEZONE": "America/New_York",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("GITA_BUCKET", raising=False)
    return workspace, pack, tmp_path / "store"


def deliver(workspace: Path, pack: Path, store: Path, *extra: str) -> int:
    return run_cli(workspace, pack, "deliver", "--store-dir", str(store), *extra)


def test_deliver_sends_once_records_and_advances(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    assert "2026-12-29: sent, lesson 1" in capsys.readouterr().out
    (message,) = SentMail.messages
    assert message["to"] == "learner@example.com"
    assert message["subject"] == "Gita lesson 1"
    assert "From Chaganti garu" in message["text"]
    assert "<h2" in message["html"]
    assert (store / "lessons" / "2026-12-29.json").exists()
    assert '"next_lesson_no":2' in (store / "state.json").read_text()

    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    assert "already_sent" in capsys.readouterr().out
    assert len(SentMail.messages) == 1


def test_deliver_welcome_is_sent_once_and_touches_no_lesson(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--welcome", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "welcome: dry_run" in out and "Subject: Welcome to Gita Sadhana" in out
    assert SentMail.messages == []

    assert deliver(workspace, pack, store, "--welcome", "--date", "2026-12-29") == 0
    assert "welcome: sent" in capsys.readouterr().out
    [message] = SentMail.messages
    assert message["subject"] == "Welcome to Gita Sadhana"
    assert "Shravanam (Listening)" in message["text"]
    assert "{" not in message["text"]
    assert not (store / "state.json").exists()
    assert not (store / "lessons").exists()

    assert deliver(workspace, pack, store, "--welcome") == 0
    assert "welcome: already_sent" in capsys.readouterr().out
    assert len(SentMail.messages) == 1


def test_deliver_resend_sends_a_lesson_again_and_changes_nothing(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    state = (store / "state.json").read_text()
    record = (store / "lessons" / "2026-12-29.json").read_text()
    capsys.readouterr()

    assert deliver(workspace, pack, store, "--resend", "1", "--dry-run") == 0
    assert "Subject: Gita lesson 1 (sent again)" in capsys.readouterr().out
    assert len(SentMail.messages) == 1

    assert deliver(workspace, pack, store, "--resend", "1", "--date", "2026-12-29") == 0
    assert "lesson 1 sent again" in capsys.readouterr().out
    assert [m["subject"] for m in SentMail.messages] == [
        "Gita lesson 1",
        "Gita lesson 1 (sent again)",
    ]
    # The first send's record and the position are exactly as they were.
    assert (store / "state.json").read_text() == state
    assert (store / "lessons" / "2026-12-29.json").read_text() == record
    assert sorted(p.name for p in (store / "lessons").iterdir()) == ["2026-12-29.json"]

    assert deliver(workspace, pack, store, "--resend", "99") == 1
    assert "there is no lesson 99" in capsys.readouterr().out


def test_deliver_resend_of_a_stretch_with_no_teaching_sends_nothing(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    monkeypatch.setattr(setup_cli.TalkSetup, "compose", lambda self, number, day: None)
    assert deliver(workspace, pack, store, "--resend", "1") == 0
    assert "holds no teaching" in capsys.readouterr().out
    assert SentMail.messages == []
    assert not store.exists()


@pytest.mark.parametrize("stage", ["compose", "send"])
def test_deliver_resend_that_fails_reports_it_and_saves_nothing(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stage: str,
) -> None:
    workspace, pack, store = deliver_workspace

    def fail(*args: object, **kwargs: object) -> str:
        raise RuntimeError("it broke")

    if stage == "compose":
        monkeypatch.setattr(setup_cli.TalkSetup, "compose", fail)
    else:
        monkeypatch.setattr(SentMail, "send", fail)
    assert deliver(workspace, pack, store, "--resend", "1") == 1
    assert "sending lesson 1 again FAILED (RuntimeError: it broke)" in capsys.readouterr().out
    assert SentMail.messages == []
    assert not store.exists()


def test_a_registered_reviewer_gets_a_welcome_then_each_lesson_and_can_reply(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    reviewer = "sister.reviewer@example.com"

    def recipients(*words: str) -> int:
        return main(["--data-dir", str(workspace), "recipients", *words, "--store-dir", str(store)])

    assert recipients("add", reviewer, "--name", "Akka") == 0
    assert recipients("add", "learner@example.com") == 1
    assert recipients("list") == 0
    out = capsys.readouterr().out
    assert "added Akka (s***@example.com)" in out and "1 reviewer(s)" in out
    assert "  Akka  s***@example.com  reviewer  " in out
    assert "already receives or sends" in out
    assert reviewer not in out

    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    assert "reviewers: 1 of 1 reached" in capsys.readouterr().out
    assert [(m["to"], m["subject"]) for m in SentMail.messages] == [
        ("learner@example.com", "Gita lesson 1"),
        (reviewer, "Welcome to Gita Sadhana"),
        (reviewer, "Gita lesson 1"),
    ]
    learner, welcome, reviewed = SentMail.messages
    assert "You are receiving this as a reviewer" not in learner["text"]
    assert "You are receiving this as a reviewer" in reviewed["text"]
    # A reviewer's copy opens with a line saying why it has come; the learner's does not.
    assert reviewed["text"].startswith("Sent to you as a reviewer, at Udaya's invitation.")
    assert reviewed["html"].index("Sent to you as a reviewer") < reviewed["html"].index("<h2")
    assert "Sent to you as a reviewer" not in learner["text"] + learner["html"]
    assert "Sent to you as a reviewer" not in welcome["text"] + welcome["html"]
    assert "Giving feedback" in welcome["text"]

    # A run that finds the lesson already sent sends nothing more to anyone.
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    assert len(SentMail.messages) == 3

    # Her reply is waiting the next morning, with one from a stranger.
    from gita.deliver.feedback import Incoming

    NoNewMail.waiting = [
        Incoming(uid="1", sender=reviewer, subject="Re: Gita lesson 1", verified=True),
        Incoming(uid="2", sender="stranger@elsewhere.example", subject="Hi"),
    ]
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--date", "2026-12-30", "--dry-run") == 0
    assert NoNewMail.marked == []
    assert "feedback:" not in capsys.readouterr().out
    assert (store / "feedback").exists() is False

    assert recipients("remove", reviewer) == 0
    assert recipients("add", reviewer, "--name", "Akka") == 0
    assert deliver(workspace, pack, store, "--date", "2026-12-30") == 0
    out = capsys.readouterr().out
    assert "feedback: 1 stored, 1 from others left alone, 0 failed" in out
    assert NoNewMail.marked == ["1"]
    assert len(list((store / "feedback").iterdir())) == 1
    subjects = [(m["to"], m["subject"]) for m in SentMail.messages[3:]]
    # The invented sequence has one lesson, so the second day sends no lesson: only
    # her feedback is forwarded, and nothing more goes to the reviewer.
    assert subjects == [("learner@example.com", "Feedback on lesson 1 from Akka")]


SUMMARY = "Gita Sadhana: this week's feedback"
REMINDER = "A gentle note from Gita Sadhana"
AKKA = "sister.reviewer@example.com"


def add_reviewer(workspace: Path, store: Path, address: str = AKKA, name: str = "Akka") -> None:
    words = ["recipients", "add", address, "--name", name, "--store-dir", str(store)]
    assert main(["--data-dir", str(workspace), *words]) == 0


def test_on_a_sunday_the_owner_gets_one_summary_whether_or_not_a_lesson_goes(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    # Saturday: the lesson, and no summary.
    assert deliver(workspace, pack, store, "--date", "2027-01-02") == 0
    assert "weekly summary" not in capsys.readouterr().out
    assert SUMMARY not in [m["subject"] for m in SentMail.messages]
    assert not (store / "summaries").exists()

    from gita.deliver.feedback import Incoming

    NoNewMail.waiting = [Incoming(uid="1", sender=AKKA, subject="Re: Gita lesson 1", verified=True)]
    before = len(SentMail.messages)
    # Sunday, on a dry run: nothing is sent or recorded.
    assert deliver(workspace, pack, store, "--date", "2027-01-03", "--dry-run") == 0
    assert len(SentMail.messages) == before and not (store / "summaries").exists()

    # Sunday: the invented sequence is finished, so no lesson goes, and the summary does.
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 0
    assert "weekly summary: sent" in capsys.readouterr().out
    assert [(m["to"], m["subject"]) for m in SentMail.messages[before:]] == [
        ("learner@example.com", "Feedback on lesson 1 from Akka"),
        ("learner@example.com", SUMMARY),
    ]
    text = SentMail.messages[-1]["text"]
    # The reply collected that morning is already counted.
    assert "Akka (reviewer)\n  1 reply this week, on lesson 1.\n" in text
    assert text.endswith("A reminder goes out only if you ask for one.\n")
    assert AKKA not in text and SentMail.messages[-1]["html"] is None
    assert (store / "summaries" / "2027-01-03.json").exists()

    # The job runs again that Sunday: no second summary.
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 0
    assert "weekly summary: already_sent" in capsys.readouterr().out
    assert [m["subject"] for m in SentMail.messages].count(SUMMARY) == 1


def test_the_summary_comes_after_the_lesson_and_names_a_quiet_reviewer(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 0
    assert [m["subject"] for m in SentMail.messages] == [
        "Gita lesson 1",
        "Welcome to Gita Sadhana",
        "Gita lesson 1",
        SUMMARY,
    ]
    assert (
        "Akka (reviewer)\n  No reply yet.\n  A reminder can be sent now.\n"
        in (SentMail.messages[-1]["text"])
    )


def test_no_summary_when_nobody_is_a_reviewer(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 0
    assert [m["subject"] for m in SentMail.messages] == ["Gita lesson 1"]
    assert "weekly summary" not in capsys.readouterr().out
    assert not (store / "summaries").exists()


@pytest.mark.parametrize("stage", ["build", "send"])
def test_a_summary_that_fails_does_not_stop_the_lesson(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stage: str,
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    if stage == "build":

        def broken(**kwargs: object) -> str:
            raise RuntimeError("it broke")

        monkeypatch.setattr(deliver_cli, "send_weekly_summary", broken)
    else:
        working = SentMail.send

        def choosy(self: SentMail, *, subject: str, text: str, html: str | None = None) -> str:
            if subject == SUMMARY:
                raise RuntimeError("it broke")
            return working(self, subject=subject, text=text, html=html)

        monkeypatch.setattr(SentMail, "send", choosy)
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 0
    out = capsys.readouterr().out
    assert "2027-01-03: sent, lesson 1" in out and "reviewers: 1 of 1 reached" in out
    assert "the weekly summary was not sent (RuntimeError)" in out
    assert "it broke" not in out
    assert (store / "lessons" / "2027-01-03.json").exists()
    assert SUMMARY not in [m["subject"] for m in SentMail.messages]


def test_a_lesson_that_fails_on_a_sunday_still_leaves_the_owner_her_summary(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)

    def fail(self: object, number: int, day: object) -> None:
        raise RuntimeError("the model is away")

    monkeypatch.setattr(setup_cli.TalkSetup, "compose", fail)
    assert deliver(workspace, pack, store, "--date", "2027-01-03") == 1
    assert "weekly summary: sent" in capsys.readouterr().out
    assert SentMail.messages[-1]["subject"] == SUMMARY


@pytest.mark.parametrize("broken", ["the lesson's data", "the bucket's files"])
def test_the_sunday_summary_still_goes_when_the_lesson_cannot_be_prepared(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    broken: str,
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    from gita.deliver.feedback import Incoming

    NoNewMail.waiting = [Incoming(uid="1", sender=AKKA, subject="Re: Gita lesson 1", verified=True)]

    def fail(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("embeddings/passages.json")

    if broken == "the lesson's data":
        monkeypatch.setattr(deliver_cli, "TalkSetup", fail)
        assert deliver(workspace, pack, store, "--date", "2027-01-03") == 1
    else:
        monkeypatch.setattr(deliver_cli, "sync_down", fail)
        args = build_parser().parse_args(
            ["--data-dir", str(workspace), "deliver", "--date", "2027-01-03"]
            + ["--pack-dir", str(pack), "--project", "p", "--bucket", "a-bucket"]
        )
        assert deliver_cli._deliver(args, open_bucket=lambda name: LocalObjectStore(store)) == 1
    out = capsys.readouterr().out
    assert "FAILED for 2027-01-03: could not prepare the run" in out
    assert "weekly summary: sent" in out
    assert [m["subject"] for m in SentMail.messages] == [
        "Gita lesson not sent on 2027-01-03",
        "Feedback on lesson 1 from Akka",
        SUMMARY,
    ]
    # The reply waiting that morning was still filed, so the summary counts it.
    assert "Akka (reviewer)\n  1 reply this week, on lesson 1.\n" in SentMail.messages[-1]["text"]
    assert not (store / "lessons").exists()

    # The same failure on a dry run, or when sending a lesson again, sends no summary.
    if broken == "the lesson's data":
        sent = len(SentMail.messages)
        for extra in ("--dry-run", "--resend=1"):
            assert deliver(workspace, pack, store, "--date", "2027-01-10", extra) == 1
        assert SUMMARY not in [m["subject"] for m in SentMail.messages[sent:]]
    assert sorted(p.name for p in (store / "summaries").iterdir()) == ["2027-01-03.json"]


def test_a_run_that_cannot_even_tell_the_date_sends_no_summary(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    assert deliver(workspace, pack, store, "--date", "next sunday") == 1
    out = capsys.readouterr().out
    assert "could not prepare the run" in out and "weekly summary" not in out


def test_remind_sends_one_note_to_one_reviewer_and_never_a_lesson(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    add_reviewer(workspace, store, "second.reviewer@example.com", "Ravi")
    calls: list[int] = []
    monkeypatch.setattr(
        setup_cli.TalkSetup, "compose", lambda self, number, day: calls.append(number)
    )
    opened: list[str] = []

    class Mailbox(NoNewMail):
        def __init__(self, *, address: str, password: str) -> None:
            opened.append(address)

    monkeypatch.setattr(deliver_cli, "ImapInbox", Mailbox)
    capsys.readouterr()

    # A dry run prints the note and the verdict, and changes nothing.
    listed = (store / "recipients.json").read_text()
    assert deliver(workspace, pack, store, "--remind", "AKKA", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "a reminder to Akka would be allowed; a dry run sends nothing" in out
    assert "new replies in the mailbox were not checked on this dry run" in out
    assert opened == [] and not (store / "reminders").exists()
    assert f"Subject: {REMINDER}" in out and "There is no obligation" in out
    assert SentMail.messages == [] and (store / "recipients.json").read_text() == listed

    assert deliver(workspace, pack, store, "--remind", "akka", "--date", "2027-01-05") == 0
    out = capsys.readouterr().out
    assert "reminder sent to Akka; recorded on 2027-01-05" in out and AKKA not in out
    [note] = SentMail.messages
    assert (note["to"], note["subject"], note["html"]) == (AKKA, REMINDER, None)
    assert "is plenty" in note["text"]
    # The mailbox was read first, and the reminder is recorded by itself.
    assert opened == ["sender@example.com"]
    [record] = (store / "reminders").rglob("*.json")
    assert record.name == "2027-01-05.json" and '"state": "sent"' in record.read_text()
    assert (store / "recipients.json").read_text() == listed

    # Asked again too soon: refused, in one plain line, by name or by address.
    for who in ("Akka", AKKA):
        assert deliver(workspace, pack, store, "--remind", who, "--date", "2027-01-18") == 1
        out = capsys.readouterr().out
        assert "no reminder sent to Akka: a reminder went on 2027-01-05" in out
        assert AKKA not in out
    assert (
        deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-18", "--dry-run")
        == 0
    )
    assert "would be refused: a reminder went on 2027-01-05" in capsys.readouterr().out

    assert deliver(workspace, pack, store, "--remind", "Someone") == 1
    assert "no reminder sent: nobody registered as a reviewer matches" in capsys.readouterr().out

    assert len(SentMail.messages) == 1 and calls == []
    assert not (store / "lessons").exists() and not (store / "state.json").exists()
    assert not (store / "summaries").exists() and not (store / "feedback").exists()


def test_a_reply_that_arrived_since_the_morning_holds_the_reminder_back(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    from gita.deliver.feedback import Incoming

    # Nothing is stored yet: her reply is still unread in the mailbox.
    NoNewMail.waiting = [Incoming(uid="1", sender=AKKA, subject="Re: Gita lesson 1", verified=True)]
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-05") == 1
    out = capsys.readouterr().out
    assert "feedback: 1 stored" in out
    assert "no reminder sent to Akka: they replied on 2027-01-05" in out
    assert [m["subject"] for m in SentMail.messages] == ["Feedback on lesson 1 from Akka"]
    assert NoNewMail.marked == ["1"] and not (store / "reminders").exists()


@pytest.mark.parametrize("trouble", ["closed", "one fails", "too many"])
def test_no_reminder_goes_when_the_mailbox_cannot_be_read_through(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trouble: str,
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    from gita.deliver import feedback
    from gita.deliver.feedback import Incoming

    def waiting(count: int) -> list[Any]:
        return [
            Incoming(uid=str(n), sender=AKKA, subject="Re: Gita lesson 1", message_id=f"<{n}@m>")
            for n in range(count)
        ]

    if trouble == "closed":

        def closed(**kwargs: object) -> object:
            raise RuntimeError("could not open the mailbox")

        monkeypatch.setattr(deliver_cli, "ImapInbox", closed)
    elif trouble == "one fails":
        NoNewMail.waiting = waiting(1)

        def unreadable(self: object, uid: str) -> str:
            raise RuntimeError("the message would not open")

        monkeypatch.setattr(NoNewMail, "text", unreadable)
    else:
        NoNewMail.waiting = waiting(feedback.MAX_FILED + 1)
        # Dated long ago, so that only the unfinished pass can be what refuses.
        monkeypatch.setattr(deliver_cli, "collect_feedback", _collect_as_of_last_year)
    assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-05") == 1
    out = capsys.readouterr().out
    assert "no reminder sent: new replies in the mailbox could not all be checked" in out
    if trouble == "closed":
        assert "feedback was not collected (RuntimeError); no reminder is sent" in out
    assert REMINDER not in [m["subject"] for m in SentMail.messages]
    assert not (store / "reminders").exists()


def _collect_as_of_last_year(**kwargs: Any) -> Any:
    from datetime import date

    from gita.deliver.feedback import collect_feedback

    return collect_feedback(**{**kwargs, "today": date(2026, 1, 1)})


def test_remind_is_refused_after_a_recent_reply_and_the_learner_is_never_reminded(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    from gita.deliver.feedback import Incoming

    NoNewMail.waiting = [Incoming(uid="1", sender=AKKA, subject="Re: Gita lesson 1", verified=True)]
    assert deliver(workspace, pack, store, "--date", "2027-01-04") == 0
    sent = len(SentMail.messages)
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-10") == 1
    assert "no reminder sent to Akka: they replied on 2027-01-04" in capsys.readouterr().out
    assert deliver(workspace, pack, store, "--remind", "learner@example.com") == 1
    assert "nobody registered" in capsys.readouterr().out
    assert len(SentMail.messages) == sent
    assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-18") == 0
    assert SentMail.messages[-1]["subject"] == REMINDER


def test_a_reminder_that_fails_while_sending_is_not_sent_a_second_time(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)

    def fail(*args: object, **kwargs: object) -> str:
        raise RuntimeError("it broke")

    with monkeypatch.context() as patched:
        patched.setattr(SentMail, "send", fail)
        assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-05") == 1
    out = capsys.readouterr().out
    assert "the reminder to Akka failed while being sent (RuntimeError)" in out
    assert "may or may not have gone; check before trying again" in out
    assert "it broke" not in out and AKKA not in out
    # Mail works again, and the owner tries again: nothing goes until she has checked.
    assert deliver(workspace, pack, store, "--remind", "Akka", "--date", "2027-01-06") == 1
    out = capsys.readouterr().out
    assert "begun on 2027-01-05 and never confirmed, so it may or may not have gone" in out
    assert SentMail.messages == []


def test_remind_works_against_the_bucket(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    add_reviewer(workspace, store)
    opened: list[str] = []

    def open_bucket(name: str) -> LocalObjectStore:
        opened.append(name)
        return LocalObjectStore(store)

    args = build_parser().parse_args(
        ["--data-dir", str(workspace), "deliver", "--remind", "Akka", "--date", "2027-01-05"]
        + ["--pack-dir", str(pack), "--project", "p", "--bucket", "a-bucket"]
    )
    assert deliver_cli._deliver(args, open_bucket=open_bucket) == 0
    assert opened == ["a-bucket"]
    assert [m["subject"] for m in SentMail.messages] == [REMINDER]
    assert len(list((store / "reminders").rglob("2027-01-05.json"))) == 1


def test_reviewers_who_cannot_be_prepared_are_reported_and_the_learner_still_has_her_lesson(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    assert (
        main(
            ["--data-dir", str(workspace), "recipients", "add", "sister.reviewer@example.com"]
            + ["--store-dir", str(store)]
        )
        == 0
    )
    (pack / "reviewer_note.txt").unlink()
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    out = capsys.readouterr().out
    assert "2026-12-29: sent, lesson 1" in out
    assert "reviewers: none reached" in out and "FileNotFoundError" in out
    assert [(m["to"], m["subject"]) for m in SentMail.messages] == [
        ("learner@example.com", "Gita lesson 1"),
        ("learner@example.com", "Gita lesson on 2026-12-29: a reviewer was not reached"),
    ]
    assert (store / "lessons" / "2026-12-29.json").exists()


def test_the_learner_or_sender_on_the_reviewers_list_is_not_sent_a_second_copy(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    # Added from a machine where the job's addresses are not set, so nothing refuses them.
    for name in ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL"):
        monkeypatch.delenv(name)
    for address in ("Learner@example.com", "sender@example.com"):
        assert (
            main(
                ["--data-dir", str(workspace), "recipients", "add", address]
                + ["--store-dir", str(store)]
            )
            == 0
        )
    monkeypatch.setenv("GITA_LEARNER_EMAIL", "learner@example.com")
    monkeypatch.setenv("GITA_SENDER_EMAIL", "sender@example.com")
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    assert [(m["to"], m["subject"]) for m in SentMail.messages] == [
        ("learner@example.com", "Gita lesson 1")
    ]


def test_a_mailbox_that_cannot_be_opened_does_not_hold_up_the_lesson(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace

    def closed(**kwargs: object) -> object:
        raise RuntimeError("could not open the mailbox")

    monkeypatch.setattr(deliver_cli, "ImapInbox", closed)
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    out = capsys.readouterr().out
    assert "feedback was not collected (RuntimeError)" in out
    assert "2026-12-29: sent, lesson 1" in out


def test_a_system_chosen_verse_is_off_unless_the_pack_turns_it_on(
    deliver_workspace: tuple[Path, Path, Path],
) -> None:
    workspace, pack, _ = deliver_workspace
    manifest = read_manifest(pack / "manifest.json")
    assert manifest.retrieval.suggest_verses is False
    setup = setup_cli.TalkSetup(pack, workspace, manifest, "p")
    clips = setup.sequence.lesson(1).segment_ids
    assert setup._related(clips) is None


def test_deliver_dry_run_prints_the_lesson_and_touches_nothing(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    for name in ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL", "GITA_SMTP_PASSWORD"):
        monkeypatch.delenv(name)
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--dry-run", "--date", "2026-12-29") == 0
    out = capsys.readouterr().out
    assert "dry_run, lesson 1" in out
    assert "From Chaganti garu" in out
    assert SentMail.messages == []
    assert not store.exists()


def test_deliver_leaves_out_a_thought_the_judge_does_not_support(
    deliver_workspace: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace
    FakeGenerator.judge_verdict = "unsupported"
    try:
        assert deliver(workspace, pack, store, "--dry-run", "--date", "2026-12-29") == 0
    finally:
        FakeGenerator.judge_verdict = "supported"
    out = capsys.readouterr().out
    assert "A question (written for this lesson)" in out
    assert "He says an invented thing about work." not in out


def test_deliver_says_what_is_not_configured(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, _ = deliver_workspace
    monkeypatch.delenv("GITA_SMTP_PASSWORD")
    capsys.readouterr()
    assert run_cli(workspace, pack, "deliver") == 2
    out = capsys.readouterr().out
    assert "GITA_SMTP_PASSWORD" in out and "GITA_BUCKET" in out
    assert "app-password" not in out
    assert SentMail.messages == []


def test_deliver_reports_failure_with_a_non_zero_exit(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace

    class Broken(FakeGenerator):
        def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("model unavailable")

    for module in GENERATOR_USERS:
        monkeypatch.setattr(module, "VertexGenerator", Broken)
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 1
    assert "FAILED for 2026-12-29" in capsys.readouterr().out
    (notice,) = SentMail.messages
    assert notice["subject"] == "Gita lesson not sent on 2026-12-29"
    assert not (store / "state.json").exists()


def test_sync_down_fetches_only_what_is_missing(tmp_path: Path) -> None:
    remote = LocalObjectStore(tmp_path / "remote")
    remote.write("canon/canon.json", b"canon")
    remote.write("segments/a.jsonl", b"a")
    remote.write("embeddings/passages.json", b"p")
    remote.write("lessons/2026-12-29.json", b"not data")
    local = tmp_path / "data"
    (local / "segments").mkdir(parents=True)
    (local / "segments" / "a.jsonl").write_bytes(b"already here")
    assert sync_down(remote, local) == 2
    assert (local / "canon" / "canon.json").read_bytes() == b"canon"
    assert (local / "segments" / "a.jsonl").read_bytes() == b"already here"
    assert not (local / "lessons").exists()
    assert sync_down(remote, local) == 0


def test_deliver_from_a_bucket_fetches_data_first(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    remote = LocalObjectStore(store)
    args = build_parser().parse_args(
        [
            "--data-dir",
            str(workspace),
            "deliver",
            "--pack-dir",
            str(pack),
            "--project",
            "p",
            "--bucket",
            "private-bucket",
            "--date",
            "2026-12-29",
        ]
    )
    opened: list[str] = []

    def open_bucket(name: str) -> LocalObjectStore:
        opened.append(name)
        return remote

    capsys.readouterr()
    assert deliver_cli._deliver(args, open_bucket=open_bucket) == 0
    out = capsys.readouterr().out
    assert opened == ["private-bucket"]
    assert "0 data files fetched from the bucket" in out
    assert "sent, lesson 1" in out


def test_deliver_reports_a_failure_while_preparing_the_run(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    # The talk sequence goes missing, as a bad image or a bucket outage would cause.
    (pack / "talk_sequence.json").unlink()
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 1
    assert "FAILED for 2026-12-29: could not prepare the run" in capsys.readouterr().out
    (notice,) = SentMail.messages
    assert notice["subject"] == "Gita lesson not sent on 2026-12-29"
    assert "could not prepare the run" in notice["text"]


def test_a_dry_run_that_cannot_prepare_sends_no_notice(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    (pack / "talk_sequence.json").unlink()
    assert deliver(workspace, pack, store, "--dry-run", "--date", "2026-12-29") == 1
    assert SentMail.messages == []


@pytest.mark.parametrize(
    "breakage",
    ["manifest", "timezone", "date"],
)
def test_deliver_reports_every_kind_of_early_failure(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    breakage: str,
) -> None:
    workspace, pack, store = deliver_workspace
    extra = ["--date", "2026-12-29"]
    if breakage == "manifest":
        (pack / "manifest.json").write_text("{ this is not json")
    elif breakage == "timezone":
        monkeypatch.setenv("GITA_TIMEZONE", "Mars/Olympus_Mons")
        extra = []
    else:
        extra = ["--date", "the day after tomorrow"]
    capsys.readouterr()
    assert deliver(workspace, pack, store, *extra) == 1
    assert "could not prepare the run" in capsys.readouterr().out
    (notice,) = SentMail.messages
    assert notice["subject"].startswith("Gita lesson not sent on ")
    assert "could not prepare the run" in notice["text"]
    assert not (store / "state.json").exists()


from gita.evals.models import Catalogue, ModelEntry  # noqa: E402

IN_USE = ("gemini-3.8-flash", "gemini-embedding-2", "gemini-4-neon")


def fake_catalogue(*extra: tuple[str, str]) -> Any:
    def fetch(project: str, day: Any) -> Catalogue:
        entries = [(name, "GA") for name in IN_USE] + list(extra)
        return Catalogue(
            seen_on=day,
            models=tuple(ModelEntry(name=n, launch_stage=s) for n, s in sorted(entries)),
        )

    return fetch


def watch(workspace: Path, pack: Path, store: Path, fetch: Any, *extra: str) -> int:
    args = build_parser().parse_args(
        [
            "--data-dir",
            str(workspace),
            "models",
            "watch",
            "--pack-dir",
            str(pack),
            "--project",
            "p",
            "--store-dir",
            str(store),
            *extra,
        ]
    )
    return models_cli._models_watch(args, fetch=fetch)


def test_models_watch_saves_a_first_copy_then_reports_changes(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    capsys.readouterr()
    assert watch(workspace, pack, store, fake_catalogue()) == 0
    assert "first look; saved 3 models (3 generally available)" in capsys.readouterr().out
    assert (store / "evals" / "models.json").exists()

    assert watch(workspace, pack, store, fake_catalogue()) == 0
    assert "no change since the last look" in capsys.readouterr().out

    fetch = fake_catalogue(("gemini-5-new", "GA"), ("gemini-5-preview", "PUBLIC_PREVIEW"))
    assert watch(workspace, pack, store, fetch, "--notify") == 0
    out = capsys.readouterr().out
    assert "New generally available models to evaluate:\n  - gemini-5-new" in out
    assert "gemini-5-preview (PUBLIC_PREVIEW)" in out
    (notice,) = SentMail.messages
    assert "model catalogue changed" in notice["subject"]
    assert "gemini-5-new" in notice["text"]

    assert watch(workspace, pack, store, fetch) == 0
    assert "no change since the last look" in capsys.readouterr().out


def test_models_watch_warns_when_a_model_we_use_disappears(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    watch(workspace, pack, store, fake_catalogue())
    capsys.readouterr()

    def without_the_judge(project: str, day: Any) -> Catalogue:
        full: Catalogue = fake_catalogue()(project, day)
        return full.model_copy(
            update={"models": tuple(m for m in full.models if m.name != "gemini-4-neon")}
        )

    assert watch(workspace, pack, store, without_the_judge) == 0
    out = capsys.readouterr().out
    assert "judging uses gemini-4-neon, which is no longer in the catalogue" in out


def test_models_watch_says_what_is_not_configured(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, _ = deliver_workspace
    capsys.readouterr()
    args = [
        "--data-dir",
        str(workspace),
        "models",
        "watch",
        "--pack-dir",
        str(pack),
        "--project",
        "p",
    ]
    assert main(args) == 2
    assert "GITA_BUCKET" in capsys.readouterr().out


def run_eval(workspace: Path, pack: Path, store: Path, *extra: str) -> int:
    return run_cli(
        workspace, pack, "eval", "faithfulness", "--store-dir", str(store), "--lessons", "1", *extra
    )


def test_eval_faithfulness_scores_saves_and_sets_a_baseline(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    FakeGenerator.judge_verdict = "supported"
    capsys.readouterr()
    assert run_eval(workspace, pack, store, "--set-baseline") == 0
    out = capsys.readouterr().out
    assert "lesson 1: 100%" in out
    assert "Unsupported sentences: 0" in out
    assert "this run is now the baseline" in out
    assert list((store / "evals" / "reports" / "faithfulness").glob("*.json"))
    assert (store / "evals" / "baseline" / "faithfulness.json").exists()
    assert SentMail.messages == []


def test_eval_faithfulness_emails_when_quality_drops(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    FakeGenerator.judge_verdict = "supported"
    run_eval(workspace, pack, store, "--set-baseline")
    FakeGenerator.judge_verdict = "unsupported"
    capsys.readouterr()
    try:
        assert run_eval(workspace, pack, store, "--notify") == 0
    finally:
        FakeGenerator.judge_verdict = "supported"
    out = capsys.readouterr().out
    assert "DRIFT" in out
    assert "the operator has been emailed" in out
    (notice,) = SentMail.messages
    assert "lesson quality needs a look" in notice["subject"]
    assert "Unsupported sentences:" in notice["text"]


def test_eval_refuses_a_writer_that_is_also_the_judge(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    capsys.readouterr()
    before = FakeGenerator.calls
    assert run_eval(workspace, pack, store, "--writer", "gemini-4-neon") == 2
    assert "must be different models" in capsys.readouterr().out
    assert FakeGenerator.calls == before


def test_models_watch_emails_a_warning_found_on_the_first_look(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace

    def judge_in_preview(project: str, day: Any) -> Catalogue:
        return Catalogue(
            seen_on=day,
            models=(
                ModelEntry(name="gemini-3.8-flash", launch_stage="GA"),
                ModelEntry(name="gemini-4-neon", launch_stage="PUBLIC_PREVIEW"),
                ModelEntry(name="gemini-embedding-2", launch_stage="GA"),
            ),
        )

    capsys.readouterr()
    assert watch(workspace, pack, store, judge_in_preview, "--notify") == 0
    out = capsys.readouterr().out
    assert "first look" in out
    assert "judging uses gemini-4-neon, whose stage is PUBLIC_PREVIEW" in out
    (notice,) = SentMail.messages
    assert "a model we depend on needs a look" in notice["subject"]
    assert "gemini-4-neon" in notice["text"]


def test_eval_set_baseline_needs_a_store_before_any_model_call(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, _ = deliver_workspace
    capsys.readouterr()
    before = FakeGenerator.calls
    assert run_cli(workspace, pack, "eval", "faithfulness", "--lessons", "1", "--set-baseline") == 2
    assert "--set-baseline needs somewhere to save it" in capsys.readouterr().out
    assert FakeGenerator.calls == before


def test_eval_does_not_compare_with_a_baseline_from_a_different_judge(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    FakeGenerator.judge_verdict = "supported"
    run_eval(workspace, pack, store, "--set-baseline")
    manifest = json.loads((pack / "manifest.json").read_text())
    manifest["evaluation"]["judge_model_id"] = "another-judge"
    (pack / "manifest.json").write_text(json.dumps(manifest))
    FakeGenerator.judge_verdict = "partly"
    capsys.readouterr()
    try:
        assert run_eval(workspace, pack, store, "--notify") == 0
    finally:
        FakeGenerator.judge_verdict = "supported"
    out = capsys.readouterr().out
    assert "not compared with the baseline (the baseline's judge was gemini-4-neon" in out
    assert "DRIFT" not in out
    assert SentMail.messages == []


def test_eval_stops_before_any_model_call_when_the_baseline_cannot_be_read(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    (store / "evals" / "baseline").mkdir(parents=True)
    (store / "evals" / "baseline" / "faithfulness.json").write_text('{"suite": "faithfulness"}')
    capsys.readouterr()
    before = FakeGenerator.calls
    assert run_eval(workspace, pack, store) == 1
    assert "the stored baseline cannot be read" in capsys.readouterr().out
    assert FakeGenerator.calls == before


def explain(workspace: Path, pack: Path, *args: str) -> int:
    return main(["--data-dir", str(workspace), "explain", *args, "--pack-dir", str(pack)])


def test_explain_prints_the_sources_of_a_sent_lesson_and_writes_nothing(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    assert deliver(workspace, pack, store, "--date", "2026-12-29") == 0
    record = json.loads((store / "lessons" / "2026-12-29.json").read_text())
    stored = {path: path.read_bytes() for path in files_under(store) | files_under(workspace)}
    calls, sent = FakeGenerator.calls, len(SentMail.messages)
    capsys.readouterr()

    assert explain(workspace, pack, "2026-12-29", "--store-dir", str(store)) == 0
    out = capsys.readouterr().out
    assert "Lesson 1, sent on 2026-12-29" in out
    assert f"Model: {record['provenance']['model_id']}" in out
    for segment_id in record["teacher"]["segment_ids"]:
        assert segment_id in out
    assert out.count("Telugu: (invented telugu)") == len(record["teacher"]["segment_ids"])
    assert "English: (invented passage" in out
    assert f"Link: https://www.youtube.com/watch?v={FIRST_VIDEO}&t=" in out
    assert record["teacher"]["paraphrase"] in out
    assert record["question"] in out
    assert "MISSING" not in out
    assert (FakeGenerator.calls, len(SentMail.messages)) == (calls, sent)
    assert {path: path.read_bytes() for path in files_under(store) | files_under(workspace)} == (
        stored
    )


def test_explain_says_when_there_is_no_lesson_or_the_date_is_not_one(
    deliver_workspace: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    workspace, pack, store = deliver_workspace
    capsys.readouterr()
    assert explain(workspace, pack, "2026-12-30", "--store-dir", str(store)) == 1
    assert capsys.readouterr().out == "explain: no lesson was sent on 2026-12-30\n"
    assert explain(workspace, pack, "30 December", "--store-dir", str(store)) == 1
    assert "explain: not a date: '30 December'" in capsys.readouterr().out
    assert explain(workspace, pack, "2026-12-30") == 2
    assert "explain: set --bucket, GITA_BUCKET or --store-dir" in capsys.readouterr().out
    assert not store.exists()


def test_collect_files_replies_and_sends_no_lesson(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from gita.deliver.feedback import Incoming

    workspace, pack, store = deliver_workspace
    calls: list[int] = []
    monkeypatch.setattr(
        setup_cli.TalkSetup, "compose", lambda self, number, day: calls.append(number)
    )
    NoNewMail.waiting = [
        Incoming(uid="1", sender="learner@example.com", subject="Re: Gita lesson 3", verified=True)
    ]
    capsys.readouterr()

    # A dry run must not touch the mailbox: reading it marks messages as read.
    assert deliver(workspace, pack, store, "--collect", "--dry-run") == 0
    assert "a dry run does not read the mailbox" in capsys.readouterr().out
    assert NoNewMail.marked == [] and SentMail.messages == []

    # A Sunday, to show that the hourly run sends no weekly summary either.
    assert deliver(workspace, pack, store, "--collect", "--date", "2027-01-03") == 0
    assert "feedback: 1 stored, 0 from others left alone, 0 failed" in capsys.readouterr().out
    assert NoNewMail.marked == ["1"] and calls == []
    assert [(m["to"], m["subject"]) for m in SentMail.messages] == [
        ("learner@example.com", "Received: your note on Gita lesson 3")
    ]
    assert not (store / "lessons").exists() and not (store / "summaries").exists()

    # The next hour finds nothing new and sends nothing more.
    assert deliver(workspace, pack, store, "--collect", "--date", "2027-01-03") == 0
    assert len(SentMail.messages) == 1


def test_collect_fails_plainly_when_the_mailbox_cannot_be_read(
    deliver_workspace: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace, pack, store = deliver_workspace

    def refuse(**kwargs: Any) -> Any:
        raise RuntimeError("no mailbox")

    monkeypatch.setattr(deliver_cli, "ImapInbox", refuse)
    capsys.readouterr()
    assert deliver(workspace, pack, store, "--collect") == 1
    assert "feedback was not collected (RuntimeError); it is tried again" in capsys.readouterr().out
    assert SentMail.messages == []
