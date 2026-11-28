from dataclasses import dataclass


@dataclass(frozen=True)
class Bridge:
    bridge_id: str
    left: int
    right: int


@dataclass(frozen=True)
class Sheet:
    sheet_id: str
    nodes: tuple[int, ...]
    frame: int
    centers: tuple[tuple[str, int], ...]
    bridges: tuple[Bridge, ...]

    def bridge(self, bridge_id: str) -> Bridge:
        for bridge in self.bridges:
            if bridge.bridge_id == bridge_id:
                return bridge
        raise ValueError(f'未知纸桥 {bridge_id!r}')

    def as_template(self) -> dict:
        return {
            'sheet_id': self.sheet_id,
            'nodes': list(self.nodes),
            'frame': self.frame,
            'centers': dict(self.centers),
            'bridges': [
                {'id': bridge.bridge_id, 'ends': [bridge.left, bridge.right]}
                for bridge in self.bridges
            ],
        }
