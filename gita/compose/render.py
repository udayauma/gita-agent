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


def canon_only_line(honorific: str) -> str:
    return (
        f"{honorific}'s recordings do not take up this verse directly, so today's "
        "lesson stays with the text itself."
    )


def subject(record: LessonRecord) -> str:
    first, last = record.verses[0].ref, record.verses[-1].ref
    span = str(first) if first == last else f"{first} to {last.verse}"
    return f"Gita {span}"


def _sections(
    record: LessonRecord, honorific: str, teacher_name: str, video_titles: Mapping[str, str]
) -> list[tuple[str, list[str]]]:
    verse_lines: list[str] = []
    for verse in record.verses:
        # Canon text is shown exactly as stored: no trimming, no tidying (M-5).
        verse_lines += [verse.sanskrit, verse.transliteration, verse.translation]
    sections: list[tuple[str, list[str]]] = [
        ("Where we are", [where_we_are(record)]),
        ("The verse", verse_lines),
        (f"What it means {GENERATED_MARKER}", [record.what_it_means]),
    ]
    if record.teacher is None:
        sections.append((f"From {honorific}", [canon_only_line(honorific)]))
    else:
        sections.append((f"From {honorific}", [record.teacher.paraphrase]))
    sections.append((f"A question to carry {GENERATED_MARKER}", [record.question]))

    first, last = record.verses[0].ref, record.verses[-1].ref
    span = str(first) if first == last else f"{first} to {last.verse}"
    footer = [
        f"Verse and translation: Bhagavad Gita {span}, translated by "
        f"{record.verses[0].translator} ({CANON_SOURCE}, version "
        f"{record.provenance.canon_commit[:7]})."
    ]
    if record.teacher is not None:
        title = video_titles.get(record.teacher.video_id, record.teacher.video_id)
        footer.append(
            f'Passage: {teacher_name}, "{title}", from {mmss(record.teacher.start_s)}. '
            f"Listen: {record.teacher.link}"
        )
    sections.append(("", footer))
    return sections


def render_text(
    record: LessonRecord,
    *,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
) -> str:
    blocks: list[str] = []
    for label, lines in _sections(record, honorific, teacher_name, video_titles):
        body = "\n\n".join(lines)
        blocks.append(f"{label.upper()}\n\n{body}" if label else "-" * 40 + f"\n{body}")
    return "\n\n\n".join(blocks) + "\n"


def render_html(
    record: LessonRecord,
    *,
    honorific: str,
    teacher_name: str,
    video_titles: Mapping[str, str],
) -> str:
    parts = [
        '<div style="max-width:36em;margin:0 auto;font-family:Georgia,serif;'
        'font-size:17px;line-height:1.55;color:#222">'
    ]
    for label, lines in _sections(record, honorific, teacher_name, video_titles):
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
