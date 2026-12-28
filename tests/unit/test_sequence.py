"""The talk sequence: grouping clips into lessons. All text is invented."""

from pathlib import Path
from typing import Any

import pytest

from gita.models import Segment, TalkLesson, TalkSequence
from gita.sequence.group import (
    MAX_CLIPS,
    Group,
    GroupingError,
    build_sequence,
    draft_grouping,
    grouping_for_talk,
    grouping_path,
    problems_with,
    read_sequence,
    write_sequence,
)

TEMPLATE = "GROUP THESE:\n{clips}"


def clip(number: int, video_id: str = "vid123", confidence: str = "high") -> Segment:
    return Segment.model_validate(
        {
            "segment_id": f"{video_id}:w{number:03d}:{number * 120:05d}",
            "source_id": "gita",
            "video_id": video_id,
            "start_s": number * 120,
            "end_s": number * 120 + 130,
            "telugu": "(invented telugu)",
            "english": f"(invented clip {number})",
            "confidence": confidence,
            "model_id": "test-model",
            "prompt_version": "transcribe_v2",
            "transcript_version": "test",
        }
    )


def clips(count: int, video_id: str = "vid123") -> list[Segment]:
    return [clip(n, video_id) for n in range(count)]


def answer(*spans: tuple[int, int] | tuple[int, int, bool]) -> dict[str, Any]:
    return {
        "lessons": [
            {
                "first": span[0],
                "last": span[1],
                "skip": bool(span[2]) if len(span) > 2 else False,
                "note": f"invented note {span[0]}",
            }
            for span in spans
        ]
    }


class Scripted:
    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.prompts.append(prompt)
        return self.answers.pop(0)


def draft(generator: Scripted, count: int = 6) -> Any:
    return draft_grouping(
        "vid123", clips(count), prompt_template=TEMPLATE, prompt_version="v1", generator=generator
    )


class TestProblemsWith:
    def groups(self, *spans: tuple[int, int]) -> list[Group]:
        return [Group(first=a, last=b) for a, b in spans]

    def test_a_grouping_that_tiles_the_talk_is_fine(self) -> None:
        assert problems_with(self.groups((1, 2), (3, 3), (4, 6)), 6) == []

    @pytest.mark.parametrize(
        ("spans", "count", "expected"),
        [
            ([], 3, "no lessons"),
            ([(2, 3)], 3, "should start at clip 1"),
            ([(1, 2), (4, 5)], 5, "should start at clip 3"),
            ([(1, 3), (3, 5)], 5, "should start at clip 4"),
            ([(1, 2), (3, 4)], 6, "end at clip 4 but the talk has 6"),
            ([(1, 2), (3, 8)], 6, "more than 4 clips"),
            ([(1, 5)], 5, "more than 4 clips"),
        ],
    )
    def test_what_is_wrong(self, spans: list[tuple[int, int]], count: int, expected: str) -> None:
        assert any(expected in problem for problem in problems_with(self.groups(*spans), count))

    def test_four_clips_is_the_most_allowed(self) -> None:
        assert MAX_CLIPS == 4
        assert problems_with(self.groups((1, 4)), 4) == []


class TestDraftGrouping:
    def test_accepts_a_valid_grouping(self) -> None:
        generator = Scripted(answer((1, 1, True), (2, 4), (5, 6)))
        grouping = draft(generator)
        assert [(g.first, g.last, g.skip) for g in grouping.groups] == [
            (1, 1, True),
            (2, 4, False),
            (5, 6, False),
        ]
        assert grouping.segment_ids[0] == "vid123:w000:00000"
        assert "[1] (invented clip 0)" in generator.prompts[0]
        assert "[6] (invented clip 5)" in generator.prompts[0]

    def test_an_invalid_grouping_is_sent_back_with_the_reason(self) -> None:
        generator = Scripted(answer((1, 2), (4, 6)), answer((1, 3), (4, 6)))
        grouping = draft(generator)
        assert len(grouping.groups) == 2
        assert "should start at clip 3" in generator.prompts[1]
        assert generator.prompts[1].startswith(generator.prompts[0])

    def test_a_malformed_answer_is_retried(self) -> None:
        generator = Scripted({"lessons": [{"first": "x"}]}, answer((1, 3), (4, 6)))
        assert len(draft(generator).groups) == 2

    def test_gives_up_after_three_tries(self) -> None:
        bad = answer((1, 2))
        with pytest.raises(GroupingError, match="no valid grouping after 3 tries"):
            draft(Scripted(bad, bad, bad))

    def test_a_long_talk_is_grouped_in_parts_and_joined(self) -> None:
        # 20 clips: one request for clips 1-15, one for 16-20, numbered within each part.
        generator = Scripted(
            answer((1, 3), (4, 6), (7, 9), (10, 12), (13, 15)), answer((1, 2), (3, 5))
        )
        grouping = draft(generator, count=20)
        assert [(g.first, g.last) for g in grouping.groups] == [
            (1, 3),
            (4, 6),
            (7, 9),
            (10, 12),
            (13, 15),
            (16, 17),
            (18, 20),
        ]
        assert len(generator.prompts) == 2
        assert "[15] (invented clip 14)" in generator.prompts[0]
        assert "[16]" not in generator.prompts[0]
        assert generator.prompts[1].count("(invented clip") == 5
        assert "[1] (invented clip 15)" in generator.prompts[1]

    def test_a_bad_part_is_retried_on_its_own(self) -> None:
        generator = Scripted(
            answer((1, 4), (5, 8), (9, 12), (13, 15)), answer((1, 2)), answer((1, 2), (3, 5))
        )
        assert len(draft(generator, count=20).groups) == 6
        assert "end at clip 2 but the talk has 5" in generator.prompts[2]

    def test_no_clips_is_an_error(self) -> None:
        with pytest.raises(GroupingError, match="no clips"):
            draft(Scripted(), count=0)

    def test_notes_are_kept_short_and_on_one_line(self) -> None:
        long_note = {"lessons": [{"first": 1, "last": 2, "skip": False, "note": "a\nb " * 60}]}
        (group,) = draft(Scripted(long_note), count=2).groups
        assert len(group.note) <= 80
        assert "\n" not in group.note


class TestGroupingForTalk:
    def run(self, tmp_path: Path, generator: Scripted, version: str = "v1", count: int = 4) -> Any:
        return grouping_for_talk(
            "vid123",
            clips(count),
            prompt_template=TEMPLATE,
            prompt_version=version,
            generator=generator,
            data_dir=tmp_path,
        )

    def test_drafts_once_and_then_reuses(self, tmp_path: Path) -> None:
        first, drafted = self.run(tmp_path, Scripted(answer((1, 2), (3, 4))))
        assert drafted is True
        assert grouping_path(tmp_path, "vid123").exists()
        again, drafted_again = self.run(tmp_path, Scripted())
        assert (again, drafted_again) == (first, False)

    def test_a_new_prompt_version_drafts_again(self, tmp_path: Path) -> None:
        self.run(tmp_path, Scripted(answer((1, 2), (3, 4))))
        _, drafted = self.run(tmp_path, Scripted(answer((1, 4))), version="v2")
        assert drafted is True

    def test_different_clips_draft_again(self, tmp_path: Path) -> None:
        self.run(tmp_path, Scripted(answer((1, 2), (3, 4))))
        grouping, drafted = self.run(tmp_path, Scripted(answer((1, 3), (4, 5))), count=5)
        assert drafted is True
        assert len(grouping.segment_ids) == 5


class TestBuildSequence:
    def grouping(self, video_id: str, count: int, *spans: Any) -> Any:
        segments = clips(count, video_id)
        grouping = draft_grouping(
            video_id,
            segments,
            prompt_template=TEMPLATE,
            prompt_version="v1",
            generator=Scripted(answer(*spans)),
        )
        return grouping, segments

    def test_numbers_lessons_across_talks_and_leaves_out_skipped_runs(self) -> None:
        first = self.grouping("vidA", 5, (1, 1, True), (2, 3), (4, 5))
        second = self.grouping("vidB", 3, (1, 3))
        sequence = build_sequence("pack", "v1", [first, second])
        assert [(x.lesson_no, x.video_id, len(x.segment_ids)) for x in sequence.lessons] == [
            (1, "vidA", 2),
            (2, "vidA", 2),
            (3, "vidB", 3),
        ]
        assert sequence.lesson(3).segment_ids[0] == "vidB:w000:00000"

    def test_unusable_clips_are_dropped_and_empty_runs_left_out(self) -> None:
        grouping, segments = self.grouping("vidA", 4, (1, 2), (3, 4))
        segments[0] = clip(0, "vidA", confidence="low")
        segments[2] = clip(2, "vidA", confidence="low")
        segments[3] = clip(3, "vidA", confidence="low")
        sequence = build_sequence("pack", "v1", [(grouping, segments)])
        assert [x.segment_ids for x in sequence.lessons] == [("vidA:w001:00120",)]

    def test_a_grouping_for_other_clips_is_refused(self) -> None:
        grouping, _ = self.grouping("vidA", 3, (1, 3))
        with pytest.raises(GroupingError, match="different clips"):
            build_sequence("pack", "v1", [(grouping, clips(4, "vidA"))])

    def test_round_trips_through_its_file_with_no_passage_text(self, tmp_path: Path) -> None:
        sequence = build_sequence("pack", "v1", [self.grouping("vidA", 3, (1, 3))])
        path = tmp_path / "talk_sequence.json"
        write_sequence(sequence, path)
        assert read_sequence(path) == sequence
        assert "invented clip" not in path.read_text(encoding="utf-8")
        assert "invented telugu" not in path.read_text(encoding="utf-8")


class TestTalkSequenceModel:
    def test_lesson_numbers_must_run_from_one(self) -> None:
        with pytest.raises(ValueError, match="run from one"):
            TalkSequence(
                pack_id="p",
                prompt_version="v1",
                lessons=(TalkLesson(lesson_no=2, video_id="v", segment_ids=("a",)),),
            )

    def test_a_clip_cannot_be_in_two_lessons(self) -> None:
        with pytest.raises(ValueError, match="appears in two lessons"):
            TalkSequence(
                pack_id="p",
                prompt_version="v1",
                lessons=(
                    TalkLesson(lesson_no=1, video_id="v", segment_ids=("a", "b")),
                    TalkLesson(lesson_no=2, video_id="v", segment_ids=("b",)),
                ),
            )

    def test_unknown_lesson_number_is_an_error(self) -> None:
        sequence = TalkSequence(pack_id="p", prompt_version="v1")
        with pytest.raises(KeyError):
            sequence.lesson(1)
