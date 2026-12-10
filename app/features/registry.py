from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.api.validation import MONEY_OUT_TYPES

AggKind = Literal["count", "distinct", "sum", "max", "latest", "mins_since"]

_OUT4 = MONEY_OUT_TYPES
_TRANSFER = frozenset({"TRANSFER"})
_MFS = frozenset({"MFS_CASHOUT"})
_CARD = frozenset({"CARD_TXN"})
_BILL = frozenset({"BILL_PAY"})
_LOGIN = frozenset({"LOGIN"})
_DEV_CHG = frozenset({"DEVICE_CHANGE"})
_SIM_SWAP = frozenset({"SIM_SWAP"})
_PWD_RESET = frozenset({"PASSWORD_RESET"})
_OUT2 = frozenset({"TRANSFER", "MFS_CASHOUT"})
_LOGIN_OR_TX = frozenset({"LOGIN", "TRANSFER"})

MINUTE = 60


def _is_login_fail(ev: dict[str, Any]) -> bool:
    return ev.get("success") is False


def _is_login_ok(ev: dict[str, Any]) -> bool:
    return ev.get("success") is True


def _is_small_card(ev: dict[str, Any]) -> bool:
    amt = ev.get("amount")
    return type(amt) is int and amt <= 100


def _is_big_out(ev: dict[str, Any]) -> bool:
    amt = ev.get("amount")
    return type(amt) is int and amt >= 10000


def _is_new_cp(ev: dict[str, Any]) -> bool:
    cp = ev.get("counterparty")
    return isinstance(cp, dict) and cp.get("first_seen") is None


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    agg: AggKind
    window_s: int | None
    group_by: str
    event_types: frozenset[str]
    value_field: str | None = None
    include_current: bool = False
    predicate: Callable[[dict[str, Any]], bool] | None = None


FEATURE_SPECS: dict[str, FeatureSpec] = {
    spec.name: spec
    for spec in [
        # Count (empty = 0)
        FeatureSpec("f.bills_20m", "count", 20 * MINUTE, "account_id", _BILL),
        FeatureSpec("f.card_cnt_5m", "count", 5 * MINUTE, "card_id", _CARD),
        FeatureSpec("f.card_count_10m", "count", 10 * MINUTE, "card_id", _CARD),
        FeatureSpec("f.card_txn_15m", "count", 15 * MINUTE, "card_id", _CARD),
        FeatureSpec("f.card_30m", "count", 30 * MINUTE, "card_id", _CARD),
        FeatureSpec("f.small_card_10m", "count", 10 * MINUTE, "card_id", _CARD, predicate=_is_small_card),
        FeatureSpec("f.cash_count_60m", "count", 60 * MINUTE, "customer_id", _MFS),
        FeatureSpec("f.cashouts_10m", "count", 10 * MINUTE, "account_id", _MFS),
        FeatureSpec("f.dev_big_60m", "count", 60 * MINUTE, "device_id", _OUT2, predicate=_is_big_out),
        FeatureSpec("f.dev_fail_30m", "count", 30 * MINUTE, "device_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.failed_25m", "count", 25 * MINUTE, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.failed_logins_20m", "count", 20 * MINUTE, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.failed_logins_30m", "count", 30 * MINUTE, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.failed_logins_45m", "count", 45 * MINUTE, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.failed_logins_60m", "count", 60 * MINUTE, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.out_cnt_60m", "count", 60 * MINUTE, "account_id", _OUT4),
        FeatureSpec("f.out_count_10m", "count", 10 * MINUTE, "account_id", _OUT4),
        FeatureSpec("f.out_count_15m", "count", 15 * MINUTE, "account_id", _OUT4),
        FeatureSpec("f.out_count_20m", "count", 20 * MINUTE, "account_id", _OUT4),
        FeatureSpec("f.out_count_25m", "count", 25 * MINUTE, "account_id", _OUT4),
        FeatureSpec("f.out_count_30m", "count", 30 * MINUTE, "account_id", _OUT4),

        # Distinct (empty = 0)
        FeatureSpec("f.agents_90m", "distinct", 90 * MINUTE, "account_id", _MFS, "agent_id", include_current=True),
        FeatureSpec("f.cp_senders_30m", "distinct", 30 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=True),
        FeatureSpec("f.senders_15m", "distinct", 15 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=True),
        FeatureSpec("f.senders_to_cp_60m", "distinct", 60 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=True),
        FeatureSpec("f.payers_60m", "distinct", 60 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=False),
        FeatureSpec("f.dev_people_60m", "distinct", 60 * MINUTE, "device_id", _LOGIN_OR_TX, "customer_id"),
        FeatureSpec("f.devices_60m", "distinct", 60 * MINUTE, "customer_id", _LOGIN, "device_id"),

        # Sum (empty = 0)
        FeatureSpec("f.out_sum_15m", "sum", 15 * MINUTE, "account_id", _OUT4, "amount"),
        FeatureSpec("f.out_sum_30m", "sum", 30 * MINUTE, "account_id", _OUT4, "amount"),
        FeatureSpec("f.out_sum_60m", "sum", 60 * MINUTE, "account_id", _OUT4, "amount"),
        FeatureSpec("f.out_sum_90m", "sum", 90 * MINUTE, "account_id", _OUT4, "amount"),
        FeatureSpec("f.out_sum_30m_inc", "sum", 30 * MINUTE, "account_id", _OUT4, "amount", include_current=True),
        FeatureSpec("f.out_new_sum_90m", "sum", 90 * MINUTE, "account_id", _TRANSFER, "amount", predicate=_is_new_cp),
        FeatureSpec("f.cust_amt_60m", "sum", 60 * MINUTE, "customer_id", _LOGIN_OR_TX, "amount"),

        # Max (empty = None)
        FeatureSpec("f.card_max_30m", "max", 30 * MINUTE, "card_id", _CARD, "amount"),
        FeatureSpec("f.card_max_120m", "max", 120 * MINUTE, "card_id", _CARD, "amount", include_current=True),
        FeatureSpec("f.cash_max_45m", "max", 45 * MINUTE, "account_id", _MFS, "amount"),
        FeatureSpec("f.tr_max_60m", "max", 60 * MINUTE, "account_id", _TRANSFER, "amount"),

        # Latest (empty = None)
        FeatureSpec("f.last_memo", "latest", None, "account_id", _TRANSFER, "memo"),
        FeatureSpec("f.last_out_memo", "latest", None, "account_id", _OUT2, "memo"),
        FeatureSpec("f.last_reset_method", "latest", None, "customer_id", _PWD_RESET, "method"),
        FeatureSpec("f.new_device", "latest", None, "customer_id", _DEV_CHG, "new_device_id"),

        # Mins since (empty = None, floor)
        FeatureSpec("f.mins_since_sim_swap", "mins_since", None, "customer_id", _SIM_SWAP),
        FeatureSpec("f.mins_since_reset", "mins_since", None, "customer_id", _PWD_RESET),
        FeatureSpec("f.mins_since_device_change", "mins_since", None, "customer_id", _DEV_CHG),
        FeatureSpec("f.mins_since_login", "mins_since", None, "customer_id", _LOGIN, predicate=_is_login_ok),
        FeatureSpec("f.mins_since_fail", "mins_since", None, "customer_id", _LOGIN, predicate=_is_login_fail),
        FeatureSpec("f.mins_since_out", "mins_since", None, "account_id", _OUT4),
    ]
}
