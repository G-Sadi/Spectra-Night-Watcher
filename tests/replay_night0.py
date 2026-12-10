from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import pytest

from app.main import app
from app.rules.compiler import cache_compiled_text, clear_compile_cache
from app.session.sequencer import sequencer_manager

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "Night_Watch_Night_0.json"

# Deterministic AST cache for offline pytest runs when no GEMINI_API_KEY is set.
_OFFLINE_AST_CACHE: dict[str, dict[str, Any]] = {
    (
        "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee "
        "they have never paid before, and on top of both of those either the amount is 50000 Taka "
        "or more or the account has already sent 1 or more outgoing payments (transfers, MFS "
        "cash-outs, card payments or bill payments) in the 10 minutes before this one, then "
        "decline it as an account takeover, freeze the account, and don't check any further rules."
    ): {
        "condition": {
            "all": [
                {"field": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                {"field": "event.type", "op": "eq", "value": "TRANSFER"},
                {"field": "counterparty.is_new", "op": "eq", "value": True},
                {
                    "any": [
                        {"field": "event.amount", "op": "gte", "value": 50000},
                        {"field": "f.out_count_10m", "op": "gte", "value": 1},
                    ]
                },
            ]
        },
        "action": "DECLINE",
        "reason_code": "ACCOUNT_TAKEOVER",
        "stop": True,
        "freeze": True,
    },
    (
        "Decline it as an account takeover and freeze the account when three things come together: "
        "the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee "
        "this customer has never paid before, and either the amount is at least 50000 Taka or this "
        "account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment "
        "or bill payment) in the 10 minutes before this one. Once that matches, don't check any "
        "further rules."
    ): {
        "condition": {
            "all": [
                {"field": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                {"field": "event.type", "op": "eq", "value": "TRANSFER"},
                {"field": "counterparty.is_new", "op": "eq", "value": True},
                {
                    "any": [
                        {"field": "event.amount", "op": "gte", "value": 50000},
                        {"field": "f.out_count_10m", "op": "gte", "value": 1},
                    ]
                },
            ]
        },
        "action": "DECLINE",
        "reason_code": "ACCOUNT_TAKEOVER",
        "stop": True,
        "freeze": True,
    },
    (
        "If the customer has failed to log in 2 or more times in the 45 minutes before this event, "
        "and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account "
        "takeover, and keep checking the rest."
    ): {
        "condition": {
            "all": [
                {"field": "f.failed_logins_45m", "op": "gte", "value": 2},
                {"field": "f.mins_since_sim_swap", "op": "lte", "value": 60},
            ]
        },
        "action": "HOLD",
        "reason_code": "ACCOUNT_TAKEOVER",
        "stop": False,
        "freeze": False,
    },
}


def _check_delivery(delivery: dict[str, Any], resp: httpx.Response, diffs: list[str]) -> None:
    seq = delivery["event"]["seq"]
    ev_type = delivery["event"]["type"]
    exp_status = delivery["status"]
    if resp.status_code != exp_status:
        diffs.append(f"[seq {seq} {ev_type}] status {resp.status_code} != {exp_status} ({resp.text})")
        return

    body: dict[str, Any] = resp.json()
    exp_body = delivery["body"]
    for field in ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"):
        if field in exp_body and body.get(field) != exp_body[field]:
            diffs.append(f"[seq {seq} {ev_type}] {field}: {body.get(field)!r} != {exp_body[field]!r}")


async def run_replay(base_url: str | None = None, *, use_offline_cache: bool | None = None) -> list[str]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if use_offline_cache is None:
        use_offline_cache = base_url is None and not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))

    if base_url is None:
        clear_compile_cache()
        sequencer_manager.clear()
        if use_offline_cache:
            for text, ast_dict in _OFFLINE_AST_CACHE.items():
                cache_compiled_text(text, ast_dict)

    diffs: list[str] = []
    client_kwargs: dict[str, Any] = (
        {"base_url": base_url, "timeout": 30.0}
        if base_url
        else {"transport": httpx.ASGITransport(app=app), "base_url": "http://test"}
    )

    deliveries: list[dict[str, Any]] = data["deliveries"]
    waves: list[dict[str, Any]] = data.get("waves", [])
    if base_url:
        fresh_session_id = f"S-014-{int(time.time())}"
        for d in deliveries:
            d["event"]["session_id"] = fresh_session_id

    async with httpx.AsyncClient(**client_kwargs) as client:
        idx = 0
        while idx < len(deliveries):
            delivery = deliveries[idx]
            if delivery.get("wave") == "ooo":
                block_idx = delivery["block"]
                block_deliveries: list[dict[str, Any]] = []
                while (
                    idx < len(deliveries)
                    and deliveries[idx].get("wave") == "ooo"
                    and deliveries[idx].get("block") == block_idx
                ):
                    block_deliveries.append(deliveries[idx])
                    idx += 1

                by_seq = {d["event"]["seq"]: d for d in block_deliveries}
                order = waves[block_idx]["order"]
                ordered = [by_seq[s] for s in order]
                responses = await asyncio.gather(
                    *(client.post("/decide", json=d["event"]) for d in ordered)
                )
                for d, resp in zip(ordered, responses):
                    _check_delivery(d, resp, diffs)
            else:
                resp = await client.post("/decide", json=delivery["event"])
                _check_delivery(delivery, resp, diffs)
                idx += 1

    if base_url is None:
        sequencer_manager.clear()
        clear_compile_cache()
    return diffs


@pytest.mark.asyncio
async def test_replay_night0() -> None:
    diffs = await run_replay()
    assert diffs == [], "Night 0 replay diffs:\n" + "\n".join(diffs)


if __name__ == "__main__":
    target_url = os.getenv("BASE_URL")
    failures = asyncio.run(run_replay(target_url))
    if failures:
        print("FAILURES:")
        for line in failures:
            print(" ", line)
        raise SystemExit(1)
    print("Night 0 replay passed with 0 diffs.")
