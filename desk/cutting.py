import sqlite3

from desk.decisions import DeskOutcome, decide_action
from desk.receive import get_bound_offer


def submit_desk_action(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                       action_id: int, choice: str) -> DeskOutcome:
    offer = get_bound_offer(db, classroom_id, desk_id, action_id)
    return decide_action(db, classroom_id, desk_id, action_id, offer.bridge_id, choice)
