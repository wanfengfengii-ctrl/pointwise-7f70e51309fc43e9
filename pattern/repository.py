import json
import sqlite3

from pattern.importer import parse_sheet
from pattern.model import Sheet


def initialize_pattern_store(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS sheets (
        sheet_id TEXT PRIMARY KEY,
        template TEXT NOT NULL
    )''')


def load_sheet(db: sqlite3.Connection, raw: object) -> Sheet:
    sheet = parse_sheet(raw)
    template = json.dumps(sheet.as_template(), ensure_ascii=False, sort_keys=True)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT template FROM sheets WHERE sheet_id = ?', (sheet.sheet_id,)).fetchone()
        if row is None:
            db.execute('INSERT INTO sheets VALUES (?, ?)', (sheet.sheet_id, template))
        elif row[0] != template:
            raise ValueError(f'纸样号 {sheet.sheet_id!r} 已绑定不同内容')
    return sheet


def get_sheet(db: sqlite3.Connection, sheet_id: str) -> Sheet:
    row = db.execute('SELECT template FROM sheets WHERE sheet_id = ?', (sheet_id,)).fetchone()
    if row is None:
        raise LookupError(f'未知纸样 {sheet_id!r}')
    return parse_sheet(json.loads(row[0]))
