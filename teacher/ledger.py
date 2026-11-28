import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Offer:
    action_id: int
    classroom_id: str
    desk_id: str
    bridge_id: str
    status: str
    receipt_id: str | None


def initialize_offer_ledger(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS offers (
        action_id INTEGER PRIMARY KEY,
        classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id),
        desk_id TEXT NOT NULL CHECK (desk_id IN ('A', 'B')),
        bridge_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'cut', 'declined')),
        receipt_id TEXT UNIQUE,
        CHECK ((status = 'cut' AND receipt_id IS NOT NULL)
            OR (status <> 'cut' AND receipt_id IS NULL))
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS offers_by_classroom ON offers(classroom_id, action_id)')


def get_offer(db: sqlite3.Connection, action_id: int) -> Offer:
    if type(action_id) is not int or not 0 < action_id <= 2**63 - 1:
        raise ValueError('原动作号须为有效的正整数')
    row = db.execute('''SELECT action_id, classroom_id, desk_id, bridge_id, status, receipt_id
                        FROM offers WHERE action_id = ?''', (action_id,)).fetchone()
    if row is None:
        raise LookupError(f'未知原动作 {action_id}')
    return Offer(*row)


def list_classroom_offers(db: sqlite3.Connection, classroom_id: str) -> tuple[Offer, ...]:
    rows = db.execute('''SELECT action_id, classroom_id, desk_id, bridge_id, status, receipt_id
                         FROM offers WHERE classroom_id = ? ORDER BY action_id''', (classroom_id,))
    return tuple(Offer(*row) for row in rows)


def store_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str, bridge_id: str) -> Offer:
    """在教师的资格核定事务内保存原单。"""
    cursor = db.execute('INSERT INTO offers (classroom_id, desk_id, bridge_id) VALUES (?, ?, ?)',
                        (classroom_id, desk_id, bridge_id))
    return get_offer(db, cursor.lastrowid)


def record_verified_outcome(db: sqlite3.Connection, action_id: int, status: str,
                            receipt_id: str | None) -> Offer:
    """只写入尚未核实的原单，返回教师账上的既成结局。"""
    if status not in ('cut', 'declined') or (status == 'cut') != bool(receipt_id):
        raise ValueError('无法记入不完整的桌端终局')
    db.execute('''UPDATE offers SET status = ?, receipt_id = ?
                  WHERE action_id = ? AND status = 'pending' ''', (status, receipt_id, action_id))
    return get_offer(db, action_id)
