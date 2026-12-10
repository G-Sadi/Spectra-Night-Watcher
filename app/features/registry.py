from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.api.validation import MONEY_IN_TYPES, MONEY_OUT_TYPES

AggKind = Literal["count", "distinct", "sum", "max", "latest", "mins_since"]

_TRANSFER = frozenset({"TRANSFER"})
_MFS = frozenset({"MFS_CASHOUT"})
_CARD = frozenset({"CARD_TXN"})
_BILL = frozenset({"BILL_PAY"})

MINUTE = 60
HOUR = 3600
DAY = 86400


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    agg: AggKind
    window_s: int | None
    group_by: str
    event_types: frozenset[str]
    value_field: str | None = None
    include_current: bool = False


FEATURE_SPECS: dict[str, FeatureSpec] = {
    spec.name: spec
    for spec in [
        # 6 features that include the current event if it qualifies (+cur)
        FeatureSpec("f.agents_90m", "distinct", 90 * MINUTE, "account_id", _MFS, "agent_id", include_current=True),
        FeatureSpec("f.card_max_120m", "max", 120 * MINUTE, "account_id", _CARD, "amount", include_current=True),
        FeatureSpec("f.cp_senders_30m", "distinct", 30 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=True),
        FeatureSpec("f.out_sum_30m_inc", "sum", 30 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount", include_current=True),
        FeatureSpec("f.senders_15m", "distinct", 15 * MINUTE, "device_id", MONEY_OUT_TYPES, "account_id", include_current=True),
        FeatureSpec("f.senders_to_cp_60m", "distinct", 60 * MINUTE, "cp_account_id", _TRANSFER, "account_id", include_current=True),

        # Outbound velocity & amounts (exclude current)
        FeatureSpec("f.out_count_5m", "count", 5 * MINUTE, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.out_count_15m", "count", 15 * MINUTE, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.out_count_30m", "count", 30 * MINUTE, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.out_count_60m", "count", 60 * MINUTE, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.out_count_24h", "count", DAY, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.out_sum_5m", "sum", 5 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_sum_15m", "sum", 15 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_sum_30m", "sum", 30 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_sum_60m", "sum", 60 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_sum_24h", "sum", DAY, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_max_60m", "max", 60 * MINUTE, "account_id", MONEY_OUT_TYPES, "amount"),
        FeatureSpec("f.out_max_24h", "max", DAY, "account_id", MONEY_OUT_TYPES, "amount"),

        # Inbound velocity & recency
        FeatureSpec("f.in_count_60m", "count", 60 * MINUTE, "account_id", MONEY_IN_TYPES),
        FeatureSpec("f.in_sum_60m", "sum", 60 * MINUTE, "account_id", MONEY_IN_TYPES, "amount"),
        FeatureSpec("f.in_sum_24h", "sum", DAY, "account_id", MONEY_IN_TYPES, "amount"),
        FeatureSpec("f.mins_since_in", "mins_since", None, "account_id", MONEY_IN_TYPES),

        # Transfer & counterparty
        FeatureSpec("f.tx_count_15m", "count", 15 * MINUTE, "account_id", _TRANSFER),
        FeatureSpec("f.tx_count_60m", "count", 60 * MINUTE, "account_id", _TRANSFER),
        FeatureSpec("f.tx_sum_60m", "sum", 60 * MINUTE, "account_id", _TRANSFER, "amount"),
        FeatureSpec("f.tx_sum_24h", "sum", DAY, "account_id", _TRANSFER, "amount"),
        FeatureSpec("f.distinct_cp_60m", "distinct", 60 * MINUTE, "account_id", _TRANSFER, "cp_account_id"),
        FeatureSpec("f.distinct_cp_24h", "distinct", DAY, "account_id", _TRANSFER, "cp_account_id"),
        FeatureSpec("f.cp_tx_count_24h", "count", DAY, "account_cp", _TRANSFER),
        FeatureSpec("f.cp_tx_sum_24h", "sum", DAY, "account_cp", _TRANSFER, "amount"),
        FeatureSpec("f.mins_since_cp_tx", "mins_since", None, "account_cp", _TRANSFER),

        # MFS cashout
        FeatureSpec("f.cashout_count_60m", "count", 60 * MINUTE, "account_id", _MFS),
        FeatureSpec("f.cashout_sum_60m", "sum", 60 * MINUTE, "account_id", _MFS, "amount"),
        FeatureSpec("f.cashout_sum_24h", "sum", DAY, "account_id", _MFS, "amount"),

        # Card & bill pay
        FeatureSpec("f.card_count_60m", "count", 60 * MINUTE, "account_id", _CARD),
        FeatureSpec("f.card_sum_60m", "sum", 60 * MINUTE, "account_id", _CARD, "amount"),
        FeatureSpec("f.bill_count_60m", "count", 60 * MINUTE, "account_id", _BILL),

        # Device / country / recency
        FeatureSpec("f.distinct_devices_24h", "distinct", DAY, "account_id", MONEY_OUT_TYPES, "device_id"),
        FeatureSpec("f.distinct_countries_24h", "distinct", DAY, "account_id", MONEY_OUT_TYPES, "ip_country"),
        FeatureSpec("f.last_ip_country", "latest", None, "account_id", MONEY_OUT_TYPES, "ip_country"),
        FeatureSpec("f.last_device_id", "latest", None, "account_id", MONEY_OUT_TYPES, "device_id"),
        FeatureSpec("f.mins_since_out", "mins_since", None, "account_id", MONEY_OUT_TYPES),
        FeatureSpec("f.device_tx_count_60m", "count", 60 * MINUTE, "device_id", MONEY_OUT_TYPES),
    ]
}
