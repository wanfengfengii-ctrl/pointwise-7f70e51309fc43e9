from dataclasses import dataclass
from html import escape
from urllib.parse import parse_qs, urlencode


class MenuChoiceConflict(Exception):
    """首次向任选原单提交菜单外的桥，HTTP 409，原单仍可办理。"""
@dataclass(frozen=True)
class DeskSubmission:
    classroom_id: str
    desk_id: str
    action_id: int
    choice: str
    bridge_id: str | None = None


def desk_url(classroom_id: str, desk_id: str, action_id: int, *, outcome: bool = False) -> str:
    path = '/desk/outcome' if outcome else '/desk'
    return path + '?' + urlencode({'classroom': classroom_id, 'desk': desk_id, 'action': action_id})


def _identity(classroom_id: str, desk_id: str, action: str) -> tuple[str, str, int]:
    if not classroom_id.strip() or desk_id not in ('A', 'B'):
        raise ValueError('表单须提供课堂和有效桌号')
    if len(action) > 19 or not action.isascii() or not action.isdecimal():
        raise ValueError('表单须提供有效原动作号')
    action_id = int(action)
    if not 0 < action_id <= 2**63 - 1:
        raise ValueError('表单须提供有效原动作号')
    return classroom_id, desk_id, action_id


def _parse_fields(encoded: str, expected: set[str]) -> dict[str, str]:
    fields = parse_qs(encoded, keep_blank_values=True, strict_parsing=True,
                      errors='strict', max_num_fields=len(expected))
    if fields.keys() != expected or any(len(items) != 1 for items in fields.values()):
        raise ValueError('动作请求的字段缺失或重复')
    return {name: items[0] for name, items in fields.items()}


def parse_desk_address(query: str) -> tuple[str, str, int]:
    fields = _parse_fields(query, {'classroom', 'desk', 'action'})
    return _identity(fields['classroom'], fields['desk'], fields['action'])


def render_action_form(classroom_id: str, desk_id: str, action_id: int,
                       options: tuple[str, ...] = ()) -> str:
    address = escape(desk_url(classroom_id, desk_id, action_id), quote=True)
    fields = {'classroom': classroom_id, 'desk': desk_id, 'action': str(action_id)}
    hidden = ''.join(f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'
                     for name, value in fields.items())
    if options:
        buttons = ''.join(
            '<button type="submit" name="choice" '
            f'value="cut:{escape(bridge_id, quote=True)}">实剪 {escape(bridge_id)}</button>'
            for bridge_id in options)
    else:
        buttons = '<button type="submit" name="choice" value="cut">确认实剪</button>'
    return (f'<form method="post" action="{address}">{hidden}{buttons}'
            '<button type="submit" name="choice" value="decline">放弃此线</button></form>')


def parse_action_form(body: bytes, classroom_id: str, desk_id: str, action_id: int,
                      menu_options: tuple[str, ...] = (), *, settled: bool = False) -> DeskSubmission:
    fields = _parse_fields(body.decode('utf-8'), {'classroom', 'desk', 'action', 'choice'})
    original = _identity(fields['classroom'], fields['desk'], fields['action'])
    if original != (classroom_id, desk_id, action_id):
        raise ValueError('表单与地址的原动作不一致')
    raw_choice = fields['choice']
    if raw_choice == 'decline':
        return DeskSubmission(*original, 'decline')
    if menu_options or settled:
        if not raw_choice.startswith('cut:'):
            raise ValueError('任选剪单须用 cut:桥号 提交或放弃')
        bridge_id = raw_choice[4:]
        if not bridge_id:
            raise ValueError('任选剪单须指出完整桥号')
        if not settled and bridge_id not in menu_options:
            raise MenuChoiceConflict(f'桥 {bridge_id!r} 不在此任选原单的选项内')
        return DeskSubmission(*original, 'cut', bridge_id)
    if raw_choice != 'cut':
        raise ValueError('请在原表单选择实剪或放弃')
    return DeskSubmission(*original, 'cut')
