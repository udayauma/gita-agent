"""Checks every generated part must pass before a lesson can exist.

Between the model and the learner there is no human, so these checks are the only
reviewer (docs/content_spec.md section 5.4). They are deliberately mechanical: each is
a rule a test can state, not a judgement.
"""

import re

# Words that carry a claim a lesson must not make (product spec 6.4). They may appear
# in a translation or in the teacher's own words; they may not appear in what the
# model writes about them.
HARD_BANNED = (
    "journey",
    "unlock",
    "empower",
    "transform",
    "awaken",
    "manifest",
    "secret",
    "ancient wisdom",
    "life-changing",
    "unleash",
)

QUOTATION_MARKS = '"\u201c\u201d\u201e\u00ab\u00bb'

MEANING_SENTENCES = (2, 4)
MEANING_MAX_WORDS = 110
# The question is carried through a day, so it is kept short enough to remember.
QUESTION_MAX_WORDS = 25
# The thought that leads into the question is one line, not a second passage.
THOUGHT_MAX_WORDS = 22
ABOUT_MAX_WORDS = 30
PARAPHRASE_WORDS = (80, 220)
# A talk-led lesson condenses two to four clips, so it may run longer.
STRETCH_WORDS = (110, 330)

_SENTENCE_END = re.compile(r"[.!?]+(?:\s+|$)")


def sentence_count(text: str) -> int:
    return len([part for part in _SENTENCE_END.split(text.strip()) if part.strip()])


def word_count(text: str) -> int:
    return len(text.split())


# Endings a banned word may take and still be the same word ("transforms",
# "awakening", "manifestation"). Anything else is a different word ("secretary").
_INFLECTIONS = r"(?:s|es|ed|ing|ings|ly|ment|ation|ations|ative|ational|er|ers)?"


def banned_words_in(text: str) -> list[str]:
    lowered = text.lower()
    return [
        word
        for word in HARD_BANNED
        if re.search(rf"\b{re.escape(word)}{_INFLECTIONS}\b", lowered) is not None
    ]


def has_quotation_marks(text: str) -> bool:
    return any(mark in text for mark in QUOTATION_MARKS)


def _common(label: str, text: str) -> list[str]:
    problems: list[str] = []
    if has_quotation_marks(text):
        problems.append(f"{label} contains quotation marks")
    banned = banned_words_in(text)
    if banned:
        problems.append(f"{label} uses banned words: {', '.join(banned)}")
    return problems


def check_generated(what_it_means: str, question: str) -> list[str]:
    """Problems with the two generated parts; an empty list means they may be used."""
    problems: list[str] = []
    meaning = what_it_means.strip()
    if not meaning:
        problems.append("what it means is empty")
    else:
        sentences = sentence_count(meaning)
        if not MEANING_SENTENCES[0] <= sentences <= MEANING_SENTENCES[1]:
            problems.append(f"what it means has {sentences} sentences, not 2 to 4")
        if word_count(meaning) > MEANING_MAX_WORDS:
            problems.append(f"what it means is over {MEANING_MAX_WORDS} words")
        problems += _common("what it means", meaning)
    problems += check_question(question)
    return problems


def check_question(question: str) -> list[str]:
    """Problems with a question on its own, for a lesson that shows no verse."""
    asked = question.strip()
    if not asked:
        return ["the question is empty"]
    problems: list[str] = []
    if not asked.endswith("?") or sentence_count(asked) != 1:
        problems.append("the question is not a single question")
    if word_count(asked) > QUESTION_MAX_WORDS:
        problems.append(f"the question is over {QUESTION_MAX_WORDS} words")
    return problems + _common("the question", asked)


def check_thought(thought: str) -> list[str]:
    """Problems with the one-line thought that leads into the question."""
    said = thought.strip()
    if not said:
        return ["the thought is empty"]
    problems: list[str] = []
    if said.endswith("?") or sentence_count(said) != 1:
        problems.append("the thought is not a single statement")
    if word_count(said) > THOUGHT_MAX_WORDS:
        problems.append(f"the thought is over {THOUGHT_MAX_WORDS} words")
    return problems + _common("the thought", said)


def check_about(about: str) -> list[str]:
    """Problems with the line that says what today's stretch of the talk is about."""
    said = about.strip()
    if not said:
        return ["the opening line is empty"]
    problems: list[str] = []
    if said.endswith("?") or sentence_count(said) != 1:
        problems.append("the opening line is not a single statement")
    if word_count(said) > ABOUT_MAX_WORDS:
        problems.append(f"the opening line is over {ABOUT_MAX_WORDS} words")
    return problems + _common("the opening line", said)


def check_paraphrase(paraphrase: str, limits: tuple[int, int] = PARAPHRASE_WORDS) -> list[str]:
    """Problems with the condensed teacher passage.

    Banned words are not checked here: this is his voice, and if he said "secret"
    the condensation may too.
    """
    problems: list[str] = []
    text = paraphrase.strip()
    words = word_count(text)
    if not limits[0] <= words <= limits[1]:
        problems.append(f"the teacher passage is {words} words, not {limits[0]} to {limits[1]}")
    if has_quotation_marks(text):
        problems.append("the teacher passage contains quotation marks")
    return problems
