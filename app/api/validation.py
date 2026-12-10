from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from app.api.errors import (
    InvalidFieldError,
    MalformedJsonError,
    MissingFieldError,
    UnknownTypeError,
)

MONEY_IN_TYPES = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_OUT_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
MONEY_TYPES = MONEY_IN_TYPES | MONEY_OUT_TYPES
CONTROL_TYPES = frozenset({"SESSION_START", "RULES_UPDATE", "ANALYST_VERDICT"})
KNOWN_TYPES = MONEY_TYPES | CONTROL_TYPES

VALID_ACTIONS = frozenset({"APPROVE", "HOLD", "DECLINE"})
VALID_VERDICTS = frozenset({"FRAUD", "LEGIT"})
VALID_COUNTERPARTY_KINDS = frozenset({"INTERNAL", "EXTERNAL"})

_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")


def is_strict_int(value: Any) -> bool:
    return type(value) is int


def is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and len(value) > 0


def parse_dhaka_ts(value: Any, field: str) -> int:
    if not isinstance(value, str) or not _TS_RE.match(value):
        raise InvalidFieldError(field, "must match YYYY-MM-DDTHH:MM:SS+06:00")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InvalidFieldError(field, "invalid calendar timestamp") from exc
    return int(dt.timestamp())


def dhaka_hour_bucket(ts_str: str) -> str:
    return ts_str[:13]


def parse_raw_json(raw_bytes: bytes) -> dict[str, Any]:
    try:
        text = raw_bytes.decode("utf-8")
        data = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MalformedJsonError() from exc
    if not isinstance(data, dict):
        raise MalformedJsonError("Request body must be a JSON object")
    return data


def _require_present(obj: dict[str, Any], key: str, path: str | None = None) -> Any:
    full_path = path or key
    if key not in obj or obj[key] is None:
        raise MissingFieldError(full_path)
    return obj[key]


def _require_non_empty_str(obj: dict[str, Any], key: str, path: str | None = None) -> str:
    full_path = path or key
    val = _require_present(obj, key, full_path)
    if not is_non_empty_str(val):
        raise InvalidFieldError(full_path, "must be a non-empty string")
    return val


def _require_strict_int(
    obj: dict[str, Any],
    key: str,
    *,
    min_value: int | None = None,
    path: str | None = None,
) -> int:
    full_path = path or key
    val = _require_present(obj, key, full_path)
    if not is_strict_int(val):
        raise InvalidFieldError(full_path, "must be an integer")
    if min_value is not None and val < min_value:
        raise InvalidFieldError(full_path, f"must be >= {min_value}")
    return val


def _validate_optional_memo(payload: dict[str, Any]) -> None:
    if "memo" in payload and payload["memo"] is not None:
        if not isinstance(payload["memo"], str):
            raise InvalidFieldError("memo", "must be a string")


def _validate_rules(rules: Any, path: str = "rules") -> None:
    if not isinstance(rules, list):
        raise InvalidFieldError(path, "must be a list")
    for idx, rule in enumerate(rules):
        rpath = f"{path}[{idx}]"
        if not isinstance(rule, dict):
            raise InvalidFieldError(rpath, "must be an object")
        _require_non_empty_str(rule, "id", f"{rpath}.id")
        _require_strict_int(rule, "priority", path=f"{rpath}.priority")
        enabled = _require_present(rule, "enabled", f"{rpath}.enabled")
        if type(enabled) is not bool:
            raise InvalidFieldError(f"{rpath}.enabled", "must be a boolean")
        action = _require_non_empty_str(rule, "action", f"{rpath}.action")
        if action not in VALID_ACTIONS:
            raise InvalidFieldError(f"{rpath}.action", f"must be one of {sorted(VALID_ACTIONS)}")
        _require_non_empty_str(rule, "reason_code", f"{rpath}.reason_code")
        _require_non_empty_str(rule, "text", f"{rpath}.text")
        if "stop" in rule and rule["stop"] is not None and type(rule["stop"]) is not bool:
            raise InvalidFieldError(f"{rpath}.stop", "must be a boolean")
        if "freeze" in rule and rule["freeze"] is not None and type(rule["freeze"]) is not bool:
            raise InvalidFieldError(f"{rpath}.freeze", "must be a boolean")


def _validate_session_start(payload: dict[str, Any]) -> None:
    cfg = _require_present(payload, "config", "config")
    if not isinstance(cfg, dict):
        raise InvalidFieldError("config", "must be an object")
    accounts = _require_present(cfg, "accounts", "config.accounts")
    if not isinstance(accounts, list) or len(accounts) == 0:
        raise InvalidFieldError("config.accounts", "must be a non-empty list")
    for idx, acc in enumerate(accounts):
        apath = f"config.accounts[{idx}]"
        if not isinstance(acc, dict):
            raise InvalidFieldError(apath, "must be an object")
        _require_non_empty_str(acc, "account_id", f"{apath}.account_id")
        _require_strict_int(acc, "balance", min_value=0, path=f"{apath}.balance")
    if "hold_capacity_per_hour" in cfg and cfg["hold_capacity_per_hour"] is not None:
        _require_strict_int(
            cfg,
            "hold_capacity_per_hour",
            min_value=1,
            path="config.hold_capacity_per_hour",
        )
    rules = _require_present(payload, "rules", "rules")
    _validate_rules(rules, "rules")


def _validate_counterparty(cp: Any) -> None:
    if not isinstance(cp, dict):
        raise InvalidFieldError("counterparty", "must be an object")
    _require_non_empty_str(cp, "account_id", "counterparty.account_id")
    kind = _require_non_empty_str(cp, "kind", "counterparty.kind")
    if kind not in VALID_COUNTERPARTY_KINDS:
        raise InvalidFieldError(
            "counterparty.kind", f"must be one of {sorted(VALID_COUNTERPARTY_KINDS)}"
        )
    if "first_seen" not in cp:
        raise MissingFieldError("counterparty.first_seen")
    if cp["first_seen"] is not None:
        parse_dhaka_ts(cp["first_seen"], "counterparty.first_seen")


def validate_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate event envelope and type-specific fields. Returns payload with parsed '_ts_epoch'."""
    _require_non_empty_str(payload, "session_id")
    _require_strict_int(payload, "seq", min_value=0)
    event_type = _require_non_empty_str(payload, "type")
    if event_type not in KNOWN_TYPES:
        raise UnknownTypeError(event_type)
    ts_val = _require_present(payload, "ts")
    ts_epoch = parse_dhaka_ts(ts_val, "ts")

    if event_type == "SESSION_START":
        _validate_session_start(payload)
    elif event_type == "RULES_UPDATE":
        rules = _require_present(payload, "rules", "rules")
        _validate_rules(rules, "rules")
    elif event_type == "ANALYST_VERDICT":
        _require_strict_int(payload, "ref_seq", min_value=0)
        verdict = _require_non_empty_str(payload, "verdict")
        if verdict not in VALID_VERDICTS:
            raise InvalidFieldError("verdict", f"must be one of {sorted(VALID_VERDICTS)}")
    elif event_type in MONEY_IN_TYPES:
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _validate_optional_memo(payload)
    elif event_type in MONEY_OUT_TYPES:
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "device_id")
        _require_non_empty_str(payload, "ip_country")
        _validate_optional_memo(payload)
        if event_type == "TRANSFER":
            cp = _require_present(payload, "counterparty")
            _validate_counterparty(cp)
        elif event_type == "MFS_CASHOUT":
            _require_non_empty_str(payload, "agent_id")
        elif event_type == "CARD_TXN":
            _require_non_empty_str(payload, "merchant_id")
            _require_non_empty_str(payload, "mcc")
        elif event_type == "BILL_PAY":
            _require_non_empty_str(payload, "biller_id")

    return {"ts_epoch": ts_epoch}
