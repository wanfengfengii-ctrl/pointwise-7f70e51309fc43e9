import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Offer:
    action_id: int
    classroom_id: str
    desk_id: str
    bridge_id: str | None
    status: str
    receipt_id: str | None
    kind: str = 'single'

    @property
    def is_menu(self) -> bool:
        return self.kind == 'menu'


def _column_names(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


def initialize_offer_ledger(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS offers (
        action_id INTEGER PRIMARY KEY,
        classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id),
        desk_id TEXT NOT NULL CHECK (desk_id IN ('A', 'B')),
        bridge_id TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'cut', 'declined')),
        receipt_id TEXT UNIQUE,
        kind TEXT NOT NULL DEFAULT 'single' CHECK (kind IN ('single', 'menu')),
        CHECK ((status = 'cut' AND receipt_id IS NOT NULL)
            OR (status <> 'cut' AND receipt_id IS NULL)),
        CHECK (kind = 'menu' OR bridge_id IS NOT NULL)
    )''')
    columns = _column_names(db, 'offers')
    if columns and 'kind' not in columns:
        # 升级旧账：旧原单全是固定桥普通单。
        db.execute('ALTER TABLE offers RENAME TO offers_legacy')
        db.execute('''CREATE TABLE offers (
            action_id INTEGER PRIMARY KEY,
            classroom_id TEXT NOT NULL REFERENCES classrooms(classroom_id),
            desk_id TEXT NOT NULL CHECK (desk_id IN ('A', 'B')),
            bridge_id TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'cut', 'declined')),
            receipt_id TEXT UNIQUE,
            kind TEXT NOT NULL DEFAULT 'single' CHECK (kind IN ('single', 'menu')),
            CHECK ((status = 'cut' AND receipt_id IS NOT NULL)
                OR (status <> 'cut' AND receipt_id IS NULL)),
            CHECK (kind = 'menu' OR bridge_id IS NOT NULL)
        )''')
        db.execute('''INSERT INTO offers
                      (action_id, classroom_id, desk_id, bridge_id, status, receipt_id, kind)
                      SELECT action_id, classroom_id, desk_id, bridge_id, status, receipt_id, 'single'
                      FROM offers_legacy''')
        db.execute('DROP TABLE offers_legacy')
    db.execute('CREATE INDEX IF NOT EXISTS offers_by_classroom ON offers(classroom_id, action_id)')
    db.execute('''CREATE TABLE IF NOT EXISTS menu_options (
        action_id INTEGER NOT NULL REFERENCES offers(action_id),
        bridge_id TEXT NOT NULL,
        position INTEGER NOT NULL,
        PRIMARY KEY (action_id, bridge_id),
        UNIQUE (action_id, position)
    )''')


def get_offer(db: sqlite3.Connection, action_id: int) -> Offer:
    if type(action_id) is not int or not 0 < action_id <= 2**63 - 1:
        raise ValueError('原动作号须为有效的正整数')
    row = db.execute('''SELECT action_id, classroom_id, desk_id, bridge_id, status, receipt_id, kind
                        FROM offers WHERE action_id = ?''', (action_id,)).fetchone()
    if row is None:
        raise LookupError(f'未知原动作 {action_id}')
    return Offer(*row)


def list_classroom_offers(db: sqlite3.Connection, classroom_id: str) -> tuple[Offer, ...]:
    rows = db.execute('''SELECT action_id, classroom_id, desk_id, bridge_id, status, receipt_id, kind
                         FROM offers WHERE classroom_id = ? ORDER BY action_id''', (classroom_id,))
    return tuple(Offer(*row) for row in rows)


def classroom_has_menu(db: sqlite3.Connection, classroom_id: str) -> bool:
    row = db.execute('SELECT 1 FROM offers WHERE classroom_id = ? AND kind = "menu" LIMIT 1',
                     (classroom_id,)).fetchone()
    return row is not None


def list_menu_options(db: sqlite3.Connection, action_id: int) -> tuple[str, ...]:
    rows = db.execute('SELECT bridge_id FROM menu_options WHERE action_id = ? ORDER BY position',
                      (action_id,))
    return tuple(row[0] for row in rows)


def store_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str, bridge_id: str) -> Offer:
    """在教师的资格核定事务内保存普通固定桥原单。"""
    cursor = db.execute('''INSERT INTO offers (classroom_id, desk_id, bridge_id, kind)
                           VALUES (?, ?, ?, 'single')''',
                        (classroom_id, desk_id, bridge_id))
    return get_offer(db, cursor.lastrowid)


def store_menu_offer(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                     minimum: str, options: tuple[str, ...]) -> Offer:
    """在教师的菜单核定事务内保存任选原单，bridge_id 先记保底桥。"""
    cursor = db.execute('''INSERT INTO offers (classroom_id, desk_id, bridge_id, kind)
                           VALUES (?, ?, ?, 'menu')''',
                        (classroom_id, desk_id, minimum))
    action_id = cursor.lastrowid
    db.executemany('INSERT INTO menu_options (action_id, bridge_id, position) VALUES (?, ?, ?)',
                   [(action_id, bridge_id, position) for position, bridge_id in enumerate(options)])
    return get_offer(db, action_id)


def record_verified_outcome(db: sqlite3.Connection, action_id: int, status: str,
                            receipt_id: str | None, bridge_id: str | None = None) -> Offer:
    """只写入尚未核实的原单，返回教师账上的既成结局。"""
    if status not in ('cut', 'declined') or (status == 'cut') != bool(receipt_id):
        raise ValueError('无法记入不完整的桌端终局')
    if status == 'cut' and not isinstance(bridge_id, str):
        raise ValueError('实剪终局须指出实际纸桥')
    if status == 'cut':
        db.execute('''UPDATE offers SET status = ?, receipt_id = ?, bridge_id = ?
                      WHERE action_id = ? AND status = 'pending' ''',
                   (status, receipt_id, bridge_id, action_id))
    else:
        db.execute('''UPDATE offers SET status = ?, receipt_id = ?
                      WHERE action_id = ? AND status = 'pending' ''',
                   (status, receipt_id, action_id))
    return get_offer(db, action_id)
