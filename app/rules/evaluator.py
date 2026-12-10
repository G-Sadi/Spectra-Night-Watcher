from __future__ import annotations

import unicodedata
from typing import Any

from app.features.facts import resolve_event_field
from app.rules.combine import CombineResult, combine_matches
from app.rules.keywords import EVENT_FIELDS
from app.rules.models import (
    AllCondition,
    AnyCondition,
    CompiledRule,
    ConditionNode,
    LeafCondition,
    NotCondition,
)


def _norm_str(value: str) -> str:
    return unicodedata.normalize("NFC", value).lower()


def _resolve_field(field: str, event: dict[str, Any], facts: dict[str, Any]) -> Any:
    if field.startswith("event."):
        if field in EVENT_FIELDS:
            return resolve_event_field(event, field)
        return None
    if field in facts:
        return facts[field]
    return None


def _eval_leaf(leaf: LeafCondition, event: dict[str, Any], facts: dict[str, Any]) -> bool:
    fact = _resolve_field(leaf.field, event, facts)
    op = leaf.op
    val = leaf.value

    if op == "is_missing":
        if val is False:
            return fact is not None
        return fact is None

    if fact is None:
        return False

    if op == "eq":
        return type(fact) is type(val) and fact == val

    if op == "neq":
        return type(fact) is type(val) and fact != val

    if op in {"gt", "gte", "lt", "lte"}:
        if type(fact) is not int or type(val) is not int:
            return False
        if op == "gt":
            return fact > val
        if op == "gte":
            return fact >= val
        if op == "lt":
            return fact < val
        return fact <= val

    if op == "in":
        if not isinstance(val, list):
            return False
        return any(type(fact) is type(item) and fact == item for item in val)

    if op == "not_in":
        if not isinstance(val, list):
            return False
        return not any(type(fact) is type(item) and fact == item for item in val)

    if op == "contains_any":
        if not isinstance(fact, str) or not isinstance(val, list) or len(val) == 0:
            return False
        norm_fact = _norm_str(fact)
        for item in val:
            if isinstance(item, str) and _norm_str(item) in norm_fact:
                return True
        return False

    return False


def eval_condition(node: ConditionNode, event: dict[str, Any], facts: dict[str, Any]) -> bool:
    if isinstance(node, LeafCondition):
        return _eval_leaf(node, event, facts)
    if isinstance(node, AllCondition):
        return all(eval_condition(child, event, facts) for child in node.children)
    if isinstance(node, AnyCondition):
        return any(eval_condition(child, event, facts) for child in node.children)
    if isinstance(node, NotCondition):
        return not eval_condition(node.child, event, facts)
    return False


def evaluate_ruleset(
    rules: list[CompiledRule],
    event: dict[str, Any],
    facts: dict[str, Any],
    *,
    default_decision: str = "APPROVE",
) -> CombineResult:
    enabled_sorted = sorted(
        (r for r in rules if r.enabled),
        key=lambda r: (r.priority, r.id),
    )

    matches: list[CompiledRule] = []
    for rule in enabled_sorted:
        if eval_condition(rule.condition, event, facts):
            matches.append(rule)
            if rule.stop:
                break

    return combine_matches(matches, default_decision=default_decision)
