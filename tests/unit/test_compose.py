"""Composition: validation, the lesson builder, rendering, and the generator adapter.

All text is invented.
"""

import time
from typing import Any

import pytest

from gita.compose.generate import ATTEMPTS, GenerationError, VertexGenerator
from gita.compose.lesson import ComposeError, compose_lesson, render_prompt
from gita.compose.render import (
    CONTEMPLATION_LINE,
    GENERATED_MARKER,
    canon_only_line,
    mmss,
    subject,
    where_we_are,
)
from gita.compose.validate import (
    HARD_BANNED,
    banned_words_in,
    check_generated,
    check_paraphrase,
    has_quotation_marks,
    sentence_count,
)
from tests.support.lessons import (
    GOOD_MEANING,
    GOOD_PARAPHRASE,
    GOOD_QUESTION,
    PROMPTS,
    ScriptedGenerator,
    as_html,
    as_text,
    compose,
    generated,
    match_for,
    paraphrase,
    segment,
    verse,
)


class TestValidate:
    def test_good_parts_have_no_problems(self) -> None:
        assert check_generated(GOOD_MEANING, GOOD_QUESTION) == []
        assert check_paraphrase(GOOD_PARAPHRASE) == []

    @pytest.mark.parametrize(
        ("text", "count"),
        [
            ("One. Two. Three.", 3),
            ("Is it? Yes!", 2),
            ("No full stop", 1),
            ("", 0),
            ("Wait... really?", 2),
        ],
    )
    def test_sentence_count(self, text: str, count: int) -> None:
        assert sentence_count(text) == count

    @pytest.mark.parametrize("word", HARD_BANNED)
    def test_every_banned_word_is_caught(self, word: str) -> None:
        assert banned_words_in(f"This will {word} you.") == [word]

    def test_banned_words_match_inflections_but_not_lookalikes(self) -> None:
        assert banned_words_in("It transforms and awakens.") == ["transform", "awaken"]
        assert banned_words_in("The secretary manifested nothing.") == ["manifest"]
        assert banned_words_in("A plain sentence about duty.") == []

    @pytest.mark.parametrize("mark", ['"', "\u201c", "\u201d", "\u00ab"])
    def test_double_quotation_marks_are_caught(self, mark: str) -> None:
        assert has_quotation_marks(f"He said {mark}this")

    def test_apostrophes_are_allowed(self) -> None:
        assert not has_quotation_marks("One's own duty isn't another's.")

    @pytest.mark.parametrize(
        ("meaning", "expected"),
        [
            ("", "what it means is empty"),
            ("Only one sentence here.", "1 sentences, not 2 to 4"),
            ("One. Two. Three. Four. Five.", "5 sentences, not 2 to 4"),
            ("First. " + "word " * 120 + "end.", "over 110 words"),
            ('It says "act". That is all.', "contains quotation marks"),
            ("This is a journey. It goes on.", "banned words: journey"),
        ],
    )
    def test_problems_with_what_it_means(self, meaning: str, expected: str) -> None:
        assert any(expected in problem for problem in check_generated(meaning, GOOD_QUESTION))

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("", "the question is empty"),
            ("Notice your duty today.", "not a single question"),
            ("What is duty? What is action?", "not a single question"),
            ("What " + "word " * 30 + "is it?", "over 25 words"),
            ("What will awaken in you?", "banned words: awaken"),
            ('What does "act" ask?', "contains quotation marks"),
        ],
    )
    def test_problems_with_the_question(self, question: str, expected: str) -> None:
        assert any(expected in problem for problem in check_generated(GOOD_MEANING, question))

    def test_paraphrase_length_and_quotes(self) -> None:
        assert any("words, not 80 to 220" in p for p in check_paraphrase("Too short."))
        assert any("words, not 80 to 220" in p for p in check_paraphrase("word " * 300))
        assert any("quotation" in p for p in check_paraphrase(GOOD_PARAPHRASE + ' "x"'))

    def test_the_teachers_own_words_may_be_on_the_banned_list(self) -> None:
        assert check_paraphrase(GOOD_PARAPHRASE + " He calls it a secret.") == []


class TestRenderPrompt:
    def test_fills_placeholders(self) -> None:
        assert render_prompt("A {x} and {y}.", x="one", y="two") == "A one and two."

    def test_inserted_text_is_never_treated_as_a_placeholder(self) -> None:
        assert render_prompt("{passage} | {other}", passage="{other}", other="X") == "{other} | X"

    def test_a_value_with_no_placeholder_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="no placeholder for teacher"):
            render_prompt("only {passage}", passage="p", teacher="t")


class TestComposeLesson:
    def test_lesson_with_a_teacher_passage(self) -> None:
        generator = ScriptedGenerator(paraphrase(), generated())
        record = compose(generator)
        assert record.what_it_means == GOOD_MEANING
        assert record.question == GOOD_QUESTION
        assert record.teacher is not None
        assert record.teacher.paraphrase == GOOD_PARAPHRASE
        assert record.teacher.segment_ids == ("vid123:w007:00830",)
        assert record.teacher.link.endswith("v=vid123&t=830s")
        assert record.canon_only is False
        assert (record.lesson_no, str(record.lesson_date)) == (3, "2026-12-29")

    def test_the_paraphrase_prompt_holds_the_passage_and_nothing_about_the_verse(self) -> None:
        generator = ScriptedGenerator(paraphrase(), generated())
        compose(generator)
        paraphrase_prompt, compose_prompt = generator.prompts
        assert "he talks about duty at length" in paraphrase_prompt
        assert "Invented translation" not in paraphrase_prompt
        assert "Invented translation of 2.47" in compose_prompt
        assert GOOD_PARAPHRASE in compose_prompt

    def test_provenance_is_recorded(self) -> None:
        record = compose(ScriptedGenerator(paraphrase(), generated()))
        assert record.provenance.model_dump() == {
            "model_id": "test-model",
            "prompt_version": "v-test",
            "canon_commit": "abc1234def",
            "transcript_version": "test",
        }

    def test_transcript_version_is_that_of_the_passage_used(self) -> None:
        verses = [verse()]
        segments = {
            "old": segment("old", transcript_version="2026-01"),
            "new": segment("new", transcript_version="2026-12"),
        }
        generator = ScriptedGenerator(paraphrase(usable=False), paraphrase(), generated())
        record = compose(generator, verses, match_for(verses, "old", "new"), segments)
        assert record.teacher is not None and record.teacher.segment_ids == ("new",)
        assert record.provenance.transcript_version == "2026-12"

    def test_a_canon_only_lesson_records_that_it_used_no_transcript(self) -> None:
        record = compose(ScriptedGenerator(generated()), match=match_for([verse()]))
        assert record.provenance.transcript_version == "none"

    def test_a_retry_is_told_what_was_wrong_with_the_draft(self) -> None:
        generator = ScriptedGenerator(
            paraphrase(), generated(question="Go on a journey?"), generated()
        )
        compose(generator)
        first, retry = generator.prompts[1], generator.prompts[2]
        assert "REJECTED" not in first
        assert retry.startswith(first)
        assert "the question uses banned words: journey" in retry
        assert "question: Go on a journey?" in retry

    def test_a_paraphrase_retry_is_told_what_was_wrong(self) -> None:
        generator = ScriptedGenerator(paraphrase("Too short."), paraphrase(), generated())
        record = compose(generator)
        assert record.teacher is not None
        assert "the teacher passage is 2 words, not 80 to 220" in generator.prompts[1]
        assert "REJECTED DRAFT:\nToo short." in generator.prompts[1]

    @pytest.mark.parametrize("refs", [("2.47", "3.1"), ("2.48", "2.47"), ("2.47", "2.49")])
    def test_verses_must_be_consecutive_in_one_chapter(self, refs: tuple[str, ...]) -> None:
        verses = [verse(r) for r in refs]
        with pytest.raises(ValueError, match="consecutive"):
            compose(ScriptedGenerator(), verses, match_for(verses))

    def test_each_lesson_gets_its_own_id(self) -> None:
        first = compose(ScriptedGenerator(paraphrase(), generated()))
        second = compose(ScriptedGenerator(paraphrase(), generated()))
        assert first.lesson_id != second.lesson_id
        assert len(first.lesson_id) == 32

    def test_invalid_generated_text_is_regenerated(self) -> None:
        generator = ScriptedGenerator(
            paraphrase(), generated(meaning="Only one sentence."), generated()
        )
        assert compose(generator).what_it_means == GOOD_MEANING
        assert len(generator.prompts) == 3

    def test_gives_up_after_two_regenerations(self) -> None:
        bad = generated(question="Go on a journey?")
        generator = ScriptedGenerator(paraphrase(), bad, bad, bad)
        with pytest.raises(ComposeError, match="failed validation after 3 tries.*journey"):
            compose(generator)

    def test_an_unusable_passage_falls_back_to_the_next_candidate(self) -> None:
        verses = [verse()]
        segments = {"a": segment("a"), "b": segment("b")}
        generator = ScriptedGenerator(paraphrase(usable=False), paraphrase(), generated())
        record = compose(generator, verses, match_for(verses, "a", "b"), segments)
        assert record.teacher is not None
        assert record.teacher.segment_ids == ("b",)

    def test_a_paraphrase_that_never_validates_gives_a_canon_only_lesson(self) -> None:
        short = paraphrase("Too short.")
        generator = ScriptedGenerator(short, short, short, generated())
        record = compose(generator)
        assert (record.teacher, record.canon_only) == (None, True)

    def test_at_most_two_passages_are_tried(self) -> None:
        verses = [verse()]
        segments = {name: segment(name) for name in "abc"}
        no = paraphrase(usable=False)
        generator = ScriptedGenerator(no, no, generated())
        record = compose(generator, verses, match_for(verses, "a", "b", "c"), segments)
        assert record.canon_only is True
        assert len(generator.prompts) == 3

    def test_several_verses_in_one_lesson(self) -> None:
        verses = [verse("2.47"), verse("2.48")]
        generator = ScriptedGenerator(paraphrase(), generated())
        record = compose(generator, verses, match_for(verses, "vid123:w007:00830"))
        assert [str(v.ref) for v in record.verses] == ["2.47", "2.48"]
        assert "2.47, 2.48" in generator.prompts[1]
        assert "Invented translation of 2.48" in generator.prompts[1]

    def test_the_match_must_be_for_the_lessons_verses(self) -> None:
        with pytest.raises(ValueError, match="different verses"):
            compose(ScriptedGenerator(), [verse("2.47")], match_for([verse("2.48")]))

    def test_a_lesson_needs_a_verse(self) -> None:
        with pytest.raises(ValueError, match="at least one verse"):
            compose_lesson(
                lesson_no=1,
                lesson_date=compose(ScriptedGenerator(paraphrase(), generated())).lesson_date,
                verses=[],
                match=match_for([verse()]),
                segment_for=lambda segment_id: None,
                prompts=PROMPTS,
                generator=ScriptedGenerator(),
                model_id="m",
                canon_commit="abc1234",
            )


class TestRender:
    def with_teacher(self) -> Any:
        return compose(ScriptedGenerator(paraphrase(), generated()))

    def canon_only(self) -> Any:
        return compose(ScriptedGenerator(generated()), match=match_for([verse()]))

    def test_sections_in_order(self) -> None:
        text = as_text(self.with_teacher())
        labels = [
            "Where we are",
            "Shravanam (Listening)",
            "Listen: https://www.youtube.com/watch?v=vid123&t=830s",
            "The verse\n",
            "What it means (written for this lesson)",
            "From Chaganti garu",
            "Mananam (Reflection)",
            "A question (written for this lesson)",
            "Nididhyasanam (Contemplation)",
            CONTEMPLATION_LINE,
            "Verse and translation:",
        ]
        positions = [text.index(label) for label in labels]
        assert positions == sorted(positions)

    def test_where_we_are_gives_position_without_percentages(self) -> None:
        line = where_we_are(self.with_teacher())
        assert line == ("Chapter 2 of 18, Sāṅkhya Yoga (Transcendental knowledge). Verse 47 of 72.")
        assert "%" not in line

    def test_where_we_are_for_several_verses(self) -> None:
        verses = [verse("2.47"), verse("2.48")]
        record = compose(ScriptedGenerator(generated()), verses, match_for(verses))
        assert "Verses 47 to 48 of 72." in where_we_are(record)
        assert subject(record) == "Gita 2.47 to 48"

    def test_footer_cites_translator_canon_and_passage(self) -> None:
        text = as_text(self.with_teacher())
        assert "translated by Test Translator (gita/gita, version abc1234)." in text
        assert text.rstrip().endswith(
            'Passage: Sri Test Teacher, "Invented talk, part 7", from 13:50.'
        )

    def test_canon_only_lesson_says_so_and_cites_no_passage(self) -> None:
        text = as_text(self.canon_only())
        assert canon_only_line("Chaganti garu") in text
        assert "Passage:" not in text
        assert "Listen:" not in text
        assert "<a href" not in as_html(self.canon_only())

    def test_html_escapes_text_and_links_the_source(self) -> None:
        record = compose(
            ScriptedGenerator(paraphrase(), generated(meaning="A < B holds. And C & D too."))
        )
        page = as_html(record)
        assert "A &lt; B holds. And C &amp; D too." in page
        link = '<a href="https://www.youtube.com/watch?v=vid123&amp;t=830s">'
        assert page.count(link) == 1
        assert page.index("Shravanam (Listening)") < page.index(link) < page.index("The verse")
        assert f"{link}Listen to this stretch of the talk, from 13:50</a>" in page
        assert page.count(GENERATED_MARKER) == 2

    def test_subject_and_time_format(self) -> None:
        assert subject(self.with_teacher()) == "Gita 2.47"
        assert (mmss(830), mmss(59), mmss(3725)) == ("13:50", "0:59", "1:02:05")


class FakeResponse:
    def __init__(self, text: str | None) -> None:
        self.text = text


class FakeModels:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.requests: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> object:
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, *outcomes: object) -> None:
        self.models = FakeModels(list(outcomes))


class TestVertexGenerator:
    @pytest.fixture
    def sleeps(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        recorded: list[float] = []
        monkeypatch.setattr(time, "sleep", recorded.append)
        return recorded

    def test_sends_the_prompt_and_schema_and_returns_the_object(self, sleeps: list[float]) -> None:
        client = FakeClient(FakeResponse('{"question": "Why?"}'))
        result = VertexGenerator(client, "gen-model").generate("the prompt", {"type": "OBJECT"})
        assert result == {"question": "Why?"}
        (request,) = client.models.requests
        assert (request["model"], request["contents"]) == ("gen-model", "the prompt")
        assert request["config"].response_mime_type == "application/json"
        # Reasoning is capped: unbounded, a real request ran for twenty minutes.
        assert request["config"].thinking_config.thinking_budget == 2048

    def test_a_model_that_wants_a_thinking_level_gets_one(self, sleeps: list[float]) -> None:
        # Newer models refuse a token budget and ask for a level instead.
        refusal = RuntimeError("Thinking budget is not supported. Use thinking level instead.")
        client = FakeClient(refusal, FakeResponse('{"a": 1}'), FakeResponse('{"b": 2}'))
        generator = VertexGenerator(client, "newer-model")
        assert generator.generate("p", {}) == {"a": 1}
        first, second = client.models.requests
        assert first["config"].thinking_config.thinking_budget == 2048
        assert second["config"].thinking_config.thinking_budget is None
        assert second["config"].thinking_config.thinking_level is not None
        assert sleeps == []
        # It remembers, so later requests do not pay for the refusal again.
        assert generator.generate("p", {}) == {"b": 2}
        assert client.models.requests[2]["config"].thinking_config.thinking_level is not None

    def test_recovers_from_errors_empty_text_and_non_objects(self, sleeps: list[float]) -> None:
        client = FakeClient(RuntimeError("busy"), FakeResponse("[1, 2]"), FakeResponse('{"a": 1}'))
        assert VertexGenerator(client, "m").generate("p", {}) == {"a": 1}
        assert sleeps == [5, 10]

    def test_gives_up_after_the_last_attempt(self, sleeps: list[float]) -> None:
        client = FakeClient(*(FakeResponse(None) for _ in range(ATTEMPTS)))
        with pytest.raises(GenerationError, match="no result after"):
            VertexGenerator(client, "m").generate("p", {})
        assert len(client.models.requests) == ATTEMPTS
