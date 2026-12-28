"""Split a video into short overlapping windows.

Windows are short (two minutes by default) for a reason found the hard way. Given a
ten-minute clip, the model transcribed the first part faithfully, thinned out the
rest, and spread invented timestamps evenly over the whole clip so that it looked
complete. In short clips it stays accurate. So each window becomes exactly one
passage, and the passage's times are the window's own: a link can be off by at most
the length of a window, never by drift.

Each window has a *core*, and the clip sent to the model is the core padded by the
overlap on each side, so a sentence cut at a boundary is heard whole by a neighbour.
"""

from pydantic import Field

from gita.models import Record


class Window(Record):
    index: int = Field(ge=0)
    core_start_s: int = Field(ge=0)
    core_end_s: int = Field(gt=0)
    clip_start_s: int = Field(ge=0)
    clip_end_s: int = Field(gt=0)

    @property
    def name(self) -> str:
        return f"w{self.index:03d}"

    @property
    def clip_seconds(self) -> int:
        return self.clip_end_s - self.clip_start_s


def plan_windows(duration_s: int, window_s: int = 120, overlap_s: int = 10) -> list[Window]:
    if duration_s <= 0:
        raise ValueError("duration must be positive")
    if window_s <= 0 or overlap_s < 0 or overlap_s >= window_s:
        raise ValueError("window must be positive and longer than the overlap")
    windows: list[Window] = []
    core_start = 0
    while core_start < duration_s:
        core_end = min(core_start + window_s, duration_s)
        windows.append(
            Window(
                index=len(windows),
                core_start_s=core_start,
                core_end_s=core_end,
                clip_start_s=max(0, core_start - overlap_s),
                clip_end_s=min(duration_s, core_end + overlap_s),
            )
        )
        core_start = core_end
    return windows
