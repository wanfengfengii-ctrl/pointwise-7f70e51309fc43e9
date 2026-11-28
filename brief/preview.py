from dataclasses import dataclass

from brief.steps import BriefStep
from pattern.connectivity import measure_support
from pattern.model import Sheet


@dataclass(frozen=True)
class StepPreview:
    removed: tuple[str, ...]
    centers: tuple[tuple[str, bool], ...]
    detached: tuple[str, ...]


def preview_steps(sheet: Sheet, steps: tuple[BriefStep, ...]) -> tuple[StepPreview, ...]:
    removed: set[str] = set()
    previews = []
    for step in steps:
        removed.update(step.bridges)
        support = measure_support(sheet, removed)
        previews.append(StepPreview(tuple(sorted(removed)), support.centers, support.detached))
    return tuple(previews)
