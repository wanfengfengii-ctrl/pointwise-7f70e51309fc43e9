import sqlite3
from dataclasses import dataclass

from brief.repository import get_published_brief
from pattern.connectivity import measure_support
from pattern.repository import get_sheet
from teacher.classroom import get_classroom
from teacher.ledger import (
    Offer,
    list_classroom_offers,
    list_menu_options,
    store_offer,
)


@dataclass(frozen=True)
class ClearanceDecision:
    status: str
    reason: str
    offer: Offer | None = None
    detached: tuple[str, ...] = ()


def pending_possibilities(offers: tuple[Offer, ...], db: sqlite3.Connection) -> set[str]:
    """待核原单仍可能兑现的全部纸桥：普通单记其桥，菜单单记每个选项。"""
    possible: set[str] = set()
    for offer in offers:
        if offer.status != 'pending':
            continue
        if offer.is_menu:
            possible.update(list_menu_options(db, offer.action_id))
        elif offer.bridge_id is not None:
            possible.add(offer.bridge_id)
    return possible


def issue_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                bridge_id: str) -> ClearanceDecision:
    if desk_id not in ('A', 'B'):
        raise ValueError(f'未知桌号 {desk_id!r}')
    with db:
        db.execute('BEGIN IMMEDIATE')
        classroom = get_classroom(db, classroom_id)
        if classroom.sealed:
            return ClearanceDecision('blocked', '课堂已封班')
        if get_published_brief(db, classroom_id) is None:
            return ClearanceDecision('blocked', '课堂尚无已发布带课卡')
        sheet = get_sheet(db, classroom.sheet_id)
        sheet.bridge(bridge_id)
        offers = list_classroom_offers(db, classroom_id)
        cut = {offer.bridge_id for offer in offers if offer.status == 'cut'}
        possible = pending_possibilities(offers, db)
        if bridge_id in cut:
            return ClearanceDecision('blocked', '该纸桥已经实剪')

        known_cuts = cut | {bridge_id}
        known = measure_support(sheet, known_cuts)
        if not known.all_connected:
            return ClearanceDecision('blocked', '已核实剪痕下无法保住花心', detached=known.detached)
        if bridge_id in possible:
            return ClearanceDecision('pending', '同一纸桥已有待查动作')
        # 删边只会减少可达性，所有可能删边的并集覆盖任意子集。
        worst = measure_support(sheet, known_cuts | possible)
        if not worst.all_connected:
            return ClearanceDecision('pending', '待查动作可能使花心失连', detached=worst.detached)
        offer = store_offer(db, classroom_id, desk_id, bridge_id)
        return ClearanceDecision('offered', '剪线可领取', offer)
