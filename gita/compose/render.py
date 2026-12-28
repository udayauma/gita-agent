"""Render a lesson record as plain text and as a simple HTML email.

Labels and fixed lines are from docs/content_spec.md section 7.5. The two generated
sections carry the marker that tells the reader the model wrote them (M-8); the verse
and the teacher's passage carry none, because they are sources.
"""

import html
from collections.abc import Mapping

from gita.canon.chapters import CHAPTERS
from gita.models import LessonRecord

GENERATED_MARKER = "(written for this lesson)"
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
        shown = ", ".join(str(verse.ref) for verse in record.verses)
        return f"Gita lesson {record.lesson_no}" + (f": {shown}" if shown else "")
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
        footer.append(
            f'Passage: {teacher_name}, "{title}", from {mmss(record.teacher.start_s)}. '
            f"Listen: {record.teacher.link}"
        )
    return footer


def _sections(
    record: LessonRecord,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
    total_lessons: int | None = None,
) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]]
    if record.verse_source == "subject":
        # Verse-led: the verse first, then what he says about it if anything.
        sections = [
            ("Where we are", [where_we_are(record)]),
            ("The verse", _verse_lines(record, numbered=False)),
            (f"What it means {GENERATED_MARKER}", [record.what_it_means]),
        ]
        if record.teacher is None:
            sections.append((f"From {honorific}", [canon_only_line(honorific)]))
        else:
            sections.append((f"From {honorific}", [record.teacher.paraphrase]))
    else:
        # Talk-led: his passage first, then the verse if one is shown (mvp_spec 6.7).
        assert record.teacher is not None
        sections = [
            ("Where we are", [where_in_the_talk(record, video_titles, total_lessons)]),
            (f"From {honorific}", [record.teacher.paraphrase]),
        ]
        if record.verses:
            sections.append((verse_label(record), _verse_lines(record, numbered=True)))
            sections.append((f"What it means {GENERATED_MARKER}", [record.what_it_means]))
    sections.append((f"A question to carry {GENERATED_MARKER}", [record.question]))
    sections.append(("", _footer(record, teacher_name, video_titles)))
    return sections


def render_text(
    record: LessonRecord,
    *,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
    total_lessons: int | None = None,
) -> str:
    blocks: list[str] = []
    for label, lines in _sections(record, honorific, teacher_name, video_titles, total_lessons):
        body = "\n\n".join(lines)
        blocks.append(f"{label.upper()}\n\n{body}" if label else "-" * 40 + f"\n{body}")
    return "\n\n\n".join(blocks) + "\n"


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
    for label, lines in _sections(record, honorific, teacher_name, video_titles, total_lessons):
        if label:
            parts.append(
                '<h2 style="font-size:13px;letter-spacing:.06em;text-transform:uppercase;'
                f'color:#777;margin:2em 0 .6em">{html.escape(label)}</h2>'
            )
            for line in lines:
                parts.append(f"<p>{html.escape(line).replace(chr(10), '<br>')}</p>")
        else:
            parts.append('<hr style="border:0;border-top:1px solid #ccc;margin:2em 0 1em">')
            for line in lines:
                parts.append(
                    f'<p style="font-size:13px;color:#666">{_linkify(html.escape(line))}</p>'
                )
    parts.append("</div>")
    return "\n".join(parts)


def _linkify(escaped: str) -> str:
    marker = "Listen: "
    if marker not in escaped:
        return escaped
    before, url = escaped.split(marker, 1)
    return f'{before}{marker}<a href="{url}">{url}</a>'
