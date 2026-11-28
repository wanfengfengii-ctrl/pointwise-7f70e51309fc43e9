import sqlite3

from desk.decisions import DeskOutcome, record_claim
from teacher.ledger import Offer, get_offer


def get_bound_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int) -> Offer:
    offer = get_offer(db, action_id)
    if (offer.classroom_id, offer.desk_id) != (classroom_id, desk_id):
        raise LookupError('此桌没有这个原动作')
    return offer


def claim_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int) -> DeskOutcome:
    offer = get_bound_offer(db, classroom_id, desk_id, action_id)
    return record_claim(db, offer.classroom_id, offer.desk_id, offer.action_id, offer.bridge_id)
