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
        avg_monthly_out={"acc_1": 2000, "acc_2": 0},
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
            event={"type": "TRANSFER", "account_id": "acc_1", "amount": 500, "device_id": "d1", "geo": "Dhaka"},
            ts_epoch=1000,
            decision="APPROVE",
        ),
        HistoryEntry(
            seq=2,
            event={"type": "TRANSFER", "account_id": "acc_1", "amount": 700, "device_id": "d1", "geo": "Dhaka"},
            ts_epoch=2800,
            decision="DECLINE",
        ),
    ]
    cur = {"type": "TRANSFER", "account_id": "acc_1", "amount": 300, "device_id": "d1", "geo": "Dhaka"}

    assert compute_feature(FEATURE_SPECS["f.out_count_30m"], history, cur, 2800) == 2
    assert compute_feature(FEATURE_SPECS["f.out_sum_30m"], history, cur, 2800) == 1200
    assert compute_feature(FEATURE_SPECS["f.out_sum_30m_inc"], history, cur, 2800) == 1500
    assert compute_feature(FEATURE_SPECS["f.mins_since_out"], history, cur, 2890) == 1


def test_missing_grouping_key_and_empty_defaults() -> None:
    cur_no_cp = {"type": "CARD_TXN", "account_id": "acc_1", "card_id": "card_1", "amount": 100}
    assert compute_feature(FEATURE_SPECS["f.cp_senders_30m"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.out_count_10m"], [], cur_no_cp, 1000) == 0
    assert compute_feature(FEATURE_SPECS["f.out_sum_15m"], [], cur_no_cp, 1000) == 0
    assert compute_feature(FEATURE_SPECS["f.devices_60m"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.card_max_30m"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.last_memo"], [], cur_no_cp, 1000) is None
    assert compute_feature(FEATURE_SPECS["f.mins_since_out"], [], cur_no_cp, 1000) is None


def test_builtin_facts_and_referenced_filtering() -> None:
    state = _make_state()
    state.history.append(
        HistoryEntry(
            seq=1,
            event={
                "type": "BENEFICIARY_ADD",
                "customer": {"id": "c1"},
                "beneficiary": {"account_id": "acc_2", "bank": "B", "name": "N"},
            },
            ts_epoch=1000,
            decision="ACK",
        )
    )
    rules = [
        CompiledRule(
            id="r1",
            priority=1,
            enabled=True,
            action="HOLD",
            reason_code="RC1",
            condition=LeafCondition("event.amount", "gt", 100),
            referenced_keywords=frozenset({
                "event.amount",
                "account.balance",
                "txn.hour",
                "txn.geo_is_home",
                "txn.amount_pct_of_monthly_avg",
                "counterparty.first_seen_days",
                "counterparty.mins_since_beneficiary_add",
            }),
        ),
        CompiledRule(
            id="r2",
            priority=2,
            enabled=False,
            action="DECLINE",
            reason_code="RC2",
            condition=LeafCondition("f.out_count_10m", "gt", 3),
            referenced_keywords=frozenset({"f.out_count_10m"}),
        ),
    ]
    ev = {
        "type": "TRANSFER",
        "account_id": "acc_1",
        "amount": 500,
        "ts": "2026-12-10T23:00:00+06:00",
        "customer": {"id": "c1", "home_geo": "Dhaka", "avg_monthly_out": 2000},
        "geo": "Sylhet",
        "counterparty": {
            "account_id": "acc_2",
            "bank": "B",
            "name": "N",
            "first_seen": "2026-12-07",
        },
    }
    facts = compute_referenced_facts(state, ev, 1360, rules)
    assert facts == {
        "account.balance": 10000,
        "counterparty.first_seen_days": 3,
        "counterparty.mins_since_beneficiary_add": 6,
        "txn.amount_pct_of_monthly_avg": 25,
        "txn.geo_is_home": False,
        "txn.hour": 23,
    }


def test_sim_swap_failed_logins_and_small_card() -> None:
    history = [
        HistoryEntry(
            seq=1,
            event={"type": "SIM_SWAP", "customer": {"id": "c1"}},
            ts_epoch=1000,
            decision="ACK",
        ),
        HistoryEntry(
            seq=2,
            event={"type": "LOGIN", "customer": {"id": "c1"}, "device_id": "d1", "success": False},
            ts_epoch=1200,
            decision="ACK",
        ),
        HistoryEntry(
            seq=3,
            event={"type": "LOGIN", "customer": {"id": "c1"}, "device_id": "d1", "success": False},
            ts_epoch=1500,
            decision="ACK",
        ),
        HistoryEntry(
            seq=4,
            event={"type": "CARD_TXN", "account_id": "acc_1", "card_id": "card_1", "amount": 50},
            ts_epoch=1600,
            decision="APPROVE",
        ),
    ]
    cur_tx = {"type": "TRANSFER", "account_id": "acc_1", "customer": {"id": "c1"}}
    assert compute_feature(FEATURE_SPECS["f.mins_since_sim_swap"], history, cur_tx, 2800) == 30
    assert compute_feature(FEATURE_SPECS["f.failed_logins_45m"], history, cur_tx, 2800) == 2

    cur_card = {"type": "CARD_TXN", "account_id": "acc_1", "card_id": "card_1", "amount": 500}
    assert compute_feature(FEATURE_SPECS["f.small_card_10m"], history, cur_card, 1800) == 1
