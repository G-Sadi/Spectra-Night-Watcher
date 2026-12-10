from __future__ import annotations

from typing import Any

from app.session.state import OpenHold, SessionState


def credit(state: SessionState, account_id: str, amount: int) -> int:
    state.accounts[account_id] += amount
    return state.available_balance(account_id)


def apply_money_out(state: SessionState, event: dict[str, Any], decision: str) -> int:
    account_id: str = event["account_id"]
    amount: int = event["amount"]

    if decision == "APPROVE":
        state.accounts[account_id] -= amount
        if event["type"] == "TRANSFER" and event["counterparty"]["kind"] == "INTERNAL":
            cp_acc = event["counterparty"]["account_id"]
            state.accounts[cp_acc] += amount
    elif decision == "HOLD":
        state.reserved[account_id] = state.reserved.get(account_id, 0) + amount
        cp = event.get("counterparty")
        state.open_holds[event["seq"]] = OpenHold(
            seq=event["seq"],
            account_id=account_id,
            amount=amount,
            event_type=event["type"],
            counterparty_account_id=cp["account_id"] if cp else None,
            counterparty_kind=cp["kind"] if cp else None,
        )

    return state.available_balance(account_id)


def release_hold(state: SessionState, hold: OpenHold) -> None:
    state.reserved[hold.account_id] -= hold.amount


def capture_hold(state: SessionState, hold: OpenHold) -> None:
    state.reserved[hold.account_id] -= hold.amount
    state.accounts[hold.account_id] -= hold.amount
    if (
        hold.event_type == "TRANSFER"
        and hold.counterparty_kind == "INTERNAL"
        and hold.counterparty_account_id is not None
    ):
        state.accounts[hold.counterparty_account_id] += hold.amount
