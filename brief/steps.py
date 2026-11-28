from dataclasses import dataclass

from pattern.model import Sheet


@dataclass(frozen=True)
class BriefStep:
    label: str
    bridges: tuple[str, ...]


def resolve_steps(sheet: Sheet, raw_steps: object) -> tuple[BriefStep, ...]:
    if not isinstance(raw_steps, list):
        raise ValueError('带课卡须提供有序工序数组')
    steps = []
    for position, raw in enumerate(raw_steps, start=1):
        if not isinstance(raw, dict) or raw.keys() != {'label', 'bridges'}:
            raise ValueError(f'工序 {position} 须提供 label 和 bridges')
        label, lines = raw['label'], raw['bridges']
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f'工序 {position} 须有名称')
        if not isinstance(lines, list) or any(not isinstance(line, str) for line in lines):
            raise ValueError(f'工序 {position} 的候选线须为桥号数组')
        for line in lines:
            try:
                sheet.bridge(line)
            except ValueError as error:
                raise ValueError(f'工序 {position} {label!r} 引用未知纸桥 {line!r}') from error
        steps.append(BriefStep(label, tuple(lines)))
    return tuple(steps)
