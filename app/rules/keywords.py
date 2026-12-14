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
    "event.source",
    "event.source_country",
    "event.success",
    "event.old_device_id",
    "event.new_device_id",
    "event.method",
    "event.customer.id",
    "event.customer.segment",
    "event.customer.age_band",
    "event.customer.account_age_days",
    "event.customer.last_active_days",
    "event.customer.avg_monthly_out",
    "event.customer.home_geo",
    "event.merchant.id",
    "event.merchant.category",
    "event.merchant.country",
    "event.counterparty.account_id",
    "event.counterparty.bank",
    "event.counterparty.name",
    "event.counterparty.first_seen",
    "event.beneficiary.account_id",
    "event.beneficiary.bank",
    "event.beneficiary.name",
})

FEATURE_KEYWORDS = frozenset(FEATURE_SPECS.keys())
ALL_KEYWORDS = EVENT_FIELDS | BUILTIN_FACTS | FEATURE_KEYWORDS
