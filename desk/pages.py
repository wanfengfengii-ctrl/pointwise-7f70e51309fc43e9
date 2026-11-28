import sqlite3
from html import escape
from urllib.parse import urlencode

from desk.cutting import submit_desk_action
from desk.decisions import DeskOutcome
from desk.forms import parse_action_form, render_action_form
from desk.receive import claim_offer, get_bound_offer
from teacher.ledger import get_offer
from teacher.menu import menu_options_for


def _render(outcome: DeskOutcome) -> str:
    classroom = escape(outcome.classroom_id, quote=True)
    shown_bridge = escape(outcome.bridge_id or '待选', quote=True)
    brief_url = escape('/brief?' + urlencode({'classroom': outcome.classroom_id}), quote=True)
    if outcome.status == 'claimed':
        result = render_action_form(outcome.classroom_id, outcome.desk_id, outcome.action_id,
                                    outcome.options)
        if outcome.options:
            options = '、'.join(escape(bridge, quote=True) for bridge in outcome.options)
            result = f'<p data-options="{options}">本单可选 {options}</p>' + result
    elif outcome.receipt is not None:
        number = escape(outcome.receipt.receipt_id, quote=True)
        result = f'<p>已实剪。原收据 <output data-receipt="{number}">{number}</output></p>'
    else:
        result = '<p>已放弃。此原动作不能再实剪。</p>'
    return (f'<main data-classroom="{classroom}" data-desk="{outcome.desk_id}" '
            f'data-action="{outcome.action_id}" data-bridge="{shown_bridge}" '
            f'data-state="{outcome.status}">'
            f'<h1>{outcome.desk_id} 桌 · 剪线 {shown_bridge}</h1>'
            f'<p>课堂 {classroom} · 原动作 {outcome.action_id}</p>{result}'
            f'<p><a href="{brief_url}">查看本轮带课卡</a></p></main>')


def render_desk_page(db: sqlite3.Connection, classroom_id: str, desk_id: str, action_id: int) -> str:
    return _render(claim_offer(db, classroom_id, desk_id, action_id))


def handle_desk_post(db: sqlite3.Connection, classroom_id: str, desk_id: str,
                     action_id: int, body: bytes) -> str:
    # 先按地址解析表单（表单字段不符返回 400，菜单外选桥返回 409），再核对原单归属（404），
    # 与普通单既有的异常边界保持一致。
    try:
        offer = get_offer(db, action_id)
    except LookupError:
        parse_action_form(body, classroom_id, desk_id, action_id, ())
        raise
    # 待办菜单单校验选项范围（菜单外选桥 409）；已结单只按菜单语法解析，
    # 由裁决层直接返回固定终局，旧页重投任何桥都不改写结果。
    settled = offer.status != 'pending'
    menu_options = menu_options_for(db, offer) if offer.is_menu and not settled else ()
    submission = parse_action_form(body, classroom_id, desk_id, action_id, menu_options,
                                   settled=settled and offer.is_menu)
    get_bound_offer(db, submission.classroom_id, submission.desk_id, submission.action_id)
    outcome = submit_desk_action(db, submission.classroom_id, submission.desk_id,
                                 submission.action_id, submission.choice, submission.bridge_id)
    return _render(outcome)
