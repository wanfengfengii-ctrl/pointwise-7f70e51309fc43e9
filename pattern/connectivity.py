from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from pattern.model import Sheet


@dataclass(frozen=True)
class SupportReport:
    centers: tuple[tuple[str, bool], ...]

    @property
    def all_connected(self) -> bool:
        return all(connected for _, connected in self.centers)

    @property
    def detached(self) -> tuple[str, ...]:
        return tuple(name for name, connected in self.centers if not connected)


def measure_support(sheet: Sheet, removed: Iterable[str] = ()) -> SupportReport:
    removed_ids = set(removed)
    known_ids = {bridge.bridge_id for bridge in sheet.bridges}
    unknown = removed_ids - known_ids
    if unknown:
        raise ValueError(f'未知纸桥 {sorted(unknown)!r}')

    neighbors = {node: [] for node in sheet.nodes}
    for bridge in sheet.bridges:
        if bridge.bridge_id not in removed_ids:
            neighbors[bridge.left].append(bridge.right)
            neighbors[bridge.right].append(bridge.left)

    visited = {sheet.frame}
    queue = deque([sheet.frame])
    while queue:
        for adjacent in neighbors[queue.popleft()]:
            if adjacent not in visited:
                visited.add(adjacent)
                queue.append(adjacent)
    return SupportReport(tuple((name, node in visited) for name, node in sheet.centers))
