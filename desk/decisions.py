import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class CutReceipt:
    receipt_id: str
    classroom_id: str
    desk_id: str
    action_id: int
    bridge_id: str


@dataclass(frozen=True)
class DeskOutcome:
    classroom_id: str
    desk_id: str
    action_id: int
    bridge_id: str
    status: str
    receipt: CutReceipt | None


def initialize_desk_results(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS desk_results (
        action_id INTEGER PRIMARY KEY REFERENCES offers(action_id),
        classroom_id TEXT NOT NULL,
        desk_id TEXT NOT NULL,
        bridge_id TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'claimed' CHECK (state IN ('claimed', 'cut', 'declined')),
        receipt_id TEXT UNIQUE,
        CHECK ((state = 'cut' AND receipt_id IS NOT NULL)
            OR (state <> 'cut' AND receipt_id IS NULL))
    )''')


def read_desk_outcome(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                      action_id: int) -> DeskOutcome | None:
    row = db.execute('''SELECT bridge_id, state, receipt_id FROM desk_results
                        WHERE action_id = ? AND classroom_id = ? AND desk_id = ?''',
                     (action_id, classroom_id, desk_id)).fetchone()
    if row is None:
        return None
    bridge_id, state, receipt_id = row
    receipt = None if receipt_id is None else CutReceipt(
        receipt_id, classroom_id, desk_id, action_id, bridge_id)
    return DeskOutcome(classroom_id, desk_id, action_id, bridge_id, state, receipt)


def record_claim(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                 action_id: int, bridge_id: str) -> DeskOutcome:
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''INSERT INTO desk_results (action_id, classroom_id, desk_id, bridge_id)
                      VALUES (?, ?, ?, ?) ON CONFLICT(action_id) DO NOTHING''',
                   (action_id, classroom_id, desk_id, bridge_id))
        outcome = read_desk_outcome(db, classroom_id, desk_id, action_id)
        if outcome is None or outcome.bridge_id != bridge_id:
            raise ValueError('桌端领用与原动作不一致')
        return outcome


def decide_action(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int,
                  bridge_id: str, choice: str) -> DeskOutcome:
    if choice not in ('cut', 'decline'):
        raise ValueError('动作须选择实剪或放弃')
    with db:
        db.execute('BEGIN IMMEDIATE')
        outcome = read_desk_outcome(db, classroom_id, desk_id, action_id)
        if outcome is None or outcome.bridge_id != bridge_id:
            raise ValueError('须从本桌领取原动作后提交')
        if outcome.status != 'claimed':
            return outcome
        state = 'cut' if choice == 'cut' else 'declined'
        receipt_id = f'cut-{action_id}' if state == 'cut' else None
        db.execute('UPDATE desk_results SET state = ?, receipt_id = ? WHERE action_id = ?',
                   (state, receipt_id, action_id))
        return read_desk_outcome(db, classroom_id, desk_id, action_id)
