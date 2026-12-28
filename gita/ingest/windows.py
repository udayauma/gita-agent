"""Split a video into overlapping windows (docs/content_spec.md section 4.3).

Each window has a *core*: the stretch of the video it alone is responsible for. The
clip sent to the model is the core padded by the overlap on each side, so speech at a
boundary is heard whole by both neighbours. A passage is kept by the window whose core
contains its midpoint, so nothing is stored twice.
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

    def owns(self, midpoint_s: float) -> bool:
        return self.core_start_s <= midpoint_s < self.core_end_s


def plan_windows(duration_s: int, window_s: int = 600, overlap_s: int = 30) -> list[Window]:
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
