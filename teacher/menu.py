"""双桌任选剪单的请求解析与资格核定。"""
import sqlite3
from dataclasses import dataclass

from brief.repository import get_published_brief
from pattern.connectivity import measure_support
from pattern.model import Sheet
from pattern.repository import get_sheet
from teacher.classroom import get_classroom
from teacher.clearance import pending_possibilities
from teacher.ledger import (
    Offer,
    classroom_has_menu,
    list_classroom_offers,
    list_menu_options,
    store_menu_offer,
)

DESKS = ('A', 'B')


@dataclass(frozen=True)
class MenuDeskRequest:
    candidates: tuple[str, ...]
    minimum: str


@dataclass(frozen=True)
class MenuRequest:
    desks: dict[str, MenuDeskRequest]


@dataclass(frozen=True)
class MenuDecision:
    status: str
    reason: str
    menus: dict[str, Offer] | None = None
    detached: tuple[str, ...] = ()


def parse_menu_request(raw: object) -> MenuRequest:
    if not isinstance(raw, dict) or set(raw) != set(DESKS):
        raise ValueError('菜单请求须包含且仅包含 A、B 两桌')
    desks: dict[str, MenuDeskRequest] = {}
    for desk_id in DESKS:
        entry = raw[desk_id]
        if not isinstance(entry, dict) or set(entry) != {'candidates', 'minimum'}:
            raise ValueError(f'{desk_id} 桌须提供 candidates 和 minimum')
        candidates = entry['candidates']
        if (not isinstance(candidates, list) or not candidates
                or any(not isinstance(bridge, str) or not bridge.strip() for bridge in candidates)):
            raise ValueError(f'{desk_id} 桌的 candidates 须为非空桥号数组')
        if len(set(candidates)) != len(candidates):
            raise ValueError(f'{desk_id} 桌候选内的桥号须唯一')
        minimum = entry['minimum']
        if not isinstance(minimum, str) or minimum not in candidates:
            raise ValueError(f'{desk_id} 桌的保底项须是本桌候选之一')
        desks[desk_id] = MenuDeskRequest(tuple(candidates), minimum)
    if set(desks['A'].candidates) & set(desks['B'].candidates):
        raise ValueError('两桌候选不能包含同一条纸桥，须保证剪不同的桥')
    return MenuRequest(desks)


def _validate_known(sheet: Sheet, cut: set[str], options: dict[str, set[str]]) -> tuple[str, ...] | None:
    """只依赖已核实剪痕的校验：返回失连花心；通过返回 None。"""
    for desk_id in DESKS:
        for bridge_id in options[desk_id]:
            sheet.bridge(bridge_id)
            if bridge_id in cut:
                raise ValueError(f'纸桥 {bridge_id!r} 已经实剪，无法再签入菜单')
    if options['A'] & options['B']:
        raise ValueError('两桌菜单不能授权同一条纸桥')
    for bridge_a in options['A']:
        for bridge_b in options['B']:
            report = measure_support(sheet, cut | {bridge_a, bridge_b})
            if not report.all_connected:
                return report.detached
    return None


def _feasible_pair(sheet: Sheet, cut: set[str], chosen_a: set[str], chosen_b: set[str]) -> bool:
    for bridge_a in chosen_a:
        for bridge_b in chosen_b:
            if not measure_support(sheet, cut | {bridge_a, bridge_b}).all_connected:
                return False
    return True


def _saturate(sheet: Sheet, cut: set[str], request: MenuRequest,
              blocked: set[str]) -> dict[str, tuple[str, ...]]:
    """求一对包含各自保底、按包含关系极大的可行选项集。

    可行指任取两桌各一项，连同已核实剪痕都能保住花心。候选规模有限，
    用 DFS 依次决定每条候选桥归属（甲、乙或不签），优先签入以尽快得到极大解。
    """
    unavailable = blocked | cut
    pool: list[tuple[str, str]] = []
    for desk_id in DESKS:
        for bridge_id in request.desks[desk_id].candidates:
            if bridge_id not in unavailable:
                pool.append((desk_id, bridge_id))

    chosen = {desk_id: {request.desks[desk_id].minimum} for desk_id in DESKS}
    remaining = [item for item in pool
                 if item[1] not in chosen[item[0]]]

    def search(index: int, state: dict[str, set[str]]) -> dict[str, set[str]] | None:
        if index == len(remaining):
            return state
        desk_id, bridge_id = remaining[index]
        other = 'B' if desk_id == 'A' else 'A'
        # 同一条桥不能进两桌菜单；两桌候选互斥由请求校验外的可行判定兜底。
        if bridge_id not in state[other]:
            trial = {name: set(items) for name, items in state.items()}
            trial[desk_id].add(bridge_id)
            if _feasible_pair(sheet, cut, trial['A'], trial['B']):
                answer = search(index + 1, trial)
                if answer is not None:
                    return answer
        return search(index + 1, state)

    result = search(0, chosen)
    if result is None:
        # 保底组合已在调用处验证可行，这里不应到达。
        result = chosen
    return {desk_id: tuple(sorted(result[desk_id])) for desk_id in DESKS}


def issue_menu(db: sqlite3.Connection, classroom_id: str, raw: object) -> MenuDecision:
    request = parse_menu_request(raw)
    with db:
        db.execute('BEGIN IMMEDIATE')
        classroom = get_classroom(db, classroom_id)
        if classroom.sealed:
            return MenuDecision('blocked', '课堂已封班')
        if get_published_brief(db, classroom_id) is None:
            return MenuDecision('blocked', '课堂尚无已发布带课卡')
        if classroom_has_menu(db, classroom_id):
            return MenuDecision('blocked', '本课堂已经签出一对任选剪单')
        sheet = get_sheet(db, classroom.sheet_id)
        offers = list_classroom_offers(db, classroom_id)
        cut = {offer.bridge_id for offer in offers if offer.status == 'cut'}
        possible = pending_possibilities(offers, db)

        options: dict[str, set[str]] = {
            desk_id: {request.desks[desk_id].minimum} for desk_id in DESKS
        }
        try:
            detached = _validate_known(sheet, cut, options)
        except ValueError as error:
            return MenuDecision('blocked', str(error))
        if detached is not None:
            return MenuDecision('blocked', '保底组合在已核实纸况下无法同时实剪', detached=detached)

        # 待查旧单仍可能兑现：保底组合与任何可能剪痕的并集都须可行。
        for bridge_a in options['A']:
            for bridge_b in options['B']:
                report = measure_support(sheet, cut | possible | {bridge_a, bridge_b})
                if not report.all_connected:
                    return MenuDecision('pending', '待查旧单可能使保底组合失连',
                                        detached=report.detached)
        if options['A'] & possible or options['B'] & possible:
            return MenuDecision('pending', '保底纸桥已有待查动作，暂无法保证可剪')

        saturated = _saturate(sheet, cut, request, possible)
        menus: dict[str, Offer] = {}
        for desk_id in DESKS:
            desk_options = saturated[desk_id]
            menus[desk_id] = store_menu_offer(
                db, classroom_id, desk_id, request.desks[desk_id].minimum, desk_options)
        return MenuDecision('offered', '任选剪单可领取', menus)


def menu_options_for(db: sqlite3.Connection, offer: Offer) -> tuple[str, ...]:
    if not offer.is_menu:
        return (offer.bridge_id,) if offer.bridge_id is not None else ()
    return list_menu_options(db, offer.action_id)
