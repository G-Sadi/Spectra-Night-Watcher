from __future__ import annotations

from typing import Any

from app.api.errors import UnknownAccountError, UnknownSessionError
from app.api.validation import MONEY_IN_TYPES, dhaka_hour_bucket
from app.config import settings
from app.domain.ledger import apply_money_out, credit
from app.domain.verdicts import handle_analyst_verdict
from app.features.facts import compute_referenced_facts
from app.rules.evaluator import evaluate_ruleset
from app.rules.models import CompiledRule
from app.session.registry import session_registry
from app.session.state import HistoryEntry, SessionState

_ACK_REPLY: dict[str, Any] = {
    "decision": "ACK",
    "reason_codes": ["NONE"],
    "matched_rules": [],
    "actions": [],
}


def _record_history(state: SessionState, event: dict[str, Any], ts_epoch: int, decision: str) -> None:
    entry = HistoryEntry(seq=event["seq"], event=event, ts_epoch=ts_epoch, decision=decision)
    state.processed_events[entry.seq] = entry
    state.history.append(entry)


def process_event(
    event: dict[str, Any],
    ts_epoch: int,
    *,
    compiled_rules: list[CompiledRule] | None = None,
) -> dict[str, Any]:
    event_type: str = event["type"]
    session_id: str = event["session_id"]

    if event_type == "SESSION_START":
        cfg = event["config"]
        accounts = {acc["account_id"]: acc["balance"] for acc in cfg["accounts"]}
        reserved = {acc_id: 0 for acc_id in accounts}
        hold_cap = cfg.get("hold_capacity_per_hour") or settings.default_hold_capacity_per_hour
        state = SessionState(
            session_id=session_id,
            accounts=accounts,
            reserved=reserved,
            hold_capacity_per_hour=hold_cap,
            active_rules=compiled_rules or [],
        )
        session_registry.put(state)
        _record_history(state, event, ts_epoch, "ACK")
        return dict(_ACK_REPLY)

    state = session_registry.get(session_id)
    if state is None:
        raise UnknownSessionError(session_id)

    if event_type == "RULES_UPDATE":
        state.active_rules = compiled_rules or []
        _record_history(state, event, ts_epoch, "ACK")
        return dict(_ACK_REPLY)

    if event_type == "ANALYST_VERDICT":
        handle_analyst_verdict(state, event)
        _record_history(state, event, ts_epoch, "ACK")
        return dict(_ACK_REPLY)

    # Money event: validate account existence before mutating anything
    account_id: str = event["account_id"]
    if not state.has_account(account_id):
        raise UnknownAccountError(account_id)

    if event_type == "TRANSFER" and event["counterparty"]["kind"] == "INTERNAL":
        cp_acc = event["counterparty"]["account_id"]
        if not state.has_account(cp_acc):
            raise UnknownAccountError(cp_acc)

    amount: int = event["amount"]

    if event_type in MONEY_IN_TYPES:
        balance_after = credit(state, account_id, amount)
        _record_history(state, event, ts_epoch, "APPROVE")
        return {
            "decision": "APPROVE",
            "reason_codes": ["NONE"],
            "matched_rules": [],
            "actions": [],
            "balance_after": balance_after,
            "explanation": f"Credited {amount} via {event_type} to {account_id}.",
        }

    # Money-out 7-step decision pipeline
    # Step 1: Frozen check
    if account_id in state.frozen:
        balance_after = state.available_balance(account_id)
        _record_history(state, event, ts_epoch, "DECLINE")
        return {
            "decision": "DECLINE",
            "reason_codes": ["ACCOUNT_FROZEN"],
            "matched_rules": [],
            "actions": [],
            "facts": {},
            "balance_after": balance_after,
            "explanation": f"Declined {event_type} of {amount}: account {account_id} is frozen.",
        }

    # Step 2: Insufficient funds check
    if state.available_balance(account_id) < amount:
        balance_after = state.available_balance(account_id)
        _record_history(state, event, ts_epoch, "DECLINE")
        return {
            "decision": "DECLINE",
            "reason_codes": ["INSUFFICIENT_FUNDS"],
            "matched_rules": [],
            "actions": [],
            "facts": {},
            "balance_after": balance_after,
            "explanation": f"Declined {event_type} of {amount}: insufficient available funds on {account_id}.",
        }

    # Step 3: Compute referenced facts & evaluate enabled rules
    facts = compute_referenced_facts(state, event, ts_epoch, state.active_rules)
    eval_result = evaluate_ruleset(state.active_rules, event, facts)

    decision = eval_result.decision
    reason_codes = list(eval_result.reason_codes)
    matched_rules = list(eval_result.matched_rules)

    # Step 4: Hold capacity check
    if decision == "HOLD":
        hour_bucket = dhaka_hour_bucket(event["ts"])
        used = state.hold_counts_by_hour.get(hour_bucket, 0)
        if used >= state.hold_capacity_per_hour:
            decision = "APPROVE"
            reason_codes = ["HOLD_CAPACITY_EXCEEDED"]
        else:
            state.hold_counts_by_hour[hour_bucket] = used + 1

    # Step 5: Freeze action on DECLINE if any matched DECLINE rule has freeze=True
    actions: list[dict[str, str]] = []
    if decision == "DECLINE" and eval_result.should_freeze:
        actions.append({"type": "FREEZE", "account_id": account_id})
        state.frozen.add(account_id)

    # Step 6 & 7: Apply ledger and record history
    balance_after = apply_money_out(state, event, decision)
    _record_history(state, event, ts_epoch, decision)

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "actions": actions,
        "facts": facts,
        "balance_after": balance_after,
        "explanation": (
            f"{decision} {event_type} of {amount} on {account_id} "
            f"(reasons: {', '.join(reason_codes)})."
        ),
    }
