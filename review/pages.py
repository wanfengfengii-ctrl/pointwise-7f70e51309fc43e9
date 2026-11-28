import sqlite3
from html import escape

from review.archive import get_review


def render_review_page(db: sqlite3.Connection, review_id: str) -> str:
    diagram = get_review(db, review_id)
    if diagram is None:
        raise LookupError('该图号无已签课后图')
    rows = []
    for bridge in diagram.bridge_marks:
        bridge_id = escape(bridge.bridge_id, quote=True)
        mark, label = ('cut', '已剪') if bridge.cut else ('kept', '保留')
        rows.append(f'<tr data-bridge="{bridge_id}" data-mark="{mark}"><th scope="row">{bridge_id}</th>'
                    f'<td>{bridge.left}</td><td>{bridge.right}</td><td>{label}</td></tr>')
    centers = ''.join(f'<li>{escape(name)}：{"连通" if connected else "失连"}</li>'
                      for name, connected in diagram.centers)
    proofs = []
    for receipt in diagram.receipts:
        number = escape(receipt.receipt_id, quote=True)
        proofs.append(f'<li data-receipt="{number}" data-action="{receipt.action_id}" '
                      f'data-desk="{receipt.desk_id}" data-bridge="{escape(receipt.bridge_id, quote=True)}">'
                      f'{number} · 原动作 {receipt.action_id} · {receipt.desk_id} 桌 · '
                      f'{escape(receipt.bridge_id)}</li>')
    support = f'<ul>{centers}</ul>' if centers else '<p>无具名花心。</p>'
    receipts = f'<ul>{"".join(proofs)}</ul>' if proofs else '<p>本轮无实剪收据。</p>'
    return (f'<main><h1>课后图 · {escape(diagram.review_id)}</h1>'
            f'<p>课堂 {escape(diagram.classroom_id)} · 纸样 {escape(diagram.sheet_id)} · 外框节点 {diagram.frame}</p>'
            '<table><caption>纸桥和剪痕</caption><thead><tr><th>纸桥</th><th>端点一</th>'
            f'<th>端点二</th><th>结局</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            f'<h2>具名支撑</h2>{support}<h2>实剪收据</h2>{receipts}</main>')
