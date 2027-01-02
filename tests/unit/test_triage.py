"""Reading stored feedback and marking it as dealt with. Every reply is invented."""

import json
from datetime import date
from pathlib import Path

import pytest

from gita.cli import main
from gita.deliver.feedback import FEEDBACK_PREFIX
from gita.deliver.store import LocalObjectStore
from gita.deliver.triage import (
    TriageError,
    describe,
    handled_key,
    mark_handled,
    read_filed,
    sent_lessons,
)
from tests.support.lessons import ScriptedGenerator, compose, generated, paraphrase

DAY = date(2027, 1, 2)


def file_reply(store: LocalObjectStore, name: str, **fields: object) -> str:
    key = f"{FEEDBACK_PREFIX}{name}.json"
    record = {
        "received_on": DAY.isoformat(),
        "from": "the learner",
        "person": "p1",
        "lesson_no": 3,
        "text": "The question is poor.\nPlease fix it.",
        "parts": ["the question"],
        **fields,
    }
    store.write(key, json.dumps(record).encode("utf-8"))
    return key


def test_replies_are_read_oldest_first_and_a_broken_one_is_counted(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    file_reply(store, "bbbbbbbb01", received_on="2027-01-02")
    file_reply(store, "aaaaaaaa02", received_on="2027-01-03", lesson_no=None, parts=[])
    file_reply(store, "cccccccc03", received_on="2027-01-01")
    store.write(f"{FEEDBACK_PREFIX}broken.json", b"not json")
    replies, unreadable = read_filed(store)
    assert [r.short for r in replies] == ["cccccccc", "bbbbbbbb", "aaaaaaaa"]
    assert unreadable == 1
    assert replies[2].lesson_no is None and replies[2].parts == ()


def test_a_reply_is_shown_beside_the_thought_and_question_that_were_sent(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    file_reply(store, "bbbbbbbb01", rating="poor")
    lesson = compose(ScriptedGenerator(paraphrase(), generated())).model_copy(
        update={"thought": "An invented thought."}
    )
    assert lesson.lesson_no == 3
    store.write(f"lessons/{DAY.isoformat()}.json", lesson.model_dump_json().encode("utf-8"))
    store.write("lessons/2027-01-01.json", b"not a lesson")
    lessons = sent_lessons(store)
    assert list(lessons) == [3]
    (reply,) = read_filed(store)[0]
    text = describe(reply, lessons)
    assert "[bbbbbbbb] 2027-01-02 from the learner (new)" in text
    assert "About: lesson 3, the question" in text and "Rating: poor" in text
    assert f"Question sent: {lesson.question}" in text
    assert f"Thought sent:  {lesson.thought}" in text
    assert "    The question is poor.\n    Please fix it." in text


def test_a_reply_about_no_lesson_is_shown_without_one(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    file_reply(store, "bbbbbbbb01", lesson_no=None, parts=[], text="")
    text = describe(read_filed(store)[0][0], {})
    assert "About: no particular lesson" in text and "Question sent" not in text
    assert "Rating" not in text
    assert "(no text of its own)" in text


def test_marking_a_reply_keeps_its_words_and_records_what_was_done(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    key = file_reply(store, "bbbbbbbb01")
    before = store.read(key)
    done = mark_handled(store, "BBBBBBBB", "  judge prompt   tightened ", DAY)
    assert done.handled_on == DAY and done.handled_note == "judge prompt tightened"
    # The reply is not rewritten, so a collection run under way cannot undo the mark.
    assert store.read(key) == before
    marker = json.loads(store.read(handled_key(key)) or b"")
    assert marker == {"handled_on": "2027-01-02", "handled_note": "judge prompt tightened"}
    assert "dealt with on 2027-01-02: judge prompt tightened" in describe(
        read_filed(store)[0][0], {}
    )


@pytest.mark.parametrize(
    ("name", "note", "why"),
    [
        ("bbbb", "done", "at least the first six characters"),
        ("bbbbbbbb", "  ", "what was done"),
        ("zzzzzzzz", "done", "no stored reply is named"),
        ("samesame", "done", "more than one stored reply"),
    ],
)
def test_marking_is_refused_with_a_reason(tmp_path: Path, name: str, note: str, why: str) -> None:
    store = LocalObjectStore(tmp_path)
    file_reply(store, "bbbbbbbb01")
    file_reply(store, "samesame01")
    file_reply(store, "samesame02")
    with pytest.raises(TriageError, match=why):
        mark_handled(store, name, note, DAY)


def test_the_command_lists_new_replies_and_marks_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITA_BUCKET", raising=False)
    store = LocalObjectStore(tmp_path)
    file_reply(store, "bbbbbbbb01")
    mark_handled(store, file_reply(store, "cccccccc02")[9:17], "answered", DAY)

    def feedback(*words: str) -> int:
        return main(["feedback", *words, "--store-dir", str(tmp_path)])

    assert main(["feedback", "list"]) == 2
    assert "set --bucket" in capsys.readouterr().out
    assert feedback("list") == 0
    out = capsys.readouterr().out
    assert "feedback: 1 to show (2 stored, 1 new)" in out
    assert "[bbbbbbbb]" in out and "[cccccccc]" not in out
    assert feedback("list", "--all") == 0
    assert "[cccccccc]" in capsys.readouterr().out
    assert feedback("done", "nothere", "--note", "x") == 1
    assert "no stored reply is named" in capsys.readouterr().out
    assert feedback("done", "bbbbbbbb", "--note", "judge tightened") == 0
    assert "bbbbbbbb marked as dealt with" in capsys.readouterr().out
    assert feedback("list") == 0
    assert "feedback: 0 to show (2 stored, 0 new)" in capsys.readouterr().out
