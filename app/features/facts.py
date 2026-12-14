from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from app.features.compute import compute_feature
from app.features.registry import FEATURE_SPECS
from app.session.state import SessionState

if TYPE_CHECKING:
    from app.rules.models import CompiledRule


BUILTIN_FACTS = frozenset({
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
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

    if keyword == "txn.hour":
        ts_str = event.get("ts")
        if not isinstance(ts_str, str) or len(ts_str) < 13:
            return None
        return int(ts_str[11:13])

    if keyword == "txn.geo_is_home":
        geo = event.get("geo")
        cust = event.get("customer")
        home_geo = cust.get("home_geo") if isinstance(cust, dict) else None
        if geo is None or home_geo is None:
            return None
        return geo == home_geo

    if keyword == "txn.amount_pct_of_monthly_avg":
        amount = event.get("amount")
        if account_id is None or type(amount) is not int:
            return None
        cust = event.get("customer")
        avg = cust.get("avg_monthly_out") if isinstance(cust, dict) else None
        if type(avg) is not int:
            avg = state.avg_monthly_out.get(account_id, 0)
        return (amount * 100) // max(1, avg)

    # Transfer-only counterparty facts
    if event.get("type") != "TRANSFER":
        return None
    cp = event.get("counterparty")
    if not isinstance(cp, dict):
        return None

    if keyword == "counterparty.is_new":
        return cp.get("first_seen") is None

    if keyword == "counterparty.first_seen_days":
        first_seen = cp.get("first_seen")
        ts_str = event.get("ts")
        if first_seen is None or not isinstance(ts_str, str):
            return None
        ts_date = datetime.fromisoformat(ts_str).date()
        fs_date = (
            date.fromisoformat(first_seen)
            if len(first_seen) == 10
            else datetime.fromisoformat(first_seen).date()
        )
        return (ts_date - fs_date).days

    if keyword == "counterparty.confirmed_fraud":
        return cp["account_id"] in state.confirmed_fraud_payees

    if keyword == "counterparty.mins_since_beneficiary_add":
        cust = event.get("customer")
        cust_id = cust.get("id") if isinstance(cust, dict) else None
        cp_acc = cp.get("account_id")
        if cust_id is None or cp_acc is None:
            return None
        for entry in reversed(state.history):
            if entry.ts_epoch > ts_epoch:
                continue
            ev = entry.event
            if ev.get("type") != "BENEFICIARY_ADD":
                continue
            ev_cust = ev.get("customer")
            ev_ben = ev.get("beneficiary")
            if (
                isinstance(ev_cust, dict)
                and ev_cust.get("id") == cust_id
                and isinstance(ev_ben, dict)
                and ev_ben.get("account_id") == cp_acc
            ):
                return (ts_epoch - entry.ts_epoch) // 60
        return None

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
