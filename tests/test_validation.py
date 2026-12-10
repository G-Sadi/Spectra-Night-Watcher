from __future__ import annotations

import pytest

from app.api.errors import (
    InvalidFieldError,
    MalformedJsonError,
    MissingFieldError,
    UnknownTypeError,
)
from app.api.validation import parse_dhaka_ts, parse_raw_json, validate_event


def _base_transfer() -> dict:
    return {
        "session_id": "s1",
        "seq": 1,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:00:00+06:00",
        "account_id": "acc_1",
        "amount": 500,
        "device_id": "dev_1",
        "ip_country": "BD",
        "counterparty": {
            "account_id": "acc_2",
            "kind": "INTERNAL",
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


def test_unknown_type() -> None:
    ev = _base_transfer()
    ev["type"] = "WIRE_TRANSFER"
    with pytest.raises(UnknownTypeError):
        validate_event(ev)


def test_counterparty_first_seen_key_required_null_allowed() -> None:
    ev = _base_transfer()
    validate_event(ev)  # first_seen is None -> valid

    ev_missing = _base_transfer()
    del ev_missing["counterparty"]["first_seen"]
    with pytest.raises(MissingFieldError):
        validate_event(ev_missing)

    ev_valid_ts = _base_transfer()
    ev_valid_ts["counterparty"]["first_seen"] = "2026-12-01T09:00:00+06:00"
    validate_event(ev_valid_ts)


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
    meta = validate_event(ev)
    assert isinstance(meta["ts_epoch"], int)
