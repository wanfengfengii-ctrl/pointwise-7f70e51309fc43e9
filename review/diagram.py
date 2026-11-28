from dataclasses import dataclass

from desk.decisions import CutReceipt
from pattern.connectivity import measure_support
from review.collect import ReviewInputs


@dataclass(frozen=True)
class BridgeMark:
    bridge_id: str
    left: int
    right: int
    cut: bool


@dataclass(frozen=True)
class ReviewDiagram:
    review_id: str
    classroom_id: str
    sheet_id: str
    frame: int
    cut_bridges: tuple[str, ...]
    centers: tuple[tuple[str, bool], ...]
    bridge_marks: tuple[BridgeMark, ...]
    receipts: tuple[CutReceipt, ...]


def build_diagram(review_id: str, inputs: ReviewInputs) -> ReviewDiagram:
    if inputs.pending:
        raise ValueError('仍有待查原动作，无法生成最终图')
    receipts_by_action = {}
    for offer in inputs.offers:
        if offer.status != 'cut':
            continue
        if offer.receipt_id is None:
            raise ValueError(f'原动作 {offer.action_id} 缺少实剪收据')
        receipt = CutReceipt(offer.receipt_id, offer.classroom_id, offer.desk_id,
                             offer.action_id, offer.bridge_id)
        previous = receipts_by_action.setdefault(offer.action_id, receipt)
        if previous != receipt:
            raise ValueError(f'原动作 {offer.action_id} 的实剪出处不一致')

    receipts = tuple(receipts_by_action[action_id] for action_id in sorted(receipts_by_action))
    cut = {receipt.bridge_id for receipt in receipts}
    support = measure_support(inputs.sheet, cut)
    marks = tuple(BridgeMark(bridge.bridge_id, bridge.left, bridge.right, bridge.bridge_id in cut)
                  for bridge in inputs.sheet.bridges)
    return ReviewDiagram(review_id, inputs.classroom_id, inputs.sheet.sheet_id, inputs.sheet.frame,
                         tuple(sorted(cut)), support.centers, marks, receipts)
