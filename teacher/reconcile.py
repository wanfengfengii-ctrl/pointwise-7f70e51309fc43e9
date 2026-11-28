import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from desk.decisions import CutReceipt, DeskOutcome, read_desk_outcome
from teacher.ledger import Offer, get_offer, list_menu_options, record_verified_outcome


OutcomeReader = Callable[[str, str, int], DeskOutcome | None]


@dataclass(frozen=True)
class ReconcileResult:
    status: str
    classroom_id: str
    desk_id: str
    action_id: int
    bridge_id: str | None
    receipt: CutReceipt | None


def _result(offer: Offer) -> ReconcileResult:
    receipt = None
    if offer.receipt_id is not None and offer.bridge_id is not None:
        receipt = CutReceipt(offer.receipt_id, offer.classroom_id, offer.desk_id,
                             offer.action_id, offer.bridge_id)
    return ReconcileResult(offer.status, offer.classroom_id, offer.desk_id,
                           offer.action_id, offer.bridge_id, receipt)


def _matches(db: sqlite3.Connection, offer: Offer, outcome: DeskOutcome | None) -> bool:
    if outcome is None:
        return False
    identity = (offer.classroom_id, offer.desk_id, offer.action_id)
    if (outcome.classroom_id, outcome.desk_id, outcome.action_id) != identity:
        return False
    if outcome.status == 'declined':
        return outcome.receipt is None
    receipt = outcome.receipt
    if not (outcome.status == 'cut' and receipt is not None
            and isinstance(receipt.receipt_id, str) and bool(receipt.receipt_id.strip())):
        return False
    if offer.is_menu:
        authorized = set(list_menu_options(db, offer.action_id))
        if outcome.bridge_id not in authorized or receipt.bridge_id != outcome.bridge_id:
            return False
    elif outcome.bridge_id != offer.bridge_id or receipt.bridge_id != offer.bridge_id:
        return False
    return (receipt.classroom_id, receipt.desk_id, receipt.action_id) == identity


def reconcile_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int,
                    reader: OutcomeReader | None = None) -> ReconcileResult:
    offer = get_offer(db, action_id)
    if (offer.classroom_id, offer.desk_id) != (classroom_id, desk_id):
        raise LookupError('该原动作不属于此课堂和桌号')
    if offer.status != 'pending':
        return _result(offer)

    # 等待回报时不持有教师写锁。
    try:
        outcome = (read_desk_outcome(db, classroom_id, desk_id, action_id) if reader is None
                   else reader(classroom_id, desk_id, action_id))
    except (OSError, sqlite3.OperationalError):
        outcome = None
    if not _matches(db, offer, outcome):
        return _result(get_offer(db, action_id))

    receipt_id = outcome.receipt.receipt_id if outcome.receipt else None
    bridge_id = outcome.bridge_id if outcome.status == 'cut' else None
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            return _result(record_verified_outcome(db, action_id, outcome.status, receipt_id, bridge_id))
    except sqlite3.IntegrityError:
        # 一个原收据号不能同时用来核实另一个动作。
        return _result(get_offer(db, action_id))
