from __future__ import annotations

from app.rules.evaluator import eval_condition, evaluate_ruleset
from app.rules.models import (
    AllCondition,
    AnyCondition,
    CompiledRule,
    LeafCondition,
    NotCondition,
)


def test_strict_typing_bool_is_not_int() -> None:
    node = LeafCondition("event.amount", "eq", 1)
    assert eval_condition(node, {"amount": True}, {}) is False
    assert eval_condition(node, {"amount": 1}, {}) is True


def test_missing_and_type_mismatch_for_neq_and_not_in() -> None:
    neq_node = LeafCondition("f.last_ip_country", "neq", "BD")
    assert eval_condition(neq_node, {}, {"f.last_ip_country": None}) is False
    assert eval_condition(neq_node, {}, {"f.last_ip_country": 123}) is False
    assert eval_condition(neq_node, {}, {"f.last_ip_country": "US"}) is True

    # Surrounding not flips False to True
    assert eval_condition(NotCondition(neq_node), {}, {"f.last_ip_country": None}) is True

    not_in_node = LeafCondition("event.ip_country", "not_in", [])
    assert eval_condition(not_in_node, {"ip_country": "BD"}, {}) is True
    assert eval_condition(not_in_node, {}, {}) is False


def test_contains_any_nfc_case_insensitive_and_empty() -> None:
    node = LeafCondition("event.memo", "contains_any", ["caf\u00e9", "urgent"])
    # NFD 'cafe\u0301' normalizes to NFC 'caf\u00e9'
    assert eval_condition(node, {"memo": "Pay at CAFE\u0301 now"}, {}) is True
    assert eval_condition(node, {"memo": "normal rent"}, {}) is False
    assert eval_condition(LeafCondition("event.memo", "contains_any", []), {"memo": "abc"}, {}) is False
    assert eval_condition(LeafCondition("event.memo", "contains_any", [""]), {"memo": "abc"}, {}) is True
    assert eval_condition(LeafCondition("event.memo", "contains_any", [""]), {"memo": None}, {}) is False


def test_empty_all_any_and_unknown_keyword() -> None:
    assert eval_condition(AllCondition(()), {}, {}) is True
    assert eval_condition(AnyCondition(()), {}, {}) is False
    assert eval_condition(LeafCondition("unknown.keyword", "is_missing", True), {}, {}) is True


def test_multi_match_precedence_stop_and_freeze() -> None:
    r1 = CompiledRule(
        id="b_hold",
        priority=1,
        enabled=True,
        action="HOLD",
        reason_code="RC_HOLD",
        condition=LeafCondition("event.amount", "gt", 100),
        referenced_keywords=frozenset({"event.amount"}),
    )
    r2 = CompiledRule(
        id="a_decline",
        priority=1,
        enabled=True,
        action="DECLINE",
        reason_code="RC_DEC",
        condition=LeafCondition("event.amount", "gt", 100),
        referenced_keywords=frozenset({"event.amount"}),
        freeze=True,
        stop=True,
    )
    r3 = CompiledRule(
        id="c_after_stop",
        priority=2,
        enabled=True,
        action="HOLD",
        reason_code="RC_AFTER",
        condition=LeafCondition("event.amount", "gt", 100),
        referenced_keywords=frozenset({"event.amount"}),
    )

    res = evaluate_ruleset([r1, r2, r3], {"amount": 500}, {})
    # Sorted by (priority, id): a_decline (1) runs first, stops!
    assert res.decision == "DECLINE"
    assert res.matched_rules == ["a_decline"]
    assert res.reason_codes == ["RC_DEC"]
    assert res.should_freeze is True
