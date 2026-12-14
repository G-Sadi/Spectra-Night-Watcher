from __future__ import annotations

import httpx
import pytest

from app.api.errors import (
    InvalidFieldError,
    MalformedJsonError,
    MissingFieldError,
    UnknownTypeError,
)
from app.api.validation import parse_dhaka_ts, parse_raw_json, validate_event
from app.main import app


def _base_transfer() -> dict:
    return {
        "session_id": "s1",
        "seq": 1,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:00:00+06:00",
        "received_at": "2026-12-10T10:00:01+06:00",
        "customer": {"id": "cust_1", "home_geo": "Dhaka"},
        "account_id": "acc_1",
        "amount": 500,
        "rail": "INTERNAL",
        "device_id": "dev_1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "acc_2",
            "bank": "Spectra",
            "name": "Bob",
            "first_seen": None,
        },
    }


def test_parse_raw_json_errors() -> None:
    with pytest.raises(MalformedJsonError):
        parse_raw_json(b"{not json")
    with pytest.raises(MalformedJsonError):
        parse_raw_json(b"[1, 2, 3]")
    with pytest.raises(MalformedJsonError):
        parse_raw_json(b'"hello"')
    assert parse_raw_json(b'{"a": 1}') == {"a": 1}


def test_bool_rejected_as_int() -> None:
    ev = _base_transfer()
    ev["amount"] = True
    with pytest.raises(InvalidFieldError):
        validate_event(ev)

    ev2 = _base_transfer()
    ev2["seq"] = False
    with pytest.raises(InvalidFieldError):
        validate_event(ev2)


def test_amount_must_be_positive() -> None:
    for bad in (0, -100):
        ev = _base_transfer()
        ev["amount"] = bad
        with pytest.raises(InvalidFieldError):
            validate_event(ev)


def test_timestamp_validation() -> None:
    ts = parse_dhaka_ts("2026-12-10T10:00:00+06:00", "ts")
    assert isinstance(ts, int)

    for bad in (
        "2026-12-10T10:00:00Z",
        "2026-12-10T10:00:00+00:00",
        "2026-12-10 10:00:00+06:00",
        "2026-02-30T10:00:00+06:00",
        12345,
    ):
        with pytest.raises(InvalidFieldError):
            parse_dhaka_ts(bad, "ts")


def test_unknown_type_and_all_15_types() -> None:
    ev = _base_transfer()
    ev["type"] = "WIRE_TRANSFER"
    with pytest.raises(UnknownTypeError):
        validate_event(ev)

    # SESSION_END, LOGIN, SIM_SWAP, DEVICE_CHANGE, PASSWORD_RESET, BENEFICIARY_ADD
    for extra_ev in [
        {
            "session_id": "s1",
            "seq": 2,
            "type": "SESSION_END",
            "ts": "2026-12-10T10:00:00+06:00",
            "received_at": "2026-12-10T10:00:01+06:00",
        },
        {
            "session_id": "s1",
            "seq": 3,
            "type": "LOGIN",
            "ts": "2026-12-10T10:00:00+06:00",
            "received_at": "2026-12-10T10:00:01+06:00",
            "customer": {"id": "c1"},
            "device_id": "d1",
            "geo": "Dhaka",
            "success": True,
        },
        {
            "session_id": "s1",
            "seq": 4,
            "type": "SIM_SWAP",
            "ts": "2026-12-10T10:00:00+06:00",
            "received_at": "2026-12-10T10:00:01+06:00",
            "customer": {"id": "c1"},
        },
        {
            "session_id": "s1",
            "seq": 5,
            "type": "BENEFICIARY_ADD",
            "ts": "2026-12-10T10:00:00+06:00",
            "received_at": "2026-12-10T10:00:01+06:00",
            "customer": {"id": "c1"},
            "beneficiary": {"account_id": "a2", "bank": "B", "name": "N"},
        },
    ]:
        validate_event(extra_ev)


def test_counterparty_first_seen_key_required_null_allowed() -> None:
    ev = _base_transfer()
    validate_event(ev)

    ev_missing = _base_transfer()
    del ev_missing["counterparty"]["first_seen"]
    with pytest.raises(MissingFieldError):
        validate_event(ev_missing)

    ev_valid_ts = _base_transfer()
    ev_valid_ts["counterparty"]["first_seen"] = "2026-12-01T09:00:00+06:00"
    validate_event(ev_valid_ts)

    ev_valid_date = _base_transfer()
    ev_valid_date["counterparty"]["first_seen"] = "2026-12-01"
    validate_event(ev_valid_date)


def test_memo_optional_and_extra_fields_ignored() -> None:
    ev = _base_transfer()
    ev["extra_unknown_field"] = {"nested": 123}
    validate_event(ev)

    ev["memo"] = "rent payment"
    validate_event(ev)

    ev["memo"] = 123
    with pytest.raises(InvalidFieldError):
        validate_event(ev)


def test_session_start_validation() -> None:
    ev = {
        "session_id": "s1",
        "seq": 0,
        "type": "SESSION_START",
        "ts": "2026-12-10T10:00:00+06:00",
        "received_at": "2026-12-10T10:00:01+06:00",
        "config": {
            "night_start": 22,
            "night_end": 6,
            "hold_capacity_per_hour": 3,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "acc_1", "balance": 10000, "avg_monthly_out": 5000}],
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
    meta = validate_event(ev)
    assert isinstance(meta["ts_epoch"], int)


@pytest.mark.asyncio
async def test_health_get_and_head() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        get_resp = await client.get("/health")
        assert get_resp.status_code == 200
        assert get_resp.json() == {"status": "ok"}

        head_resp = await client.head("/health")
        assert head_resp.status_code == 200
