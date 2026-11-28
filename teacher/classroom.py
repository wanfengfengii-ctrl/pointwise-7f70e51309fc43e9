import sqlite3
from dataclasses import dataclass

from pattern.repository import get_sheet


@dataclass(frozen=True)
class Classroom:
    classroom_id: str
    sheet_id: str
    sealed: bool


def initialize_classrooms(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS classrooms (
        classroom_id TEXT PRIMARY KEY,
        sheet_id TEXT NOT NULL REFERENCES sheets(sheet_id),
        sealed INTEGER NOT NULL DEFAULT 0 CHECK (sealed IN (0, 1))
    )''')


def get_classroom(db: sqlite3.Connection, classroom_id: str) -> Classroom:
    row = db.execute('SELECT sheet_id, sealed FROM classrooms WHERE classroom_id = ?',
                     (classroom_id,)).fetchone()
    if row is None:
        raise LookupError(f'未知课堂 {classroom_id!r}')
    return Classroom(classroom_id, row[0], bool(row[1]))


def bind_classroom(db: sqlite3.Connection, classroom_id: str, sheet_id: str) -> Classroom:
    if not isinstance(classroom_id, str) or not classroom_id.strip():
        raise ValueError('课堂号须为非空文本')
    with db:
        db.execute('BEGIN IMMEDIATE')
        get_sheet(db, sheet_id)
        db.execute('''INSERT INTO classrooms (classroom_id, sheet_id) VALUES (?, ?)
                      ON CONFLICT(classroom_id) DO NOTHING''', (classroom_id, sheet_id))
        classroom = get_classroom(db, classroom_id)
        if classroom.sheet_id != sheet_id:
            raise ValueError(f'课堂 {classroom_id!r} 已绑定其他纸样')
        return classroom


def seal_classroom(db: sqlite3.Connection, classroom_id: str) -> None:
    """在签图方持有的写入事务内封班。"""
    result = db.execute('UPDATE classrooms SET sealed = 1 WHERE classroom_id = ? AND sealed = 0',
                        (classroom_id,))
    if result.rowcount != 1:
        raise ValueError(f'课堂 {classroom_id!r} 无法再次封班')
