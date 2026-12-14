from __future__ import annotations

import pytest

from app.domain.pipeline import process_event
from app.rules.compiler import clear_compile_cache
from app.rules.models import CompiledRule, LeafCondition
from app.session.registry import session_registry


@pytest.fixture(autouse=True)
def _clean():
    session_registry.clear()
    clear_compile_cache()
    yield
    session_registry.clear()
    clear_compile_cache()


def _start_session(rules: list[CompiledRule], hold_cap: int = 2) -> None:
    ev = {
        "session_id": "s1",
        "seq": 0,
        "type": "SESSION_START",
        "ts": "2026-12-10T10:00:00+06:00",
        "received_at": "2026-12-10T10:00:01+06:00",
        "config": {
            "night_start": 22,
            "night_end": 6,
            "hold_capacity_per_hour": hold_cap,
            "gap_timeout_ms": 1500,
            "accounts": [
                {"account_id": "acc_1", "balance": 10000},
                {"account_id": "acc_2", "balance": 5000},
            ],
            "rules": {"default": "APPROVE", "rules": []},
        },
    }
    res = process_event(ev, 1000, compiled_rules=rules)
    assert res["decision"] == "ACK"


def _transfer(
    seq: int,
    amount: int,
    *,
    ts: str = "2026-12-10T10:05:00+06:00",
    ts_epoch: int = 1300,
    rail: str = "INTERNAL",
    cp_acc: str = "acc_2",
) -> tuple[dict, int]:
    return (
        {
            "session_id": "s1",
            "seq": seq,
            "type": "TRANSFER",
            "ts": ts,
            "received_at": ts,
            "customer": {"id": "c1", "home_geo": "Dhaka"},
            "account_id": "acc_1",
            "amount": amount,
            "rail": rail,
            "device_id": "dev_1",
            "geo": "Dhaka",
            "counterparty": {
                "account_id": cp_acc,
                "bank": "Spectra",
                "name": "Bob",
                "first_seen": None,
            },
        },
        ts_epoch,
    )


def test_hold_capture_and_release() -> None:
    hold_rule = CompiledRule(
        id="r_hold",
        priority=1,
        enabled=True,
        action="HOLD",
        reason_code="HIGH_AMT",
        condition=LeafCondition("event.amount", "gt", 3000),
        referenced_keywords=frozenset({"event.amount"}),
    )
    _start_session([hold_rule], hold_cap=2)

    ev1, t1 = _transfer(1, 4000)
    r1 = process_event(ev1, t1)
    assert r1["decision"] == "HOLD"
    assert r1["balance_after"] == 6000
    assert session_registry.get("s1").accounts["acc_2"] == 5000

    process_event(
        {
            "session_id": "s1",
            "seq": 2,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T10:06:00+06:00",
            "received_at": "2026-12-10T10:06:01+06:00",
            "ref_seq": 1,
            "verdict": "LEGIT",
        },
        1360,
    )
    state = session_registry.get("s1")
    assert state.accounts["acc_1"] == 6000
    assert state.reserved["acc_1"] == 0
    assert state.accounts["acc_2"] == 9000

    ev3, t3 = _transfer(3, 3500, ts="2026-12-10T10:07:00+06:00", ts_epoch=1420)
    r3 = process_event(ev3, t3)
    assert r3["decision"] == "HOLD"

    process_event(
        {
            "session_id": "s1",
            "seq": 4,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T10:08:00+06:00",
            "received_at": "2026-12-10T10:08:01+06:00",
            "ref_seq": 3,
            "verdict": "FRAUD",
        },
        1480,
    )
    assert state.available_balance("acc_1") == 6000
    assert "acc_2" in state.confirmed_fraud_payees

    ev5, t5 = _transfer(5, 3500, ts="2026-12-10T10:09:00+06:00", ts_epoch=1540)
    r5 = process_event(ev5, t5)
    assert r5["decision"] == "APPROVE"
    assert r5["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert r5["matched_rules"] == ["r_hold"]


def test_freeze_and_credit_while_frozen() -> None:
    decline_rule = CompiledRule(
        id="r_dec",
        priority=1,
        enabled=True,
        action="DECLINE",
        reason_code="FRAUD_BLOCK",
        condition=LeafCondition("event.amount", "gt", 5000),
        referenced_keywords=frozenset({"event.amount"}),
        freeze=True,
    )
    _start_session([decline_rule])

    ev1, t1 = _transfer(1, 6000)
    r1 = process_event(ev1, t1)
    assert r1["decision"] == "DECLINE"
    assert r1["actions"] == [{"type": "FREEZE", "account_id": "acc_1"}]
    assert r1["balance_after"] == 10000

    ev2, t2 = _transfer(2, 100)
    r2 = process_event(ev2, t2)
    assert r2["decision"] == "DECLINE"
    assert r2["reason_codes"] == ["ACCOUNT_FROZEN"]

    r3 = process_event(
        {
            "session_id": "s1",
            "seq": 3,
            "type": "SALARY_CREDIT",
            "ts": "2026-12-10T10:10:00+06:00",
            "received_at": "2026-12-10T10:10:01+06:00",
            "customer": {"id": "c1"},
            "account_id": "acc_1",
            "amount": 2500,
            "source": "Employer",
        },
        1600,
    )
    assert r3["decision"] == "APPROVE"
    assert r3["balance_after"] == 12500


def test_verdict_on_approved_transfer_and_noop_verdicts() -> None:
    _start_session([])
    ev1, t1 = _transfer(1, 500, rail="NPSB", cp_acc="X-999")
    r1 = process_event(ev1, t1)
    assert r1["decision"] == "APPROVE"

    # Verdict on unknown ref_seq -> no-op
    process_event(
        {
            "session_id": "s1",
            "seq": 2,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T10:06:00+06:00",
            "received_at": "2026-12-10T10:06:01+06:00",
            "ref_seq": 999,
            "verdict": "FRAUD",
        },
        1360,
    )
    state = session_registry.get("s1")
    assert state.accounts["acc_1"] == 9500

    # FRAUD verdict on an APPROVE'd TRANSFER still marks counterparty as confirmed_fraud
    process_event(
        {
            "session_id": "s1",
            "seq": 3,
            "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T10:07:00+06:00",
            "received_at": "2026-12-10T10:07:01+06:00",
            "ref_seq": 1,
            "verdict": "FRAUD",
        },
        1420,
    )
    assert "X-999" in state.confirmed_fraud_payees
    assert state.accounts["acc_1"] == 9500
