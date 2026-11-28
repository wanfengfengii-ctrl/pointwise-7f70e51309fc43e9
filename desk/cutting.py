import sqlite3

from desk.decisions import DeskOutcome, decide_action
from desk.receive import get_bound_offer
from teacher.menu import menu_options_for


def submit_desk_action(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                       action_id: int, choice: str, chosen_bridge: str | None = None) -> DeskOutcome:
    offer = get_bound_offer(db, classroom_id, desk_id, action_id)
    if choice == 'cut':
        if offer.is_menu:
            if chosen_bridge is None:
                raise ValueError('任选剪单须指出要剪的桥')
        elif chosen_bridge is not None and chosen_bridge != offer.bridge_id:
            raise ValueError('普通原单只能剪授权的纸桥')
        bridge_id = chosen_bridge if offer.is_menu else offer.bridge_id
    else:
        bridge_id = None
    return decide_action(db, classroom_id, desk_id, action_id, choice, bridge_id)
