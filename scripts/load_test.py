from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.main import app
from app.rules.compiler import cache_compiled_text, clear_compile_cache
from app.session.sequencer import sequencer_manager


async def main() -> None:
    clear_compile_cache()
    sequencer_manager.clear()
    cache_compiled_text(
        "Hold if amount > 5000",
        {"field": "event.amount", "op": "gt", "value": 5000},
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        sessions = ["load-s1", "load-s2", "load-s3"]
        start_tasks = [
            client.post(
                "/decide",
                json={
                    "session_id": sid,
                    "seq": 0,
                    "type": "SESSION_START",
                    "ts": "2026-12-10T10:00:00+06:00",
                    "received_at": "2026-12-10T10:00:01+06:00",
                    "config": {
                        "night_start": 22,
                        "night_end": 6,
                        "hold_capacity_per_hour": 3,
                        "gap_timeout_ms": 1500,
                        "accounts": [{"account_id": "acc_1", "balance": 100000}],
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
                },
            )
            for sid in sessions
        ]
        start_resps = await asyncio.gather(*start_tasks)
        assert all(r.status_code == 200 and r.json()["decision"] == "ACK" for r in start_resps)

        tx_tasks = []
        for sid in sessions:
            for seq in range(10, 0, -1):
                tx_tasks.append(
                    client.post(
                        "/decide",
                        json={
                            "session_id": sid,
                            "seq": seq,
                            "type": "TRANSFER",
                            "ts": f"2026-12-10T10:{seq:02d}:00+06:00",
                            "received_at": f"2026-12-10T10:{seq:02d}:01+06:00",
                            "customer": {"id": f"cust_{sid}", "home_geo": "Dhaka"},
                            "account_id": "acc_1",
                            "amount": 1000,
                            "rail": "NPSB",
                            "device_id": "dev_1",
                            "geo": "Dhaka",
                            "counterparty": {
                                "account_id": "ext_1",
                                "bank": "OtherBank",
                                "name": "Ext",
                                "first_seen": None,
                            },
                        },
                    )
                )

        assert len(tx_tasks) == 30
        resps = await asyncio.gather(*tx_tasks)
        assert all(r.status_code == 200 for r in resps), [r.text for r in resps if r.status_code != 200]

        for sid in sessions:
            balances = sorted(
                r.json()["balance_after"]
                for r in resps
                if sid in r.request.content.decode()
            )
            assert balances == [90000, 91000, 92000, 93000, 94000, 95000, 96000, 97000, 98000, 99000], balances

        # Rush-hour test: 30 concurrent requests on a SINGLE session & account
        rush_sid = "load-rush-single"
        r_start = await client.post(
            "/decide",
            json={
                "session_id": rush_sid,
                "seq": 0,
                "type": "SESSION_START",
                "ts": "2026-12-10T10:00:00+06:00",
                "received_at": "2026-12-10T10:00:01+06:00",
                "config": {
                    "night_start": 22,
                    "night_end": 6,
                    "hold_capacity_per_hour": 3,
                    "gap_timeout_ms": 1500,
                    "accounts": [{"account_id": "acc_1", "balance": 30000}],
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
            },
        )
        assert r_start.status_code == 200

        rush_tasks = [
            client.post(
                "/decide",
                json={
                    "session_id": rush_sid,
                    "seq": seq,
                    "type": "TRANSFER",
                    "ts": f"2026-12-10T10:{seq:02d}:00+06:00",
                    "received_at": f"2026-12-10T10:{seq:02d}:01+06:00",
                    "customer": {"id": "cust_rush", "home_geo": "Dhaka"},
                    "account_id": "acc_1",
                    "amount": 1000,
                    "rail": "NPSB",
                    "device_id": "dev_1",
                    "geo": "Dhaka",
                    "counterparty": {
                        "account_id": "ext_1",
                        "bank": "OtherBank",
                        "name": "Ext",
                        "first_seen": None,
                    },
                },
            )
            for seq in range(30, 0, -1)
        ]
        rush_resps = await asyncio.gather(*rush_tasks)
        assert all(r.status_code == 200 for r in rush_resps)
        rush_balances = sorted(r.json()["balance_after"] for r in rush_resps)
        assert rush_balances == [i * 1000 for i in range(30)], rush_balances

    sequencer_manager.clear()
    clear_compile_cache()
    print("Load test passed: 30 concurrent OOO requests processed with zero race conditions.")


if __name__ == "__main__":
    asyncio.run(main())
