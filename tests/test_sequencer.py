from __future__ import annotations

import asyncio

import pytest

from app.api.errors import (
    CompilationFailedError,
    PayloadMismatchError,
    StaleSeqError,
    UnknownAccountError,
    UnknownSessionError,
)
from app.rules.compiler import cache_compiled_text, clear_compile_cache
from app.session.sequencer import SequencerManager


def _session_start(session_id: str = "s1", seq: int = 0) -> dict:
    return {
        "session_id": session_id,
        "seq": seq,
        "type": "SESSION_START",
        "ts": "2026-12-10T10:00:00+06:00",
        "config": {
            "accounts": [{"account_id": "acc_1", "balance": 10000}],
            "hold_capacity_per_hour": 3,
        },
        "rules": [
            {
                "id": "r1",
                "priority": 1,
                "enabled": True,
                "action": "HOLD",
                "reason_code": "HIGH_AMT",
                "text": "Hold if amount > 5000",
            }
        ],
    }


def _credit(session_id: str, seq: int, amount: int = 100) -> dict:
    return {
        "session_id": session_id,
        "seq": seq,
        "type": "SALARY_CREDIT",
        "ts": "2026-12-10T10:01:00+06:00",
        "account_id": "acc_1",
        "amount": amount,
    }


@pytest.fixture(autouse=True)
def _clean():
    clear_compile_cache()
    cache_compiled_text(
        "Hold if amount > 5000",
        {"field": "event.amount", "op": "gt", "value": 5000},
    )
    yield
    clear_compile_cache()


@pytest.mark.asyncio
async def test_unknown_session_rejected_without_occupying_seq() -> None:
    mgr = SequencerManager(gap_timeout_ms=100)
    with pytest.raises(UnknownSessionError):
        await mgr.submit(_credit("missing", 0), 1000)


@pytest.mark.asyncio
async def test_out_of_order_and_idempotency() -> None:
    mgr = SequencerManager(gap_timeout_ms=200)
    await mgr.submit(_session_start("s1", 0), 1000)

    # Send seq 2 before seq 1; seq 2 waits until seq 1 arrives
    t2 = asyncio.create_task(mgr.submit(_credit("s1", 2, 200), 1002))
    await asyncio.sleep(0.02)
    assert not t2.done()

    r1 = await mgr.submit(_credit("s1", 1, 100), 1001)
    r2 = await t2

    assert r1["balance_after"] == 10100
    assert r2["balance_after"] == 10300

    # Duplicate seq 1 with identical payload returns cached response
    r1_dup = await mgr.submit(_credit("s1", 1, 100), 1001)
    assert r1_dup == r1

    # Duplicate seq 1 with different payload -> PAYLOAD_MISMATCH
    with pytest.raises(PayloadMismatchError):
        await mgr.submit(_credit("s1", 1, 999), 1001)

    await mgr.shutdown()


@pytest.mark.asyncio
async def test_gap_timeout_advances_and_stale_seq_rejected() -> None:
    mgr = SequencerManager(gap_timeout_ms=80)
    await mgr.submit(_session_start("s1", 0), 1000)

    # Skip seq 1, send seq 2 -> gap timer fires at ~80ms
    r2 = await mgr.submit(_credit("s1", 2, 200), 1002)
    assert r2["balance_after"] == 10200

    # Late seq 1 is now stale
    with pytest.raises(StaleSeqError):
        await mgr.submit(_credit("s1", 1, 100), 1001)

    await mgr.shutdown()


@pytest.mark.asyncio
async def test_400_unknown_account_does_not_occupy_seq() -> None:
    mgr = SequencerManager(gap_timeout_ms=100)
    await mgr.submit(_session_start("s1", 0), 1000)

    bad = _credit("s1", 1, 100)
    bad["account_id"] = "no_such_acc"
    with pytest.raises(UnknownAccountError):
        await mgr.submit(bad, 1001)

    # Seq 1 is still free and can be retried with a valid account
    r1 = await mgr.submit(_credit("s1", 1, 100), 1001)
    assert r1["balance_after"] == 10100
    await mgr.shutdown()


@pytest.mark.asyncio
async def test_422_compilation_failure_occupies_seq_and_caches() -> None:
    clear_compile_cache()
    mgr = SequencerManager(gap_timeout_ms=100)
    ev = _session_start("s1", 0)
    with pytest.raises(CompilationFailedError):
        await mgr.submit(ev, 1000)

    # Duplicate returns 422 again
    with pytest.raises(CompilationFailedError):
        await mgr.submit(ev, 1000)

    # Different payload at seq 0 -> 409 PAYLOAD_MISMATCH
    ev2 = _session_start("s1", 0)
    ev2["rules"][0]["id"] = "r2"
    with pytest.raises(PayloadMismatchError):
        await mgr.submit(ev2, 1000)

    await mgr.shutdown()
