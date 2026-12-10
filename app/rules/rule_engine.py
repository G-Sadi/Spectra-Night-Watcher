from .operators import compare
from .facts import resolve_fact, build_builtin_facts
from .feature_calculator import calculate_features
from .rule_parser import compile_ruleset

def evaluate_condition(condition, event, session, features, builtins):
    if "all" in condition:
        return all(evaluate_condition(c, event, session, features, builtins)
                   for c in condition["all"])
    if "any" in condition:
        return any(evaluate_condition(c, event, session, features, builtins)
                   for c in condition["any"])
    if "not" in condition:
        return not evaluate_condition(condition["not"], event, session, features, builtins)

    fact = condition["fact"]
    value = resolve_fact(fact, event, session, features, builtins)
    return compare(value, condition["op"], condition.get("value"))

def evaluate_rules(event, session, ruleset):
    """
    Contract for Member 1:
      evaluate_rules(event, session, ruleset) -> dict
    session["history"] must contain earlier valid events in seq order.
    """
    compiled = ruleset if "compiled" in ruleset else compile_ruleset(ruleset)
    active = compiled.get("compiled", compiled)
    history = session.get("history", [])
    features = calculate_features(event, history)
    builtins = build_builtin_facts(event, session)

    matched = []
    decision = active.get("default", {}).get("decision", "APPROVE")
    reason = active.get("default", {}).get("reason", "NONE")
    freeze = False

    for rule in active.get("rules", []):
        if not rule.get("enabled", True):
            continue
        if evaluate_condition(rule["when"], event, session, features, builtins):
            matched.append(rule["id"])
            decision = rule["then"]["decision"]
            reason = rule["then"]["reason"]
            freeze = rule["then"].get("freeze", False)
            if rule.get("stop", False):
                break

    # Only report facts referenced by enabled rules.
    names = set()
    def collect(node):
        if "fact" in node:
            names.add(node["fact"])
        elif "all" in node:
            for child in node["all"]: collect(child)
        elif "any" in node:
            for child in node["any"]: collect(child)
        elif "not" in node:
            collect(node["not"])
    for rule in active.get("rules", []):
        if rule.get("enabled", True):
            collect(rule["when"])

    all_values = {**features, **builtins}
    facts_out = {}
    for name in sorted(names):
        if name.startswith("event."):
            facts_out[name] = resolve_fact(name, event, session, features, builtins)
        elif name in all_values:
            facts_out[name] = all_values[name]
        else:
            facts_out[name] = None

    return {
        "decision": decision,
        "reason_codes": [reason],
        "matched_rules": matched,
        "freeze": freeze,
        "facts": facts_out,
        "features": features,
    }
