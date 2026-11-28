import json
from dataclasses import asdict

from desk.decisions import CutReceipt
from review.diagram import BridgeMark, ReviewDiagram


def encode_diagram(diagram: ReviewDiagram) -> str:
    return json.dumps(asdict(diagram), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def decode_diagram(content: str) -> ReviewDiagram:
    data = json.loads(content)
    return ReviewDiagram(
        review_id=data['review_id'],
        classroom_id=data['classroom_id'],
        sheet_id=data['sheet_id'],
        frame=data['frame'],
        cut_bridges=tuple(data['cut_bridges']),
        centers=tuple(tuple(pair) for pair in data['centers']),
        bridge_marks=tuple(BridgeMark(**entry) for entry in data['bridge_marks']),
        receipts=tuple(CutReceipt(**entry) for entry in data['receipts']),
    )
