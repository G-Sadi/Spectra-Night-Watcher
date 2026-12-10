from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Union

VALID_OPS = frozenset({
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "contains_any",
    "is_missing",
})


@dataclass(frozen=True, slots=True)
class LeafCondition:
    field: str
    op: str
    value: Any = None


@dataclass(frozen=True, slots=True)
class AllCondition:
    children: tuple[ConditionNode, ...]


@dataclass(frozen=True, slots=True)
class AnyCondition:
    children: tuple[ConditionNode, ...]


@dataclass(frozen=True, slots=True)
class NotCondition:
    child: ConditionNode


ConditionNode = Union[LeafCondition, AllCondition, AnyCondition, NotCondition]


@dataclass(frozen=True, slots=True)
class CompiledRule:
    id: str
    priority: int
    enabled: bool
    action: Literal["APPROVE", "HOLD", "DECLINE"]
    reason_code: str
    condition: ConditionNode
    referenced_keywords: frozenset[str]
    stop: bool = False
    freeze: bool = False


def extract_keywords(node: ConditionNode) -> frozenset[str]:
    found: set[str] = set()

    def _walk(cur: ConditionNode) -> None:
        if isinstance(cur, LeafCondition):
            found.add(cur.field)
        elif isinstance(cur, (AllCondition, AnyCondition)):
            for child in cur.children:
                _walk(child)
        elif isinstance(cur, NotCondition):
            _walk(cur.child)

    _walk(node)
    return frozenset(found)


def parse_ast(data: Any) -> ConditionNode:
    """Validate and parse a JSON AST dict into a typed ConditionNode."""
    if not isinstance(data, dict):
        raise ValueError("AST node must be a JSON object")

    if "all" in data:
        raw_children = data["all"]
        if not isinstance(raw_children, list):
            raise ValueError("'all' must be a list")
        return AllCondition(tuple(parse_ast(c) for c in raw_children))

    if "any" in data:
        raw_children = data["any"]
        if not isinstance(raw_children, list):
            raise ValueError("'any' must be a list")
        return AnyCondition(tuple(parse_ast(c) for c in raw_children))

    if "not" in data:
        return NotCondition(parse_ast(data["not"]))

    field = data.get("field")
    op = data.get("op")
    if not isinstance(field, str) or not field:
        raise ValueError("Leaf node requires non-empty string 'field'")
    if not isinstance(op, str) or op not in VALID_OPS:
        raise ValueError(f"Unsupported operator: {op!r}")

    value = data.get("value")
    if op in {"gt", "gte", "lt", "lte"} and type(value) is not int:
        raise ValueError(f"Operator '{op}' requires an integer value")
    if op in {"in", "not_in", "contains_any"} and not isinstance(value, list):
        raise ValueError(f"Operator '{op}' requires a list value")
    if op in {"eq", "neq"} and "value" not in data:
        raise ValueError(f"Operator '{op}' requires 'value'")

    return LeafCondition(field=field, op=op, value=value)
