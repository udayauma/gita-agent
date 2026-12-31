"""Talk-led lessons: his passage first, then the verse. All text is invented."""

from typing import Any

import numpy as np
import pytest

from gita.compose.lesson import ComposeError
from gita.compose.render import (
    CONTEMPLATION_LINE,
    GENERATED_MARKER,
    NIDIDHYASANAM,
    RELATED_LABEL,
    subject,
)
from gita.compose.talk import VERSES_SHOWN, choose_cited
from gita.compose.validate import check_paraphrase, check_question, check_thought
from gita.models import LessonRecord, VerseRef
from gita.retrieval.embed import EmbeddingSet, normalise
from gita.retrieval.match import Corpus, related_verse
from tests.support.lessons import (
    GOOD_MEANING,
    GOOD_QUESTION,
    GOOD_STRETCH,
    GOOD_THOUGHT,
    ScriptedGenerator,
    as_html,
    as_text,
    compose_talk,
    generated,
    paraphrase,
    segment,
    stretch,
)


def question_only(question: str = GOOD_QUESTION) -> dict[str, Any]:
    return {
        "what_it_means": "",
        "thought": "He says an invented thing about work.",
        "question": question,
    }


def composed(*args: Any, **kwargs: Any) -> LessonRecord:
    record = compose_talk(*args, **kwargs)
    assert record is not None
    return record


class TestChooseCited:
    def test_order_he_first_names_them(self) -> None:
        shown, rest = choose_cited(stretch(("2.11",), ("18.66", "2.11"), ("1.42",)))
        assert [str(r) for r in shown] == ["2.11", "18.66", "1.42"]
        assert rest == []

    def test_many_verses_keeps_the_ones_he_dwells_on(self) -> None:
        segments = stretch(("12.7", "12.8", "12.9"), ("12.9", "12.10", "12.13"), ("12.13", "12.9"))
        shown, rest = choose_cited(segments)
        assert len(shown) == VERSES_SHOWN
        assert [str(r) for r in shown] == ["12.7", "12.9", "12.13"]
        assert [str(r) for r in rest] == ["12.8", "12.10"]

    def test_no_verses(self) -> None:
        assert choose_cited(stretch((), ())) == ([], [])


class TestComposeTalkLesson:
    def test_stretch_with_a_verse_he_names(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        record = composed(generator, stretch((), ("2.47",)))
        assert record.verse_source == "cited"
        assert [str(v.ref) for v in record.verses] == ["2.47"]
        assert record.what_it_means == GOOD_MEANING
        assert record.teacher is not None
        assert record.teacher.paraphrase == GOOD_STRETCH
        assert record.teacher.segment_ids == ("vid123:w000:00000", "vid123:w001:00120")
        assert (record.teacher.start_s, record.teacher.end_s) == (0.0, 260.0)
        assert record.teacher.link.endswith("t=0s")
        assert record.canon_only is False

    def test_the_condensation_sees_every_clip_and_nothing_about_verses(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        compose_talk(generator, stretch((), ("2.47",)))
        condense_prompt, compose_prompt = generator.prompts
        assert condense_prompt.count("(invented passage") == 2
        assert "Invented translation" not in condense_prompt
        assert "Invented translation of 2.47" in compose_prompt
        assert GOOD_STRETCH in compose_prompt

    def test_no_verse_named_and_none_close_gives_passage_and_question_only(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = composed(generator)
        assert (record.verses, record.verse_source, record.what_it_means) == ((), "none", "")
        assert record.question == GOOD_QUESTION
        assert generator.prompts[1].startswith("ASK ABOUT:")

    def test_no_verse_named_but_one_close_in_meaning_is_marked_related(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        record = composed(generator, related="6.30")
        assert record.verse_source == "related"
        assert [str(v.ref) for v in record.verses] == ["6.30"]
        assert record.also_cited == ()

    def test_a_named_verse_is_never_replaced_by_a_suggestion(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        record = composed(generator, stretch(("2.47",)), related="6.30")
        assert (record.verse_source, [str(v.ref) for v in record.verses]) == ("cited", ["2.47"])

    def test_extra_verses_are_listed_not_shown(self) -> None:
        segments = stretch(("12.7", "12.8", "12.9"), ("12.9", "12.10", "12.13"), ("12.13",))
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        record = composed(generator, segments)
        assert [str(v.ref) for v in record.verses] == ["12.7", "12.9", "12.13"]
        assert [str(r) for r in record.also_cited] == ["12.8", "12.10"]

    def test_a_reference_the_canon_lacks_does_not_stop_the_lesson(self) -> None:
        # A transcription slip: there is no verse 2.99.
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), generated())
        record = composed(generator, stretch(("2.99", "2.47"), ("2.99",)))
        assert [str(v.ref) for v in record.verses] == ["2.47"]
        assert record.also_cited == ()
        assert record.verse_source == "cited"

    def test_only_unknown_references_falls_back_to_no_verse(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = composed(generator, stretch(("2.99",)))
        assert (record.verses, record.verse_source) == ((), "none")

    def test_an_unknown_reference_is_not_listed_as_also_cited(self) -> None:
        segments = stretch(("12.7", "12.8", "12.9"), ("12.10", "2.99"))
        record = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), segments)
        assert "2.99" not in [str(r) for r in record.also_cited]
        assert [str(r) for r in record.also_cited] == ["12.10"]

    def test_a_suggested_verse_the_canon_lacks_is_not_used(self) -> None:
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = composed(generator, related="2.99")
        assert (record.verses, record.verse_source) == ((), "none")

    def test_a_stretch_with_no_teaching_is_skipped(self) -> None:
        generator = ScriptedGenerator(paraphrase(usable=False))
        assert compose_talk(generator, stretch(("12.7",))) is None
        assert len(generator.prompts) == 1

    def test_a_condensation_that_never_validates_is_skipped(self) -> None:
        short = paraphrase("Too short.")
        assert compose_talk(ScriptedGenerator(short, short, short)) is None

    def test_a_condensation_retry_is_told_what_was_wrong(self) -> None:
        generator = ScriptedGenerator(
            paraphrase("Too short."), paraphrase(GOOD_STRETCH), question_only()
        )
        composed(generator)
        assert "the teacher passage is 2 words, not 110 to 330" in generator.prompts[1]

    def test_low_confidence_clips_are_left_out(self) -> None:
        segments = [segment("a", start_s=0), segment("b", confidence="low", start_s=120)]
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = composed(generator, segments)
        assert record.teacher is not None
        assert record.teacher.segment_ids == ("a",)

    def test_only_low_confidence_clips_means_no_lesson_and_no_model_call(self) -> None:
        generator = ScriptedGenerator()
        assert compose_talk(generator, [segment("a", confidence="low")]) is None
        assert generator.prompts == []

    def test_invalid_generated_text_is_regenerated_then_refused(self) -> None:
        bad = question_only("Go on a journey?")
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), bad, question_only())
        assert composed(generator).question == GOOD_QUESTION
        with pytest.raises(ComposeError, match="journey"):
            compose_talk(ScriptedGenerator(paraphrase(GOOD_STRETCH), bad, bad, bad))

    def test_the_thought_is_kept_with_the_question(self) -> None:
        record = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()))
        assert (record.thought, record.question) == (GOOD_THOUGHT, GOOD_QUESTION)

    def test_a_missing_or_invalid_thought_is_regenerated_then_refused(self) -> None:
        missing = {"what_it_means": "", "question": GOOD_QUESTION}
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), missing, question_only())
        assert composed(generator).thought == GOOD_THOUGHT
        assert "the thought is empty" in generator.prompts[2]
        asks = {**question_only(), "thought": "Is this a thought?"}
        with pytest.raises(ComposeError, match="not a single statement"):
            compose_talk(ScriptedGenerator(paraphrase(GOOD_STRETCH), asks, asks, asks))

    def test_a_confirmed_thought_is_kept(self) -> None:
        seen: list[str] = []
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        record = composed(generator, thought_check=lambda t, c: seen.append(t))
        assert (record.thought, seen) == (GOOD_THOUGHT, [GOOD_THOUGHT])

    def test_a_doubted_thought_is_rewritten_with_the_reason(self) -> None:
        second = {**question_only(), "thought": "He says a second invented thing."}
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only(), second)
        record = composed(
            generator,
            thought_check=lambda t, c: "he does not say it" if t == GOOD_THOUGHT else None,
        )
        assert record.thought == "He says a second invented thing."
        assert "says something he does not say (he does not say it)" in generator.prompts[2]

    def test_a_thought_never_confirmed_leaves_the_question_alone(self) -> None:
        answers = [question_only() for _ in range(3)]
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), *answers)
        record = composed(generator, thought_check=lambda t, c: "unsupported")
        assert (record.thought, record.question) == ("", GOOD_QUESTION)
        assert generator.answers == []
        assert GOOD_THOUGHT not in as_text(record)

    def test_a_check_that_fails_leaves_the_question_alone(self) -> None:
        def broken(thought: str, condensed: str) -> str | None:
            raise TimeoutError("the judge did not answer")

        answers = [question_only() for _ in range(3)]
        record = composed(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), *answers), thought_check=broken
        )
        assert record.thought == ""

    def test_a_question_the_reader_finds_unclear_is_rewritten(self) -> None:
        seen: list[tuple[str, str]] = []

        def reader(thought: str, question: str, condensed: str) -> str | None:
            seen.append((thought, question))
            return "what friend?" if "friend" in question else None

        generator = ScriptedGenerator(
            paraphrase(GOOD_STRETCH), question_only("What did a friend say?"), question_only()
        )
        record = composed(generator, question_check=reader)
        assert record.question == GOOD_QUESTION
        assert seen[0] == ("He says an invented thing about work.", "What did a friend say?")
        # The rewrite is told what the reader could not follow.
        assert "what friend?" in generator.prompts[-1]

    def test_a_question_no_reader_passes_is_still_sent_with_its_thought(self) -> None:
        answers = [question_only() for _ in range(3)]
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), *answers)
        record = composed(generator, question_check=lambda t, q, c: "unclear")
        assert (record.thought, record.question) == (GOOD_THOUGHT, GOOD_QUESTION)
        assert generator.answers == []

    def test_a_question_check_that_fails_does_not_hold_the_lesson(self) -> None:
        def broken(thought: str, question: str, condensed: str) -> str | None:
            raise TimeoutError("the judge did not answer")

        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only())
        assert composed(generator, question_check=broken).question == GOOD_QUESTION

    def test_a_question_left_without_its_thought_is_read_on_its_own(self) -> None:
        read: list[tuple[str, str]] = []

        def reader(thought: str, question: str, condensed: str) -> str | None:
            read.append((thought, question))
            return "depends on the thought" if "that" in question else None

        generator = ScriptedGenerator(
            paraphrase(GOOD_STRETCH),
            question_only(),
            question_only("What about that do you see?"),
            question_only("What about that do you see?"),
        )
        record = composed(
            generator, thought_check=lambda t, c: "unsupported", question_check=reader
        )
        # Every question was read with no thought before it, and the one sent is the
        # one the reader could follow, though later drafts came after it.
        assert [thought for thought, _ in read] == ["", "", ""]
        assert (record.thought, record.question) == ("", GOOD_QUESTION)
        assert "depends on the thought" in generator.prompts[-1]

    def test_the_opening_line_is_kept_when_confirmed(self) -> None:
        answer = {**question_only(), "about": "He tells an invented story about work."}
        record = composed(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), answer), about_check=lambda a, c: None
        )
        assert record.about == "He tells an invented story about work."
        text = as_text(record)
        assert f"Today's lesson {GENERATED_MARKER}" in text
        assert text.index(record.about) < text.index("Shravanam")

    def test_an_opening_line_the_judge_doubts_is_left_out(self) -> None:
        answer = {**question_only(), "about": "He explains why an invented thing happened."}
        record = composed(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), answer),
            about_check=lambda a, c: "unsupported",
        )
        assert record.about == ""
        assert "Today's lesson" not in as_text(record)

    def test_a_missing_or_overlong_opening_line_is_left_out_without_a_rewrite(self) -> None:
        long = {**question_only(), "about": " ".join(["word"] * 40) + "."}
        for answer in (question_only(), long):
            generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), answer)
            assert composed(generator).about == ""
            assert generator.answers == []

    def test_an_invalid_last_draft_does_not_lose_the_earlier_valid_question(self) -> None:
        bad = question_only("Go on a journey?")
        generator = ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only(), bad, bad)
        record = composed(generator, thought_check=lambda t, c: "unsupported")
        assert (record.thought, record.question) == ("", GOOD_QUESTION)

    def test_provenance_uses_the_stretchs_transcript_version(self) -> None:
        segments = [segment("a", transcript_version="2026-12-28b")]
        record = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()), segments)
        assert record.provenance.transcript_version == "2026-12-28b"
        assert record.provenance.prompt_version == "v-test"


class TestValidateForTalks:
    def test_a_stretch_may_run_longer_than_a_single_clip(self) -> None:
        text = "word " * 300
        assert check_paraphrase(text) != []
        assert check_paraphrase(text, (110, 330)) == []

    def test_question_on_its_own(self) -> None:
        assert check_question(GOOD_QUESTION) == []
        assert check_question("") == ["the question is empty"]
        assert any("single question" in p for p in check_question("Do this."))

    def test_thought_on_its_own(self) -> None:
        assert check_thought(GOOD_THOUGHT) == []
        assert check_thought(" ") == ["the thought is empty"]
        assert any("single statement" in p for p in check_thought("One point. And another."))
        assert any("single statement" in p for p in check_thought("Is it a point?"))
        assert any("over 22 words" in p for p in check_thought("word " * 23 + "end."))
        assert any("banned words: journey" in p for p in check_thought("Life is a journey."))
        assert any("quotation marks" in p for p in check_thought('He says "go".'))


class TestRenderTalkLesson:
    def cited(self) -> LessonRecord:
        return composed(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch((), ("2.47",))
        )

    def test_his_passage_comes_first_then_the_verse(self) -> None:
        text = as_text(self.cited(), total_lessons=190)
        labels = [
            "Where we are",
            "Shravanam (Listening)",
            "Listen: https://www.youtube.com/watch?v=",
            "From Chaganti garu",
            "The verse he refers to",
            "What it means (written for this lesson)",
            "Mananam (Reflection)",
            "A thought and a question (written for this lesson)",
            GOOD_THOUGHT,
            GOOD_QUESTION,
            "Nididhyasanam (Contemplation)",
            CONTEMPLATION_LINE,
        ]
        positions = [text.index(label) for label in labels]
        assert positions == sorted(positions)

    def test_where_we_are_names_the_talk_and_the_minutes(self) -> None:
        text = as_text(self.cited(), total_lessons=190)
        assert "Lesson 7 of 190. Invented talk, part 7, from 0:00 to 4:20." in text

    def test_several_verses_are_each_numbered(self) -> None:
        record = composed(
            ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), stretch(("2.11", "18.66"))
        )
        text = as_text(record)
        assert "The verses he refers to" in text
        assert "Bhagavad Gita 2.11" in text and "Bhagavad Gita 18.66" in text
        assert "Verse and translation: Bhagavad Gita 2.11, 18.66, translated by" in text

    def test_also_cited_verses_are_listed(self) -> None:
        segments = stretch(("12.7", "12.8", "12.9"), ("12.9", "12.10", "12.13"), ("12.13",))
        record = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), generated()), segments)
        assert "He also refers to 12.8, 12.10 in this stretch." in as_text(record)

    def test_a_lesson_with_no_verse_has_no_verse_or_meaning_section(self) -> None:
        record = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()))
        text = as_text(record)
        assert "verse" not in text.replace("Verse and translation", "").lower()
        assert "What it means" not in text
        for heading in ("Shravanam (Listening)", "Mananam (Reflection)", NIDIDHYASANAM):
            assert heading in text
        assert "Verse and translation" not in text
        assert "Passage: Sri Test Teacher" in text
        assert as_html(record).count("written for this lesson") == 1

    def test_the_thought_leads_the_question_in_italics(self) -> None:
        page = as_html(self.cited())
        assert f"<p><em>{GOOD_THOUGHT}</em></p>\n<p>{GOOD_QUESTION}</p>" in page
        assert page.count("<em>") == 1

    def test_a_record_without_a_thought_shows_the_question_alone(self) -> None:
        # Records written before the thought existed must still render.
        old = LessonRecord.model_validate({**self.cited().model_dump(), "thought": ""})
        text = as_text(old)
        assert "A question (written for this lesson)" in text
        assert "A thought and a question" not in text and GOOD_THOUGHT not in text
        assert "<em>" not in as_html(old)

    def test_subject_lines(self) -> None:
        # No verse number in the subject, even when he names one (owner, 2026-12-31).
        assert subject(self.cited()) == "Gita lesson 7"
        none = composed(ScriptedGenerator(paraphrase(GOOD_STRETCH), question_only()))
        assert subject(none) == "Gita lesson 7"

    def test_related_label_text(self) -> None:
        assert "chosen by the system" in RELATED_LABEL


class TestRelatedVerse:
    def vec(self, *values: float) -> list[float]:
        return list(values)

    def sets(self) -> tuple[Corpus, EmbeddingSet]:
        passages = EmbeddingSet(
            ["a", "b", "c"],
            ["h"] * 3,
            normalise(np.array([[1, 0, 0], [0.9, 0.1, 0], [0, 0, 1]], dtype=np.float32)),
        )
        verses = EmbeddingSet(
            ["2.47", "12.13"],
            ["h"] * 2,
            normalise(np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float32)),
        )
        corpus = Corpus([segment("a"), segment("b"), segment("c")], passages)
        return corpus, verses

    def test_the_closest_verse_to_the_whole_stretch(self) -> None:
        corpus, verses = self.sets()
        found = related_verse(["a", "b"], corpus=corpus, verse_embeddings=verses, threshold=0.5)
        assert found is not None
        assert (found[0], found[1] > 0.99) == (VerseRef.parse("2.47"), True)

    def test_nothing_close_enough(self) -> None:
        corpus, verses = self.sets()
        assert related_verse(["c"], corpus=corpus, verse_embeddings=verses, threshold=0.5) is None

    def test_unknown_clips_are_ignored(self) -> None:
        corpus, verses = self.sets()
        assert related_verse(["zzz"], corpus=corpus, verse_embeddings=verses, threshold=0.0) is None
        found = related_verse(["zzz", "a"], corpus=corpus, verse_embeddings=verses, threshold=0.5)
        assert found is not None
