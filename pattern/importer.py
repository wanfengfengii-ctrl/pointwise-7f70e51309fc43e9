from pattern.connectivity import SupportReport, measure_support
from pattern.model import Bridge, Sheet


def _name(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label}须为非空文本')
    return value


def _node(value: object, registered: set[int], label: str) -> int:
    if type(value) is not int or value not in registered:
        raise ValueError(f'{label}引用未登记的整数节点 {value!r}')
    return value


def validate_initial_support(sheet: Sheet) -> SupportReport:
    report = measure_support(sheet)
    if not report.all_connected:
        names = '、'.join(report.detached)
        raise ValueError(f'原样无法从外框到达 {names}')
    return report


def parse_sheet(raw: object) -> Sheet:
    if not isinstance(raw, dict) or raw.keys() != {'sheet_id', 'nodes', 'frame', 'centers', 'bridges'}:
        raise ValueError('纸样须提供 sheet_id、nodes、frame、centers 和 bridges')
    sheet_id = _name(raw['sheet_id'], '纸样号')
    nodes = raw['nodes']
    if not isinstance(nodes, list) or any(type(node) is not int for node in nodes):
        raise ValueError('nodes 须为整数数组')
    registered = set(nodes)
    if len(registered) != len(nodes):
        raise ValueError('节点号重复')
    frame = _node(raw['frame'], registered, '外框')

    if not isinstance(raw['centers'], dict):
        raise ValueError('centers 须按花心名称登记节点')
    centers = []
    for name, node in raw['centers'].items():
        centers.append((_name(name, '花心名称'), _node(node, registered, '花心')))

    if not isinstance(raw['bridges'], list):
        raise ValueError('bridges 须为纸桥数组')
    bridges = {}
    for entry in raw['bridges']:
        if not isinstance(entry, dict) or entry.keys() != {'id', 'ends'}:
            raise ValueError('每条纸桥须有 id 和 ends')
        bridge_id = _name(entry['id'], '纸桥号')
        ends = entry['ends']
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError(f'纸桥 {bridge_id!r} 须有两个端点')
        left, right = sorted(_node(end, registered, f'纸桥 {bridge_id!r}') for end in ends)
        if bridge_id in bridges:
            raise ValueError(f'纸桥号重复 {bridge_id!r}')
        bridges[bridge_id] = Bridge(bridge_id, left, right)

    sheet = Sheet(sheet_id, tuple(sorted(nodes)), frame, tuple(sorted(centers)),
                  tuple(bridges[key] for key in sorted(bridges)))
    validate_initial_support(sheet)
    return sheet
