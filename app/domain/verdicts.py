from __future__ import annotations

from typing import Any

from app.domain.ledger import capture_hold, release_hold
from app.session.state import SessionState


def handle_analyst_verdict(state: SessionState, event: dict[str, Any]) -> None:
    ref_seq: int = event["ref_seq"]
    verdict: str = event["verdict"]

    if ref_seq in state.open_holds:
        hold = state.open_holds.pop(ref_seq)
        if verdict == "FRAUD":
            release_hold(state, hold)
        elif verdict == "LEGIT":
            capture_hold(state, hold)

    if verdict == "FRAUD":
        prior = state.processed_events.get(ref_seq)
        if prior is not None and prior.event.get("type") == "TRANSFER":
            cp_acc = prior.event["counterparty"]["account_id"]
            state.confirmed_fraud_payees.add(cp_acc)
