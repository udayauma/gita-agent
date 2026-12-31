"""Render a lesson record as plain text and as a simple HTML email.

A lesson is laid out as the three steps of Vedantic learning (docs/mvp_spec.md section 2):
Shravanam, listening to the teacher and the verse; Mananam, turning it over with a
question; Nididhyasanam, sitting quietly with it. The generated parts carry the
marker that tells the reader the model wrote them (M-8); the verse, the teacher's
passage and the fixed closing line carry none.
"""

import html
from collections.abc import Mapping
from dataclasses import dataclass

from gita.canon.chapters import CHAPTERS
from gita.models import LessonRecord

GENERATED_MARKER = "(written for this lesson)"
SHRAVANAM = "Shravanam (Listening)"
MANANAM = "Mananam (Reflection)"
NIDIDHYASANAM = "Nididhyasanam (Contemplation)"
# The same every day and not written by the model, so it carries no marker.
CONTEMPLATION_LINE = "Sit quietly for a few minutes with what stayed with you from today's lesson."
LISTEN = "Listen: "


@dataclass(frozen=True)
class Part:
    """A labelled piece inside a section; the label is empty when the heading says enough."""

    label: str
    lines: list[str]
    # How many of the leading lines are a lead-in, shown in italics in the email.
    lead: int = 0


@dataclass(frozen=True)
class Section:
    """One heading of the lesson. An empty heading is the footer."""

    heading: str
    parts: list[Part]
    link: str = ""


CANON_SOURCE = "gita/gita"


def mmss(seconds: float) -> str:
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def where_we_are(record: LessonRecord) -> str:
    first, last = record.verses[0].ref, record.verses[-1].ref
    chapter = CHAPTERS[first.chapter - 1]
    verses = f"verse {first.verse}" if first == last else f"verses {first.verse} to {last.verse}"
    return (
        f"Chapter {chapter.number} of 18, {chapter.name} ({chapter.meaning}). "
        f"{verses.capitalize()} of {chapter.verses}."
    )


RELATED_LABEL = "A verse on the same theme (chosen by the system; he does not name it here)"


def where_in_the_talk(
    record: LessonRecord, video_titles: Mapping[str, str], total_lessons: int | None
) -> str:
    """Position for a talk-led lesson: which talk, which minutes, which lesson."""
    assert record.teacher is not None
    title = video_titles.get(record.teacher.video_id, record.teacher.video_id)
    place = f"Lesson {record.lesson_no}"
    if total_lessons:
        place += f" of {total_lessons}"
    span = f"from {mmss(record.teacher.start_s)}"
    if record.teacher.end_s is not None:
        span += f" to {mmss(record.teacher.end_s)}"
    return f"{place}. {title}, {span}."


def verse_label(record: LessonRecord) -> str:
    if record.verse_source == "related":
        return RELATED_LABEL
    if record.verse_source == "cited":
        return "The verse he refers to" if len(record.verses) == 1 else "The verses he refers to"
    return "The verse"


def canon_only_line(honorific: str) -> str:
    return (
        f"{honorific}'s recordings do not take up this verse directly, so today's "
        "lesson stays with the text itself."
    )


def subject(record: LessonRecord) -> str:
    if record.verse_source != "subject":
        # A talk-led lesson is about a stretch of his talk, not a verse, so the subject
        # carries no verse number; the verse is named inside Shravanam when there is one.
        return f"Gita lesson {record.lesson_no}"
    first, last = record.verses[0].ref, record.verses[-1].ref
    span = str(first) if first == last else f"{first} to {last.verse}"
    return f"Gita {span}"


def _verse_lines(record: LessonRecord, numbered: bool) -> list[str]:
    lines: list[str] = []
    for verse in record.verses:
        if numbered:
            lines.append(f"Bhagavad Gita {verse.ref}")
        # Canon text is shown exactly as stored: no trimming, no tidying (M-5).
        lines += [verse.sanskrit, verse.transliteration, verse.translation]
    if record.also_cited:
        others = ", ".join(str(ref) for ref in record.also_cited)
        lines.append(f"He also refers to {others} in this stretch.")
    return lines


def _footer(record: LessonRecord, teacher_name: str, video_titles: Mapping[str, str]) -> list[str]:
    footer: list[str] = []
    if record.verses:
        refs = [verse.ref for verse in record.verses]
        consecutive = all(
            b.chapter == a.chapter and b.verse == a.verse + 1
            for a, b in zip(refs, refs[1:], strict=False)
        )
        if len(refs) == 1:
            span = str(refs[0])
        elif consecutive:
            span = f"{refs[0]} to {refs[-1].verse}"
        else:
            span = ", ".join(str(ref) for ref in refs)
        footer.append(
            f"Verse and translation: Bhagavad Gita {span}, translated by "
            f"{record.verses[0].translator} ({CANON_SOURCE}, version "
            f"{record.provenance.canon_commit[:7]})."
        )
    if record.teacher is not None:
        title = video_titles.get(record.teacher.video_id, record.teacher.video_id)
        footer.append(f'Passage: {teacher_name}, "{title}", from {mmss(record.teacher.start_s)}.')
    return footer


def _reflection(record: LessonRecord) -> Part:
    """Mananam's generated lines: his point in one line, when there is one, then the question."""
    if record.thought:
        return Part(
            f"A thought and a question {GENERATED_MARKER}",
            [record.thought, record.question],
            lead=1,
        )
    return Part(f"A question {GENERATED_MARKER}", [record.question])


def _sections(
    record: LessonRecord,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
    total_lessons: int | None = None,
) -> list[Section]:
    meaning = Part(f"What it means {GENERATED_MARKER}", [record.what_it_means])
    listening: list[Part]
    if record.verse_source == "subject":
        # Verse-led: the verse first, then what he says about it if anything.
        position = where_we_are(record)
        his_words = (
            canon_only_line(honorific) if record.teacher is None else record.teacher.paraphrase
        )
        listening = [
            Part("The verse", _verse_lines(record, numbered=False)),
            meaning,
            Part(f"From {honorific}", [his_words]),
        ]
    else:
        # Talk-led: his passage first, then the verse if one is shown (mvp_spec 6.7).
        assert record.teacher is not None
        position = where_in_the_talk(record, video_titles, total_lessons)
        listening = [Part(f"From {honorific}", [record.teacher.paraphrase])]
        if record.verses:
            listening.append(Part(verse_label(record), _verse_lines(record, numbered=True)))
            listening.append(meaning)
    # The link opens the video where the stretch begins, so it leads the listening.
    link = record.teacher.link if record.teacher is not None else ""
    opening = [Part("", [position])]
    if record.about:
        opening.append(Part(f"Today's lesson {GENERATED_MARKER}", [record.about]))
    return [
        Section("Where we are", opening),
        Section(SHRAVANAM, listening, link=link),
        Section(MANANAM, [_reflection(record)]),
        Section(NIDIDHYASANAM, [Part("", [CONTEMPLATION_LINE])]),
        Section("", [Part("", _footer(record, teacher_name, video_titles))]),
    ]


def render_text(
    record: LessonRecord,
    *,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
    total_lessons: int | None = None,
) -> str:
    blocks: list[str] = []
    for section in _sections(record, honorific, teacher_name, video_titles, total_lessons):
        pieces: list[str] = []
        if section.link:
            pieces.append(f"{LISTEN}{section.link}")
        for part in section.parts:
            body = "\n\n".join(part.lines)
            pieces.append(f"{part.label}\n\n{body}" if part.label else body)
        if section.heading:
            underline = "=" * len(section.heading)
            blocks.append("\n\n".join([f"{section.heading}\n{underline}", *pieces]))
        else:
            blocks.append("\n".join(["-" * 40, "\n\n".join(pieces)]))
    return "\n\n\n".join(blocks) + "\n"


# Titles are bold and in ordinary case; the owner found capitals distracting (2026-12-29).
HEADING_STYLE = (
    "font-size:19px;font-weight:bold;color:#222;"
    "border-bottom:1px solid #ddd;padding-bottom:.3em;margin:2.2em 0 .8em"
)
LABEL_STYLE = "font-size:15px;font-weight:bold;color:#555;margin:1.5em 0 .4em"


def render_html(
    record: LessonRecord,
    *,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
    total_lessons: int | None = None,
) -> str:
    parts = [
        '<div style="max-width:36em;margin:0 auto;font-family:Georgia,serif;'
        'font-size:17px;line-height:1.55;color:#222">'
    ]
    for section in _sections(record, honorific, teacher_name, video_titles, total_lessons):
        if not section.heading:
            parts.append('<hr style="border:0;border-top:1px solid #ccc;margin:2em 0 1em">')
            for part in section.parts:
                for line in part.lines:
                    parts.append(f'<p style="font-size:13px;color:#666">{html.escape(line)}</p>')
            continue
        parts.append(f'<h2 style="{HEADING_STYLE}">{html.escape(section.heading)}</h2>')
        if section.link:
            assert record.teacher is not None
            parts.append(
                f'<p><a href="{html.escape(section.link)}">Listen to this stretch of the talk, '
                f"from {mmss(record.teacher.start_s)}</a></p>"
            )
        for part in section.parts:
            if part.label:
                parts.append(f'<h3 style="{LABEL_STYLE}">{html.escape(part.label)}</h3>')
            for index, line in enumerate(part.lines):
                shown = html.escape(line).replace(chr(10), "<br>")
                parts.append(f"<p><em>{shown}</em></p>" if index < part.lead else f"<p>{shown}</p>")
    parts.append("</div>")
    return "\n".join(parts)
