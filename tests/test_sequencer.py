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
from app.session.registry import session_registry
from app.session.sequencer import SequencerManager


def _session_start(session_id: str = "s1", seq: int = 0, gap_ms: int = 200) -> dict:
    return {
        "session_id": session_id,
        "seq": seq,
        "type": "SESSION_START",
        "ts": "2026-12-10T10:00:00+06:00",
        "received_at": "2026-12-10T10:00:01+06:00",
        "config": {
            "night_start": 22,
            "night_end": 6,
            "hold_capacity_per_hour": 3,
            "gap_timeout_ms": gap_ms,
            "accounts": [{"account_id": "acc_1", "balance": 10000}],
            "rules": {
                "default": "APPROVE",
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
            },
        },
    }


def _credit(session_id: str, seq: int, amount: int = 100) -> dict:
    return {
        "session_id": session_id,
        "seq": seq,
        "type": "SALARY_CREDIT",
        "ts": "2026-12-10T10:01:00+06:00",
        "received_at": "2026-12-10T10:01:01+06:00",
        "customer": {"id": "c1"},
        "account_id": "acc_1",
        "amount": amount,
        "source": "Employer",
    }


@pytest.fixture(autouse=True)
def _clean():
    clear_compile_cache()
    session_registry.clear()
    cache_compiled_text(
        "Hold if amount > 5000",
        {"field": "event.amount", "op": "gt", "value": 5000},
    )
    yield
    clear_compile_cache()
    session_registry.clear()


@pytest.mark.asyncio
async def test_unknown_session_rejected_without_occupying_seq() -> None:
    mgr = SequencerManager(gap_timeout_ms=100)
    with pytest.raises(UnknownSessionError):
        await mgr.submit(_credit("missing", 0), 1000)


@pytest.mark.asyncio
async def test_out_of_order_and_idempotency() -> None:
    mgr = SequencerManager(gap_timeout_ms=200)
    await mgr.submit(_session_start("s1", 0), 1000)

    t2 = asyncio.create_task(mgr.submit(_credit("s1", 2, 200), 1002))
    await asyncio.sleep(0.02)
    assert not t2.done()

    r1 = await mgr.submit(_credit("s1", 1, 100), 1001)
    r2 = await t2

    assert r1["balance_after"] == 10100
    assert r2["balance_after"] == 10300

    r1_dup = await mgr.submit(_credit("s1", 1, 100), 1001)
    assert r1_dup == r1

    with pytest.raises(PayloadMismatchError):
        await mgr.submit(_credit("s1", 1, 999), 1001)

    await mgr.shutdown()


@pytest.mark.asyncio
async def test_gap_timeout_advances_and_stale_seq_rejected() -> None:
    mgr = SequencerManager(gap_timeout_ms=80)
    await mgr.submit(_session_start("s1", 0, gap_ms=80), 1000)

    r2 = await mgr.submit(_credit("s1", 2, 200), 1002)
    assert r2["balance_after"] == 10200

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

    r1 = await mgr.submit(_credit("s1", 1, 100), 1001)
    assert r1["balance_after"] == 10100
    await mgr.shutdown()


@pytest.mark.asyncio
async def test_422_session_start_keeps_accounts_and_caches_422(monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace
    from app.config import settings

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("app.rules.compiler.settings", replace(settings, gemini_api_key=""))
    clear_compile_cache()
    mgr = SequencerManager(gap_timeout_ms=100)
    ev = _session_start("s1", 0)
    with pytest.raises(CompilationFailedError):
        await mgr.submit(ev, 1000)

    # Accounts/config were still initialized with empty rules
    assert session_registry.get("s1") is not None
    assert session_registry.get("s1").active_rules == []

    # Duplicate returns 422 again
    with pytest.raises(CompilationFailedError):
        await mgr.submit(ev, 1000)

    # Subsequent event at seq 1 still works!
    r1 = await mgr.submit(_credit("s1", 1, 250), 1001)
    assert r1["balance_after"] == 10250

    await mgr.shutdown()


@pytest.mark.asyncio
async def test_inflight_duplicate_and_non_resetting_gap_timer() -> None:
    mgr = SequencerManager(gap_timeout_ms=100)
    await mgr.submit(_session_start("s1", 0, gap_ms=100), 1000)

    # Send seq 2 and in-flight duplicate seq 2 while seq 1 is missing
    t2_a = asyncio.create_task(mgr.submit(_credit("s1", 2, 200), 1002))
    await asyncio.sleep(0.02)
    t2_b = asyncio.create_task(mgr.submit(_credit("s1", 2, 200), 1002))
    # Arriving seq 3 must NOT reset the 100ms gap timer for seq 1
    await asyncio.sleep(0.03)
    t3 = asyncio.create_task(mgr.submit(_credit("s1", 3, 300), 1003))

    r2_a, r2_b, r3 = await asyncio.gather(t2_a, t2_b, t3)
    assert r2_a == r2_b
    assert r2_a["balance_after"] == 10200
    assert r3["balance_after"] == 10500
    await mgr.shutdown()


@pytest.mark.asyncio
async def test_multi_session_isolation_and_idempotency_across_rules_update() -> None:
    mgr = SequencerManager(gap_timeout_ms=150)
    await mgr.submit(_session_start("s_iso_1", 0), 1000)
    await mgr.submit(_session_start("s_iso_2", 0), 1000)

    r_s1 = await mgr.submit(_credit("s_iso_1", 1, 500), 1001)
    r_s2 = await mgr.submit(_credit("s_iso_2", 1, 900), 1001)
    assert r_s1["balance_after"] == 10500
    assert r_s2["balance_after"] == 10900

    # Update rules in s_iso_1, then resend seq 1 -> must return original cached response
    await mgr.submit(
        {
            "session_id": "s_iso_1",
            "seq": 2,
            "type": "RULES_UPDATE",
            "ts": "2026-12-10T10:02:00+06:00",
            "received_at": "2026-12-10T10:02:01+06:00",
            "rules": {"default": "DECLINE", "rules": []},
        },
        1002,
    )
    r_s1_dup = await mgr.submit(_credit("s_iso_1", 1, 500), 1001)
    assert r_s1_dup == r_s1
    await mgr.shutdown()
