from __future__ import annotations

from app.features.compute import compute_feature
from app.features.facts import compute_referenced_facts
from app.features.registry import FEATURE_SPECS
from app.rules.models import CompiledRule, LeafCondition
from app.session.state import HistoryEntry, SessionState


def _make_state() -> SessionState:
    return SessionState(
        session_id="s1",
        accounts={"acc_1": 10000, "acc_2": 5000},
        reserved={"acc_1": 0, "acc_2": 0},
        hold_capacity_per_hour=3,
    )


def test_six_include_current_features() -> None:
    inc_cur = {name for name, spec in FEATURE_SPECS.items() if spec.include_current}
    assert inc_cur == {
        "f.agents_90m",
        "f.card_max_120m",
        "f.cp_senders_30m",
        "f.out_sum_30m_inc",
        "f.senders_15m",
        "f.senders_to_cp_60m",
    }


def test_window_inclusive_and_mins_since_floor() -> None:
    history = [
        HistoryEntry(
            seq=1,
            event={"type": "TRANSFER", "account_id": "acc_1", "amount": 500, "device_id": "d1", "ip_country": "BD"},
            ts_epoch=1000,
            decision="APPROVE",
        ),
        HistoryEntry(
            seq=2,
            event={"type": "TRANSFER", "account_id": "acc_1", "amount": 700, "device_id": "d1", "ip_country": "BD"},
            ts_epoch=2800,  # 1800s later
            decision="DECLINE",  # DECLINE still counts in history!
        ),
    ]
    cur = {"type": "TRANSFER", "account_id": "acc_1", "amount": 300, "device_id": "d1", "ip_country": "BD"}

    # At t=2800, 30m window = [1000, 2800] inclusive -> both seq 1 and seq 2 match
    assert compute_feature(FEATURE_SPECS["f.out_count_30m"], history, cur, 2800) == 2
    assert compute_feature(FEATURE_SPECS["f.out_sum_30m"], history, cur, 2800) == 1200
    assert compute_feature(FEATURE_SPECS["f.out_sum_30m_inc"], history, cur, 2800) == 1500

    # mins_since_out at t=2890: (2890 - 2800) // 60 == 1
    assert compute_feature(FEATURE_SPECS["f.mins_since_out"], history, cur, 2890) == 1


def test_missing_grouping_key_and_empty_defaults() -> None:
    cur_no_cp = {"type": "CARD_TXN", "account_id": "acc_1", "amount": 100}
    # f.cp_senders_30m groups by cp_account_id -> missing -> None
    assert compute_feature(FEATURE_SPECS["f.cp_senders_30m"], [], cur_no_cp, 1000) is None

    # Empty defaults: 0 for count/distinct/sum, None for max/latest/mins_since
    assert compute_feature(FEATURE_SPECS["f.out_count_5m"], [], cur_no_cp, 1000) == 0
    assert compute_feature(FEATURE_SPECS["f.out_sum_5m"], [], cur_no_cp, 1000) == 0
    assert compute_feature(FEATURE_SPECS["f.distinct_devices_24h"], [], cur_no_cp, 1000) == 0
    assert compute_feature(FEATURE_SPECS["f.out_max_60m"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.last_ip_country"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.mins_since_out"], [], cur_no_cp, 1000) is None


def test_compute_referenced_facts_excludes_event_and_disabled() -> None:
    state = _make_state()
    rules = [
        CompiledRule(
            id="r1",
            priority=1,
            enabled=True,
            action="HOLD",
            reason_code="RC1",
            condition=LeafCondition("event.amount", "gt", 100),
            referenced_keywords=frozenset({"event.amount", "account.balance"}),
        ),
        CompiledRule(
            id="r2",
            priority=2,
            enabled=False,
            action="DECLINE",
            reason_code="RC2",
            condition=LeafCondition("f.out_count_5m", "gt", 3),
            referenced_keywords=frozenset({"f.out_count_5m"}),
        ),
    ]
    ev = {"type": "TRANSFER", "account_id": "acc_1", "amount": 200, "ts": "2026-12-10T23:00:00+06:00"}
    facts = compute_referenced_facts(state, ev, 1000, rules)
    assert facts == {"account.balance": 10000}
