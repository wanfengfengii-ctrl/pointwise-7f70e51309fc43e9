import sqlite3

from brief.preview import preview_steps
from brief.repository import PublishedCard, save_published_brief
from brief.steps import resolve_steps
from pattern.repository import get_sheet
from teacher.classroom import get_classroom


def publish_brief(db: sqlite3.Connection, classroom_id: str, sheet_id: str,
                  raw_steps: object) -> PublishedCard:
    with db:
        db.execute('BEGIN IMMEDIATE')
        classroom = get_classroom(db, classroom_id)
        if classroom.sheet_id != sheet_id:
            raise ValueError('带课卡须使用课堂绑定的纸样')
        if classroom.sealed:
            raise ValueError('已封班的课堂无法发布新卡')
        sheet = get_sheet(db, sheet_id)
        steps = resolve_steps(sheet, raw_steps)
        card = PublishedCard(classroom_id, sheet_id, steps, preview_steps(sheet, steps))
        save_published_brief(db, card)
        return card
