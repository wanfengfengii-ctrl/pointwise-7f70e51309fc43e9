import sqlite3
from dataclasses import dataclass

from review.collect import collect_review_inputs, refresh_classroom_outcomes
from review.diagram import ReviewDiagram, build_diagram
from review.snapshot import decode_diagram, encode_diagram
from teacher.classroom import get_classroom, seal_classroom
from teacher.reconcile import OutcomeReader


@dataclass(frozen=True)
class FinishResult:
    status: str
    pending: tuple[int, ...] = ()
    diagram: ReviewDiagram | None = None


def initialize_review_archive(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS reviews (
        review_id TEXT PRIMARY KEY,
        classroom_id TEXT NOT NULL UNIQUE REFERENCES classrooms(classroom_id),
        snapshot TEXT NOT NULL
    )''')


def get_review(db: sqlite3.Connection, review_id: str) -> ReviewDiagram | None:
    row = db.execute('SELECT snapshot FROM reviews WHERE review_id = ?', (review_id,)).fetchone()
    return None if row is None else decode_diagram(row[0])


def _previous(db: sqlite3.Connection, classroom_id: str, review_id: str) -> ReviewDiagram | None:
    diagram = get_review(db, review_id)
    if diagram is not None and diagram.classroom_id != classroom_id:
        raise ValueError('课后图号已用于另一课堂')
    return diagram


def finish_classroom(db: sqlite3.Connection, classroom_id: str, review_id: str,
                     reader: OutcomeReader | None = None) -> FinishResult:
    if not isinstance(review_id, str) or not review_id.strip():
        raise ValueError('课后图号须为非空文本')
    previous = _previous(db, classroom_id, review_id)
    if previous is not None:
        return FinishResult('signed', diagram=previous)
    refresh_classroom_outcomes(db, classroom_id, reader)

    with db:
        db.execute('BEGIN IMMEDIATE')
        previous = _previous(db, classroom_id, review_id)
        if previous is not None:
            return FinishResult('signed', diagram=previous)
        if get_classroom(db, classroom_id).sealed:
            raise ValueError('课堂已有签存图，请按原图号复领')
        # 回报核对时可发新单，因此在与发单一致的写入边界重新取原单全集。
        inputs = collect_review_inputs(db, classroom_id)
        if inputs.pending:
            return FinishResult('pending', inputs.pending)
        diagram = build_diagram(review_id, inputs)
        db.execute('INSERT INTO reviews VALUES (?, ?, ?)',
                   (review_id, classroom_id, encode_diagram(diagram)))
        seal_classroom(db, classroom_id)
        return FinishResult('signed', diagram=diagram)
