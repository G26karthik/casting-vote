import json
from dataclasses import dataclass
from enum import Enum
class ExpenseCategory(Enum):
    GROCERIES = "groceries"
    TRANSPORT = "transport"
    DINING = "dining"
    SALARY = "salary"
    UTILITIES = "utilities"
    RENT = "rent"
    CLOUD_STORAGE = "cloud_storage"
    SHOPPING = "shopping"
    STREAMING = "streaming"
    DEBT_REPAYMENT = "debt_repayment"
    ENTERTAINMENT = "entertainment"
    INSURANCE = "insurance"
    MUSIC_SUBSCRIPTION = "music_subscription"
    HEALTHCARE = "healthcare"
    DELIVERY_MEMBERSHIP = "delivery_membership"
    EDUCATION = "education"
    HOUSING = "housing"
    GYM = "gym"
    FAMILY_SUPPORT = "family_support"
    INVESTMENT = "investment"
    WORK_EXPENSE = "work_expense"
    WINDFALL = "windfall"
class FlowKind:
    SETTLED_RECURRING_PROJECTION = 1
@dataclass(frozen=True)
class CashFlow:
    flow_date: int
    amount: int
    kind: int
    label: str
@dataclass(frozen=True)
class FlexibleStreamCandidate:
    category: ExpenseCategory
    description: str
    canonical_event_id: str
@dataclass(frozen=True)
class StopChange:
    event_id: str
@dataclass(frozen=True)
class ReduceChange:
    event_id: str
    new_amount: int
SpendingChange = Decimal = None
def apply_spending_changes_to_flows(
    flows, changes, stream_candidates,
) :
    """Apply savings from spending changes to forward cash flows.
    
    - 'stop:<event_id>': completely cancels future occurrences of that recurring stream.
    - 'reduce_to:<event_id>:<new_amount>': reduces debit of future occurrences to new_amount.
    Only applies to FlowKind.SETTLED_RECURRING_PROJECTION; never touches reserved pending
    debits, explicit scheduled events, or essential variable spend.
    """
    if not changes:
        return flows

    event_to_stream = {sc.canonical_event_id: sc for sc in stream_candidates}
    modified_flows: list = []

    stop_descriptions: list = []
    reduce_map: dict = {}

    for ch in changes:
        sc = event_to_stream.get(ch.event_id)
        if sc is None:
            continue
        if isinstance(ch, StopChange):
            stop_descriptions.append(sc.description)
        elif isinstance(ch, ReduceChange):
            reduce_map[sc.description] = ch.new_amount

    def _matches_stream(stream_desc: str, flow_lbl: str) -> bool:
        s_clean = stream_desc.strip().lower()
        lbl_clean = flow_lbl.strip().lower()
        if lbl_clean.endswith(" (reduced)"):
            lbl_clean = lbl_clean[:-10].strip()
        if ": " in lbl_clean:
            desc_part = lbl_clean.split(": ", 1)[1].strip()
            return desc_part == s_clean
        return lbl_clean == s_clean or lbl_clean == f"recurring {s_clean}"

    for flow in flows:
        if flow.kind != FlowKind.SETTLED_RECURRING_PROJECTION:
            modified_flows.append(flow)
            continue

        matched_stop = False
        matched_reduce = None

        flow_lbl = flow.label.lower()
        for s_desc in stop_descriptions:
            if _matches_stream(s_desc, flow_lbl):
                matched_stop = True
                break

        if matched_stop:
            # Flow is completely stopped
            continue

        for r_desc, min_amt in reduce_map.items():
            if _matches_stream(r_desc, flow_lbl):
                matched_reduce = min_amt
                break

        if matched_reduce is not None:
            # Debit flow amount is negative Decimal; reduce magnitude to matched_reduce
            new_amt = -abs(matched_reduce)
            modified_flows.append(
                CashFlow(
                    flow_date=flow.flow_date,
                    amount=new_amt,
                    kind=flow.kind,
                    label=flow.label + " (reduced)",
                )
            )
        else:
            modified_flows.append(flow)

    return tuple(modified_flows)
