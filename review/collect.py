import sqlite3
from dataclasses import dataclass

from pattern.model import Sheet
from pattern.repository import get_sheet
from teacher.classroom import get_classroom
from teacher.ledger import Offer, list_classroom_offers
from teacher.reconcile import OutcomeReader, reconcile_offer


@dataclass(frozen=True)
class ReviewInputs:
    classroom_id: str
    sheet: Sheet
    offers: tuple[Offer, ...]
    pending: tuple[int, ...]


def refresh_classroom_outcomes(db: sqlite3.Connection, classroom_id: str,
                              reader: OutcomeReader | None = None) -> None:
    get_classroom(db, classroom_id)
    for offer in list_classroom_offers(db, classroom_id):
        if offer.status == 'pending':
            reconcile_offer(db, classroom_id, offer.desk_id, offer.action_id, reader)


def collect_review_inputs(db: sqlite3.Connection, classroom_id: str) -> ReviewInputs:
    classroom = get_classroom(db, classroom_id)
    sheet = get_sheet(db, classroom.sheet_id)
    offers = list_classroom_offers(db, classroom_id)
    pending = tuple(offer.action_id for offer in offers if offer.status == 'pending')
    return ReviewInputs(classroom_id, sheet, offers, pending)
