from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import pytest

from app.main import app
from app.rules.compiler import cache_compiled_text, clear_compile_cache
from app.session.sequencer import sequencer_manager

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "Night_Watch_Night_0.json"


async def run_replay(base_url: str | None = None) -> list[str]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if base_url is None:
        clear_compile_cache()
        sequencer_manager.clear()
        for text, ast_dict in data.get("compiled_rules_cache", {}).items():
            cache_compiled_text(text, ast_dict)

    diffs: list[str] = []
    client_kwargs: dict[str, Any] = (
        {"base_url": base_url, "timeout": 30.0}
        if base_url
        else {"transport": httpx.ASGITransport(app=app), "base_url": "http://test"}
    )

    async with httpx.AsyncClient(**client_kwargs) as client:
        for wave_idx, wave in enumerate(data["waves"]):
            responses = await asyncio.gather(
                *(client.post("/decide", json=item["event"]) for item in wave)
            )
            for item, resp in zip(wave, responses):
                label = item["label"]
                exp = item["expected"]
                if resp.status_code != exp["status"]:
                    diffs.append(
                        f"[wave {wave_idx} {label}] status {resp.status_code} != {exp['status']} ({resp.text})"
                    )
                    continue
                body: dict[str, Any] = resp.json()
                for field in ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"):
                    if field in exp and body.get(field) != exp[field]:
                        diffs.append(
                            f"[wave {wave_idx} {label}] {field}: {body.get(field)!r} != {exp[field]!r}"
                        )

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
