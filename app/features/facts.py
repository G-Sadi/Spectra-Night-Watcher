from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.api.validation import parse_dhaka_ts
from app.features.compute import compute_feature
from app.features.registry import FEATURE_SPECS
from app.session.state import SessionState

if TYPE_CHECKING:
    from app.rules.models import CompiledRule


BUILTIN_FACTS = frozenset({
    "account.balance",
    "account.frozen",
    "account.open_holds",
    "counterparty.confirmed_fraud",
    "counterparty.is_new",
    "counterparty.age_days",
    "tx.hour_dhaka",
    "tx.is_night",
})


def resolve_event_field(event: dict[str, Any], keyword: str) -> Any:
    """Resolve `event.*` dotted path directly from the event dict."""
    if not keyword.startswith("event."):
        return None
    parts = keyword[len("event."):].split(".")
    cur: Any = event
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def resolve_builtin_fact(
    state: SessionState,
    event: dict[str, Any],
    ts_epoch: int,
    keyword: str,
) -> Any:
    account_id = event.get("account_id")

    if keyword == "account.balance":
        if account_id is None or not state.has_account(account_id):
            return None
        return state.available_balance(account_id)

    if keyword == "account.frozen":
        if account_id is None:
            return None
        return account_id in state.frozen

    if keyword == "account.open_holds":
        if account_id is None:
            return None
        return sum(1 for h in state.open_holds.values() if h.account_id == account_id)

    if keyword == "counterparty.confirmed_fraud":
        cp = event.get("counterparty")
        if not isinstance(cp, dict):
            return None
        return cp["account_id"] in state.confirmed_fraud_payees

    if keyword == "counterparty.is_new":
        cp = event.get("counterparty")
        if not isinstance(cp, dict):
            return None
        return cp.get("first_seen") is None

    if keyword == "counterparty.age_days":
        cp = event.get("counterparty")
        if not isinstance(cp, dict):
            return None
        first_seen = cp.get("first_seen")
        if first_seen is None:
            return None
        fs_epoch = parse_dhaka_ts(first_seen, "counterparty.first_seen")
        return max(0, (ts_epoch - fs_epoch) // 86400)

    if keyword == "tx.hour_dhaka":
        ts_str = event.get("ts")
        if not isinstance(ts_str, str) or len(ts_str) < 13:
            return None
        return int(ts_str[11:13])

    if keyword == "tx.is_night":
        ts_str = event.get("ts")
        if not isinstance(ts_str, str) or len(ts_str) < 13:
            return None
        hour = int(ts_str[11:13])
        return hour >= 22 or hour < 6

    return None


def compute_referenced_facts(
    state: SessionState,
    event: dict[str, Any],
    ts_epoch: int,
    rules: list[CompiledRule],
) -> dict[str, Any]:
    """Compute facts for every built-in fact and f.* feature referenced by ANY enabled rule."""
    referenced: set[str] = set()
    for rule in rules:
        if rule.enabled:
            referenced.update(rule.referenced_keywords)

    facts: dict[str, Any] = {}
    for kw in sorted(referenced):
        if kw.startswith("event."):
            continue
        if kw in BUILTIN_FACTS:
            facts[kw] = resolve_builtin_fact(state, event, ts_epoch, kw)
        elif kw in FEATURE_SPECS:
            facts[kw] = compute_feature(FEATURE_SPECS[kw], state.history, event, ts_epoch)
        else:
            facts[kw] = None
    return facts
