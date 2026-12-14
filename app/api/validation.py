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
CONTROL_TYPES = frozenset({
    "SESSION_START",
    "SESSION_END",
    "RULES_UPDATE",
    "LOGIN",
    "DEVICE_CHANGE",
    "SIM_SWAP",
    "PASSWORD_RESET",
    "BENEFICIARY_ADD",
    "ANALYST_VERDICT",
})
KNOWN_TYPES = MONEY_TYPES | CONTROL_TYPES

VALID_ACTIONS = frozenset({"APPROVE", "HOLD", "DECLINE"})
VALID_VERDICTS = frozenset({"FRAUD", "LEGIT"})
VALID_RAILS = frozenset({"NPSB", "BEFTN", "RTGS", "INTERNAL"})
VALID_ENTRY_MODES = frozenset({"ONLINE", "POS"})

_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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
    max_value: int | None = None,
    path: str | None = None,
) -> int:
    full_path = path or key
    val = _require_present(obj, key, full_path)
    if not is_strict_int(val):
        raise InvalidFieldError(full_path, "must be an integer")
    if min_value is not None and val < min_value:
        raise InvalidFieldError(full_path, f"must be >= {min_value}")
    if max_value is not None and val > max_value:
        raise InvalidFieldError(full_path, f"must be <= {max_value}")
    return val


def _require_bool(obj: dict[str, Any], key: str, path: str | None = None) -> bool:
    full_path = path or key
    val = _require_present(obj, key, full_path)
    if type(val) is not bool:
        raise InvalidFieldError(full_path, "must be a boolean")
    return val


def _require_customer(payload: dict[str, Any]) -> None:
    cust = _require_present(payload, "customer", "customer")
    if not isinstance(cust, dict):
        raise InvalidFieldError("customer", "must be an object")
    _require_non_empty_str(cust, "id", "customer.id")


def _validate_optional_memo(payload: dict[str, Any]) -> None:
    if "memo" in payload and payload["memo"] is not None:
        if not isinstance(payload["memo"], str):
            raise InvalidFieldError("memo", "must be a string")


def extract_ruleset_spec(raw_rules: Any) -> tuple[str, list[dict[str, Any]]]:
    if isinstance(raw_rules, dict):
        raw_default = raw_rules.get("default", "APPROVE")
        if isinstance(raw_default, dict):
            default_dec = raw_default.get("decision", "APPROVE")
        else:
            default_dec = raw_default
        rules_list = raw_rules.get("rules", [])
        return default_dec, rules_list
    return "APPROVE", raw_rules


def _validate_rules_container(raw_rules: Any, path: str = "rules") -> None:
    if isinstance(raw_rules, dict):
        if "default" in raw_rules and raw_rules["default"] is not None:
            default_val = raw_rules["default"]
            if isinstance(default_val, dict):
                default_dec = _require_non_empty_str(default_val, "decision", f"{path}.default.decision")
                if default_dec not in VALID_ACTIONS:
                    raise InvalidFieldError(
                        f"{path}.default.decision", f"must be one of {sorted(VALID_ACTIONS)}"
                    )
                if "reason" in default_val and default_val["reason"] is not None:
                    if not isinstance(default_val["reason"], str):
                        raise InvalidFieldError(f"{path}.default.reason", "must be a string")
            elif isinstance(default_val, str) and default_val in VALID_ACTIONS:
                pass
            else:
                raise InvalidFieldError(
                    f"{path}.default", f"must be one of {sorted(VALID_ACTIONS)} or an object with decision"
                )
        rules_list = _require_present(raw_rules, "rules", f"{path}.rules")
        rules_path = f"{path}.rules"
    elif isinstance(raw_rules, list):
        rules_list = raw_rules
        rules_path = path
    else:
        raise InvalidFieldError(path, "must be a ruleset object or list")

    if not isinstance(rules_list, list):
        raise InvalidFieldError(rules_path, "must be a list")

    for idx, rule in enumerate(rules_list):
        rpath = f"{rules_path}[{idx}]"
        if not isinstance(rule, dict):
            raise InvalidFieldError(rpath, "must be an object")
        _require_non_empty_str(rule, "id", f"{rpath}.id")
        _require_strict_int(rule, "priority", path=f"{rpath}.priority")
        _require_bool(rule, "enabled", f"{rpath}.enabled")
        if "action" in rule and rule["action"] is not None:
            action = rule["action"]
            if not is_non_empty_str(action) or action not in VALID_ACTIONS:
                raise InvalidFieldError(f"{rpath}.action", f"must be one of {sorted(VALID_ACTIONS)}")
        if "reason_code" in rule and rule["reason_code"] is not None:
            if not is_non_empty_str(rule["reason_code"]):
                raise InvalidFieldError(f"{rpath}.reason_code", "must be a non-empty string")
        _require_non_empty_str(rule, "text", f"{rpath}.text")
        if "stop" in rule and rule["stop"] is not None and type(rule["stop"]) is not bool:
            raise InvalidFieldError(f"{rpath}.stop", "must be a boolean")
        if "freeze" in rule and rule["freeze"] is not None and type(rule["freeze"]) is not bool:
            raise InvalidFieldError(f"{rpath}.freeze", "must be a boolean")


def _validate_night_bound(cfg: dict[str, Any], key: str) -> None:
    path = f"config.{key}"
    val = _require_present(cfg, key, path)
    if is_strict_int(val):
        if val < 0 or val > 23:
            raise InvalidFieldError(path, "must be between 0 and 23")
    elif isinstance(val, str):
        parse_dhaka_ts(val, path)
    else:
        raise InvalidFieldError(path, "must be an integer (0-23) or Dhaka ISO timestamp")


def _validate_session_start(payload: dict[str, Any]) -> None:
    cfg = _require_present(payload, "config", "config")
    if not isinstance(cfg, dict):
        raise InvalidFieldError("config", "must be an object")

    _validate_night_bound(cfg, "night_start")
    _validate_night_bound(cfg, "night_end")
    _require_strict_int(
        cfg, "hold_capacity_per_hour", min_value=0, path="config.hold_capacity_per_hour"
    )
    _require_strict_int(cfg, "gap_timeout_ms", min_value=1, path="config.gap_timeout_ms")

    accounts = _require_present(cfg, "accounts", "config.accounts")
    if isinstance(accounts, list):
        if len(accounts) == 0:
            raise InvalidFieldError("config.accounts", "must be non-empty")
        for idx, acc in enumerate(accounts):
            apath = f"config.accounts[{idx}]"
            if not isinstance(acc, dict):
                raise InvalidFieldError(apath, "must be an object")
            _require_non_empty_str(acc, "account_id", f"{apath}.account_id")
            _require_strict_int(acc, "balance", min_value=0, path=f"{apath}.balance")
            if "avg_monthly_out" in acc and acc["avg_monthly_out"] is not None:
                _require_strict_int(
                    acc, "avg_monthly_out", min_value=0, path=f"{apath}.avg_monthly_out"
                )
    elif isinstance(accounts, dict):
        if len(accounts) == 0:
            raise InvalidFieldError("config.accounts", "must be non-empty")
        for acc_id, acc in accounts.items():
            if not is_non_empty_str(acc_id):
                raise InvalidFieldError("config.accounts", "account_id must be a non-empty string")
            if is_strict_int(acc):
                if acc < 0:
                    raise InvalidFieldError(f"config.accounts.{acc_id}", "must be >= 0")
            elif isinstance(acc, dict):
                _require_strict_int(
                    acc, "balance", min_value=0, path=f"config.accounts.{acc_id}.balance"
                )
                if "avg_monthly_out" in acc and acc["avg_monthly_out"] is not None:
                    _require_strict_int(
                        acc,
                        "avg_monthly_out",
                        min_value=0,
                        path=f"config.accounts.{acc_id}.avg_monthly_out",
                    )
            else:
                raise InvalidFieldError(f"config.accounts.{acc_id}", "must be an object or integer")
    else:
        raise InvalidFieldError("config.accounts", "must be a non-empty list or object")

    raw_rules = _require_present(cfg, "rules", "config.rules")
    _validate_rules_container(raw_rules, "config.rules")


def _validate_counterparty(cp: Any) -> None:
    if not isinstance(cp, dict):
        raise InvalidFieldError("counterparty", "must be an object")
    _require_non_empty_str(cp, "account_id", "counterparty.account_id")
    _require_non_empty_str(cp, "bank", "counterparty.bank")
    _require_non_empty_str(cp, "name", "counterparty.name")
    if "first_seen" not in cp:
        raise MissingFieldError("counterparty.first_seen")
    if cp["first_seen"] is not None:
        fs = cp["first_seen"]
        if isinstance(fs, str) and _DATE_RE.match(fs):
            try:
                datetime.strptime(fs, "%Y-%m-%d")
            except ValueError as exc:
                raise InvalidFieldError("counterparty.first_seen", "invalid calendar date") from exc
        else:
            parse_dhaka_ts(fs, "counterparty.first_seen")


def validate_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate event envelope and type-specific fields. Returns {'ts_epoch': int}."""
    _require_non_empty_str(payload, "session_id")
    _require_strict_int(payload, "seq", min_value=0)
    event_type = _require_non_empty_str(payload, "type")
    if event_type not in KNOWN_TYPES:
        raise UnknownTypeError(event_type)

    ts_val = _require_present(payload, "ts")
    ts_epoch = parse_dhaka_ts(ts_val, "ts")
    rec_val = _require_present(payload, "received_at")
    parse_dhaka_ts(rec_val, "received_at")

    if event_type == "SESSION_START":
        _validate_session_start(payload)
    elif event_type == "SESSION_END":
        pass
    elif event_type == "RULES_UPDATE":
        raw_rules = _require_present(payload, "rules", "rules")
        _validate_rules_container(raw_rules, "rules")
    elif event_type == "LOGIN":
        _require_customer(payload)
        _require_non_empty_str(payload, "device_id")
        _require_non_empty_str(payload, "geo")
        _require_bool(payload, "success")
    elif event_type == "DEVICE_CHANGE":
        _require_customer(payload)
        _require_non_empty_str(payload, "old_device_id")
        _require_non_empty_str(payload, "new_device_id")
    elif event_type == "SIM_SWAP":
        _require_customer(payload)
    elif event_type == "PASSWORD_RESET":
        _require_customer(payload)
        _require_non_empty_str(payload, "device_id")
        _require_non_empty_str(payload, "method")
    elif event_type == "BENEFICIARY_ADD":
        _require_customer(payload)
        ben = _require_present(payload, "beneficiary")
        if not isinstance(ben, dict):
            raise InvalidFieldError("beneficiary", "must be an object")
        _require_non_empty_str(ben, "account_id", "beneficiary.account_id")
        _require_non_empty_str(ben, "bank", "beneficiary.bank")
        _require_non_empty_str(ben, "name", "beneficiary.name")
    elif event_type == "ANALYST_VERDICT":
        _require_strict_int(payload, "ref_seq", min_value=0)
        verdict = _require_non_empty_str(payload, "verdict")
        if verdict not in VALID_VERDICTS:
            raise InvalidFieldError("verdict", f"must be one of {sorted(VALID_VERDICTS)}")
    elif event_type == "SALARY_CREDIT":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "source")
    elif event_type == "REMITTANCE_IN":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "source_country")
    elif event_type == "TRANSFER":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        rail = _require_non_empty_str(payload, "rail")
        if rail not in VALID_RAILS:
            raise InvalidFieldError("rail", f"must be one of {sorted(VALID_RAILS)}")
        _require_non_empty_str(payload, "device_id")
        _require_non_empty_str(payload, "geo")
        _validate_counterparty(_require_present(payload, "counterparty"))
        _validate_optional_memo(payload)
    elif event_type == "MFS_CASHOUT":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "agent_id")
        _require_non_empty_str(payload, "geo")
        _validate_optional_memo(payload)
    elif event_type == "CARD_TXN":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "card_id")
        merchant = _require_present(payload, "merchant")
        if not isinstance(merchant, dict):
            raise InvalidFieldError("merchant", "must be an object")
        _require_non_empty_str(merchant, "id", "merchant.id")
        _require_non_empty_str(merchant, "category", "merchant.category")
        _require_non_empty_str(merchant, "country", "merchant.country")
        entry_mode = _require_non_empty_str(payload, "entry_mode")
        if entry_mode not in VALID_ENTRY_MODES:
            raise InvalidFieldError("entry_mode", f"must be one of {sorted(VALID_ENTRY_MODES)}")
    elif event_type == "BILL_PAY":
        _require_customer(payload)
        _require_non_empty_str(payload, "account_id")
        _require_strict_int(payload, "amount", min_value=1)
        _require_non_empty_str(payload, "biller_category")

    return {"ts_epoch": ts_epoch}
