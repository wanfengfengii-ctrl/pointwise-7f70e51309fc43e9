import sqlite3
from html import escape

from brief.repository import get_published_brief


def render_brief_page(db: sqlite3.Connection, classroom_id: str) -> str:
    card = get_published_brief(db, classroom_id)
    if card is None:
        raise LookupError('本课堂尚无已发布带课卡')
    items = []
    for step, preview in zip(card.steps, card.previews, strict=True):
        label = escape(step.label, quote=True)
        candidates = escape('、'.join(step.bridges)) if step.bridges else '无新增假剪'
        removed = escape('、'.join(preview.removed)) if preview.removed else '无'
        support = '、'.join(f'{escape(name)}：{"连通" if connected else "失连"}'
                           for name, connected in preview.centers) or '无具名花心'
        items.append(f'<li data-step="{label}"><h2>{label}</h2><p>本步候选 {candidates}</p>'
                     f'<p>累计假剪 {removed}</p><p>{support}</p></li>')
    body = '<ol>' + ''.join(items) + '</ol>' if items else '<p>带课卡无工序。</p>'
    return (f'<main><h1>带课卡 · {escape(card.classroom_id)}</h1>'
            f'<p>纸样 {escape(card.sheet_id)}。以下为试剪预演。</p>{body}</main>')
