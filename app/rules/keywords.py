from __future__ import annotations

from app.features.facts import BUILTIN_FACTS
from app.features.registry import FEATURE_SPECS

EVENT_FIELDS = frozenset({
    "event.type",
    "event.account_id",
    "event.amount",
    "event.rail",
    "event.device_id",
    "event.geo",
    "event.memo",
    "event.agent_id",
    "event.card_id",
    "event.entry_mode",
    "event.biller_category",
    "event.customer.id",
    "event.customer.home_geo",
    "event.merchant.id",
    "event.merchant.category",
    "event.merchant.country",
    "event.counterparty.account_id",
    "event.counterparty.bank",
    "event.counterparty.name",
    "event.counterparty.first_seen",
})

FEATURE_KEYWORDS = frozenset(FEATURE_SPECS.keys())
ALL_KEYWORDS = EVENT_FIELDS | BUILTIN_FACTS | FEATURE_KEYWORDS
