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
    bridge_id: str | None
    status: str
    receipt: CutReceipt | None
    options: tuple[str, ...] = ()


def initialize_desk_results(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS desk_results (
        action_id INTEGER PRIMARY KEY REFERENCES offers(action_id),
        classroom_id TEXT NOT NULL,
        desk_id TEXT NOT NULL,
        bridge_id TEXT,
        state TEXT NOT NULL DEFAULT 'claimed' CHECK (state IN ('claimed', 'cut', 'declined')),
        receipt_id TEXT UNIQUE,
        CHECK ((state = 'cut' AND receipt_id IS NOT NULL AND bridge_id IS NOT NULL)
            OR (state <> 'cut' AND receipt_id IS NULL))
    )''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(desk_results)')}
    if columns and 'bridge_id' in columns:
        row = db.execute('SELECT type, "notnull" FROM pragma_table_info("desk_results") WHERE name = "bridge_id"').fetchone()
        if row is not None and row[1] == 1:
            db.execute('ALTER TABLE desk_results RENAME TO desk_results_legacy')
            db.execute('''CREATE TABLE desk_results (
                action_id INTEGER PRIMARY KEY REFERENCES offers(action_id),
                classroom_id TEXT NOT NULL,
                desk_id TEXT NOT NULL,
                bridge_id TEXT,
                state TEXT NOT NULL DEFAULT 'claimed' CHECK (state IN ('claimed', 'cut', 'declined')),
                receipt_id TEXT UNIQUE,
                CHECK ((state = 'cut' AND receipt_id IS NOT NULL AND bridge_id IS NOT NULL)
                    OR (state <> 'cut' AND receipt_id IS NULL))
            )''')
            db.execute('''INSERT INTO desk_results
                          (action_id, classroom_id, desk_id, bridge_id, state, receipt_id)
                          SELECT action_id, classroom_id, desk_id, bridge_id, state, receipt_id
                          FROM desk_results_legacy''')
            db.execute('DROP TABLE desk_results_legacy')


def _read_row(db: sqlite3.Connection, action_id: int, classroom_id: str,
              desk_id: str) -> tuple[str | None, str, str | None] | None:
    return db.execute('''SELECT bridge_id, state, receipt_id FROM desk_results
                         WHERE action_id = ? AND classroom_id = ? AND desk_id = ?''',
                      (action_id, classroom_id, desk_id)).fetchone()


def read_desk_outcome(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                      action_id: int) -> DeskOutcome | None:
    row = _read_row(db, action_id, classroom_id, desk_id)
    if row is None:
        return None
    bridge_id, state, receipt_id = row
    receipt = None if receipt_id is None else CutReceipt(
        receipt_id, classroom_id, desk_id, action_id, bridge_id)
    options = ()
    if state == 'claimed':
        option_rows = db.execute('SELECT bridge_id FROM menu_options WHERE action_id = ? ORDER BY position',
                                 (action_id,)).fetchall()
        options = tuple(entry[0] for entry in option_rows)
    return DeskOutcome(classroom_id, desk_id, action_id, bridge_id, state, receipt, options)


def record_claim(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                 action_id: int, bridge_id: str | None) -> DeskOutcome:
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
                  choice: str, chosen_bridge: str | None = None) -> DeskOutcome:
    if choice not in ('cut', 'decline'):
        raise ValueError('动作须选择实剪或放弃')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = _read_row(db, action_id, classroom_id, desk_id)
        if row is None:
            raise ValueError('须从本桌领取原动作后提交')
        current_bridge, state, _ = row
        if state != 'claimed':
            return read_desk_outcome(db, classroom_id, desk_id, action_id)
        if choice == 'cut':
            if not isinstance(chosen_bridge, str):
                raise ValueError('实剪须指出纸桥')
            bridge_id = chosen_bridge
            receipt_id = f'cut-{action_id}'
            db.execute('''UPDATE desk_results SET state = 'cut', receipt_id = ?, bridge_id = ?
                          WHERE action_id = ?''', (receipt_id, bridge_id, action_id))
        else:
            db.execute('''UPDATE desk_results SET state = 'declined' WHERE action_id = ?''',
                       (action_id,))
        return read_desk_outcome(db, classroom_id, desk_id, action_id)
