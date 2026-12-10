from __future__ import annotations

from app.features.facts import BUILTIN_FACTS
from app.features.registry import FEATURE_SPECS

EVENT_FIELDS = frozenset({
    "event.type",
    "event.account_id",
    "event.amount",
    "event.device_id",
    "event.ip_country",
    "event.memo",
    "event.agent_id",
    "event.merchant_id",
    "event.mcc",
    "event.biller_id",
    "event.counterparty.account_id",
    "event.counterparty.kind",
    "event.counterparty.first_seen",
})

FEATURE_KEYWORDS = frozenset(FEATURE_SPECS.keys())
ALL_KEYWORDS = EVENT_FIELDS | BUILTIN_FACTS | FEATURE_KEYWORDS
