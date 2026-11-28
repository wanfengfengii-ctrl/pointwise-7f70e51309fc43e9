import json
import sqlite3
from dataclasses import asdict, dataclass

from brief.preview import StepPreview
from brief.steps import BriefStep


@dataclass(frozen=True)
class PublishedCard:
    classroom_id: str
    sheet_id: str
    steps: tuple[BriefStep, ...]
    previews: tuple[StepPreview, ...]


def initialize_brief_store(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS briefs (
        classroom_id TEXT PRIMARY KEY REFERENCES classrooms(classroom_id),
        sheet_id TEXT NOT NULL REFERENCES sheets(sheet_id),
        content TEXT NOT NULL
    )''')


def save_published_brief(db: sqlite3.Connection, card: PublishedCard) -> None:
    payload = {'steps': [asdict(step) for step in card.steps],
               'previews': [asdict(preview) for preview in card.previews]}
    db.execute('''INSERT INTO briefs (classroom_id, sheet_id, content) VALUES (?, ?, ?)
                  ON CONFLICT(classroom_id) DO UPDATE SET content = excluded.content''',
               (card.classroom_id, card.sheet_id, json.dumps(payload, ensure_ascii=False)))


def get_published_brief(db: sqlite3.Connection, classroom_id: str) -> PublishedCard | None:
    row = db.execute('SELECT sheet_id, content FROM briefs WHERE classroom_id = ?',
                     (classroom_id,)).fetchone()
    if row is None:
        return None
    content = json.loads(row[1])
    steps = tuple(BriefStep(step['label'], tuple(step['bridges'])) for step in content['steps'])
    previews = tuple(StepPreview(tuple(preview['removed']), tuple(tuple(pair) for pair in preview['centers']),
                                 tuple(preview['detached'])) for preview in content['previews'])
    return PublishedCard(classroom_id, row[0], steps, previews)
