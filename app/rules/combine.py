from __future__ import annotations

from dataclasses import dataclass

from app.rules.models import CompiledRule

_PRECEDENCE = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


@dataclass(frozen=True, slots=True)
class CombineResult:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    should_freeze: bool


def combine_matches(
    matches: list[CompiledRule],
    default_decision: str = "APPROVE",
) -> CombineResult:
    """Resolve multi-match aggregation: DECLINE > HOLD > APPROVE; deduped reason_codes of winning decision."""
    if not matches:
        return CombineResult(
            decision=default_decision,
            reason_codes=["NONE"],
            matched_rules=[],
            should_freeze=False,
        )

    decision = max((r.action for r in matches), key=lambda a: _PRECEDENCE[a])
    matched_rules = [r.id for r in matches]

    reason_codes: list[str] = []
    seen_reasons: set[str] = set()
    for rule in matches:
        if rule.action == decision and rule.reason_code not in seen_reasons:
            seen_reasons.add(rule.reason_code)
            reason_codes.append(rule.reason_code)

    should_freeze = decision == "DECLINE" and any(
        r.action == "DECLINE" and r.freeze for r in matches
    )

    return CombineResult(
        decision=decision,
        reason_codes=reason_codes,
        matched_rules=matched_rules,
        should_freeze=should_freeze,
    )
