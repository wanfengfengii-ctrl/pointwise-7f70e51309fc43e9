import sqlite3
from html import escape
from urllib.parse import urlencode

from desk.cutting import submit_desk_action
from desk.decisions import DeskOutcome
from desk.forms import parse_action_form, render_action_form
from desk.receive import claim_offer


def _render(outcome: DeskOutcome) -> str:
    classroom = escape(outcome.classroom_id, quote=True)
    bridge = escape(outcome.bridge_id, quote=True)
    brief_url = escape('/brief?' + urlencode({'classroom': outcome.classroom_id}), quote=True)
    if outcome.status == 'claimed':
        result = render_action_form(outcome.classroom_id, outcome.desk_id, outcome.action_id)
    elif outcome.receipt is not None:
        number = escape(outcome.receipt.receipt_id, quote=True)
        result = f'<p>已实剪。原收据 <output data-receipt="{number}">{number}</output></p>'
    else:
        result = '<p>已放弃。此原动作不能再实剪。</p>'
    return (f'<main data-classroom="{classroom}" data-desk="{outcome.desk_id}" '
            f'data-action="{outcome.action_id}" data-bridge="{bridge}" data-state="{outcome.status}">'
            f'<h1>{outcome.desk_id} 桌 · 剪线 {bridge}</h1>'
            f'<p>课堂 {classroom} · 原动作 {outcome.action_id}</p>{result}'
            f'<p><a href="{brief_url}">查看本轮带课卡</a></p></main>')


def render_desk_page(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int) -> str:
    return _render(claim_offer(db, classroom_id, desk_id, action_id))


def handle_desk_post(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                     action_id: int, body: bytes) -> str:
    submission = parse_action_form(body, classroom_id, desk_id, action_id)
    outcome = submit_desk_action(db, submission.classroom_id, submission.desk_id,
                                 submission.action_id, submission.choice)
    return _render(outcome)
