from __future__ import annotations

from typing import Any

from app.features.registry import FeatureSpec
from app.session.state import HistoryEntry


def extract_field(event: dict[str, Any], field_name: str) -> Any:
    if field_name == "cp_account_id":
        cp = event.get("counterparty")
        return cp.get("account_id") if isinstance(cp, dict) else None
    if field_name == "customer_id":
        cust = event.get("customer")
        return cust.get("id") if isinstance(cust, dict) else None
    return event.get(field_name)


def compute_feature(
    spec: FeatureSpec,
    history: list[HistoryEntry],
    current_event: dict[str, Any],
    current_ts: int,
) -> Any:
    group_key = extract_field(current_event, spec.group_by)
    if group_key is None:
        return None

    min_ts = (current_ts - spec.window_s) if spec.window_s is not None else None

    matches: list[tuple[int, dict[str, Any]]] = []
    for entry in history:
        if entry.ts_epoch > current_ts:
            continue
        if min_ts is not None and entry.ts_epoch < min_ts:
            continue
        ev = entry.event
        if ev.get("type") not in spec.event_types:
            continue
        if spec.predicate is not None and not spec.predicate(ev):
            continue
        if extract_field(ev, spec.group_by) == group_key:
            matches.append((entry.ts_epoch, ev))

    if spec.include_current and current_event.get("type") in spec.event_types:
        if spec.predicate is None or spec.predicate(current_event):
            matches.append((current_ts, current_event))

    if spec.agg == "count":
        return len(matches)

    if spec.agg == "distinct":
        assert spec.value_field is not None
        vals = {
            v
            for _, ev in matches
            if (v := extract_field(ev, spec.value_field)) is not None
        }
        return len(vals)

    if spec.agg == "sum":
        assert spec.value_field is not None
        total = 0
        for _, ev in matches:
            v = extract_field(ev, spec.value_field)
            if v is not None:
                total += v
        return total

    if spec.agg == "max":
        assert spec.value_field is not None
        best = None
        for _, ev in matches:
            v = extract_field(ev, spec.value_field)
            if v is not None and (best is None or v > best):
                best = v
        return best

    if spec.agg == "latest":
        assert spec.value_field is not None
        for _, ev in reversed(matches):
            v = extract_field(ev, spec.value_field)
            if v is not None:
                return v
        return None

    if spec.agg == "mins_since":
        if not matches:
            return None
        prev_ts = max(ts for ts, _ in matches)
        return (current_ts - prev_ts) // 60

    return None
