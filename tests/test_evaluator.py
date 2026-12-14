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
    neq_node = LeafCondition("f.last_reset_method", "neq", "SMS")
    assert eval_condition(neq_node, {}, {"f.last_reset_method": None}) is False
    assert eval_condition(neq_node, {}, {"f.last_reset_method": 123}) is False
    assert eval_condition(neq_node, {}, {"f.last_reset_method": "EMAIL"}) is True

    assert eval_condition(NotCondition(neq_node), {}, {"f.last_reset_method": None}) is True

    not_in_node = LeafCondition("event.geo", "not_in", [])
    assert eval_condition(not_in_node, {"geo": "Dhaka"}, {}) is True
    assert eval_condition(not_in_node, {}, {}) is False


def test_contains_any_nfc_case_insensitive_and_empty() -> None:
    node = LeafCondition("event.memo", "contains_any", ["caf\u00e9", "urgent"])
    assert eval_condition(node, {"memo": "Pay at CAFE\u0301 now"}, {}) is True
    assert eval_condition(node, {"memo": "normal rent"}, {}) is False
    assert eval_condition(LeafCondition("event.memo", "contains_any", []), {"memo": "abc"}, {}) is False
    assert eval_condition(LeafCondition("event.memo", "contains_any", [""]), {"memo": "abc"}, {}) is True
    assert eval_condition(LeafCondition("event.memo", "contains_any", [""]), {"memo": None}, {}) is False


def test_empty_all_any_and_unknown_keyword() -> None:
    assert eval_condition(AllCondition(()), {}, {}) is True
    assert eval_condition(AnyCondition(()), {}, {}) is False
    assert eval_condition(LeafCondition("unknown.keyword", "is_missing", True), {}, {}) is True


def test_multi_match_winning_reason_codes_stop_and_freeze() -> None:
    r1 = CompiledRule(
        id="a_hold",
        priority=1,
        enabled=True,
        action="HOLD",
        reason_code="RC_HOLD",
        condition=LeafCondition("event.amount", "gt", 100),
        referenced_keywords=frozenset({"event.amount"}),
    )
    r2 = CompiledRule(
        id="b_decline",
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
    assert res.decision == "DECLINE"
    assert res.matched_rules == ["a_hold", "b_decline"]
    # Only winning decision's reason_codes!
    assert res.reason_codes == ["RC_DEC"]
    assert res.should_freeze is True

    # No match -> ruleset.default
    res_none = evaluate_ruleset([r1], {"amount": 50}, {}, default_decision="HOLD")
    assert res_none.decision == "HOLD"
    assert res_none.reason_codes == ["NONE"]


def test_numeric_and_in_type_safety_and_is_missing_false() -> None:
    assert eval_condition(LeafCondition("event.amount", "gte", 100), {"amount": True}, {}) is False
    assert eval_condition(LeafCondition("event.amount", "lte", 100), {"amount": "100"}, {}) is False
    assert eval_condition(LeafCondition("event.amount", "in", [True, "1"]), {"amount": 1}, {}) is False
    assert eval_condition(LeafCondition("event.amount", "in", []), {"amount": 1}, {}) is False
    assert eval_condition(LeafCondition("event.memo", "is_missing", False), {"memo": "hi"}, {}) is True
    assert eval_condition(LeafCondition("event.memo", "is_missing", False), {}, {}) is False
