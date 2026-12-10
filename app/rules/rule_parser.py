
import re

REASON_MAP = {
    "account takeover": "ACCOUNT_TAKEOVER",
    "mule activity": "MULE_ACTIVITY",
    "social engineering scam": "SOCIAL_ENGINEERING",
    "mule activity": "MULE_ACTIVITY",
    "card testing": "CARD_TESTING",
    "dormant reactivation": "DORMANT_REACTIVATION",
}


def _number(text, default=None):
    m = re.search(r"(?<!\w)(\d+)(?!\w)", text)
    return int(m.group(1)) if m else default


def _find_threshold(text, phrases, default=None):
    for phrase in phrases:
        m = re.search(phrase, text, re.I)
        if m:
            return int(m.group(1))
    return default


def compile_rule(rule):
    """
    Starter deterministic compiler for P-03 rule patterns.
    """

    text = rule["text"]
    low = text.lower()

    # SIM swap recency condition
    sim_limit = _find_threshold(
        low,
        [
            r"sim (?:was )?swapped\s+(\d+)\s+minutes? ago or less",
            r"sim (?:was )?swapped\s+(\d+)\s+minutes? ago",
            r"sim swap.{0,35}?(\d+)\s+minutes? ago or less",
        ],
    )

    # Failed-login count
    failed_count = _find_threshold(
        low,
        [
            r"failed to log in\s+(\d+)\s+or more times",
            r"failed login[s]?\s+(\d+)\s+or more times",
            r"failed to log in at least\s+(\d+)\s+times",

            # New wording support
            r"failed logins?\s+in the last\s+\d+\s+minutes?\s+(?:are|were)\s+(\d+)\s+or more",
        ],
    )

    # Failed-login time window
    failed_window = _find_threshold(
        low,
        [
            r"in the\s+(\d+)\s+minutes? before",
            r"over the preceding\s+(\d+)\s+minutes?",

            # New wording support
            r"in the last\s+(\d+)\s+minutes?",
        ],
    )

    # New payee
    new_payee = any(p in low for p in [
        "payee they have never paid before",
        "payee this customer has never paid before",
        "new payee",
    ])

    # Amount threshold
    amount_limit = _find_threshold(
        low,
        [
            r"amount is\s+(\d+)\s+taka or more",
            r"amount is at least\s+(\d+)\s+taka",
            r"amount of\s+(\d+)\s+taka or more",
        ],
    )

    # Outgoing payment count
    out_count = _find_threshold(
        low,
        [
            r"at least\s+(\d+)\s+outgoing payment",
            r"already sent\s+(\d+)\s+or more outgoing payment",
            r"already made\s+(\d+)\s+outgoing payment",
        ],
    )

    out_window = _find_threshold(
        low,
        [
            r"in the\s+(\d+)\s+minutes? before this one",
            r"in the\s+(\d+)\s+minutes? before this event",
        ],
    )

    children = []

    if sim_limit is not None:
        children.append({
            "fact": "f.mins_since_sim_swap",
            "op": "lte",
            "value": sim_limit,
        })

    if new_payee:
        children.append({
            "fact": "counterparty.is_new",
            "op": "eq",
            "value": True,
        })

    alternatives = []

    if amount_limit is not None:
        alternatives.append({
            "fact": "event.amount",
            "op": "gte",
            "value": amount_limit,
        })

    if out_count is not None:
        window = out_window if out_window is not None else 10

        alternatives.append({
            "fact": f"f.out_count_{window}m",
            "op": "gte",
            "value": out_count,
        })

    # Identify failed-login rule
    if failed_count is not None and failed_window is not None:

        children = [
            {
                "fact": f"f.failed_logins_{failed_window}m",
                "op": "gte",
                "value": failed_count,
            }
        ]

        if sim_limit is not None:
            children.append({
                "fact": "f.mins_since_sim_swap",
                "op": "lte",
                "value": sim_limit,
            })

        when = {"all": children}

    elif alternatives:
        children.append({"any": alternatives})
        when = {"all": children}

    else:
        raise ValueError(f"Unsupported rule wording: {text}")

    # Decision
    if "decline" in low:
        decision = "DECLINE"
    elif "hold" in low:
        decision = "HOLD"
    elif "approve" in low:
        decision = "APPROVE"
    else:
        raise ValueError("Rule outcome decision not recognized")

    # Reason code
    reason = "NONE"

    for phrase, code in REASON_MAP.items():
        if phrase in low:
            reason = code
            break

    # Freeze
    freeze = "freeze the account" in low

    return {
        "id": rule["id"],
        "priority": rule["priority"],
        "enabled": rule["enabled"],
        "when": when,
        "then": {
            "decision": decision,
            "reason": reason,
            "freeze": freeze,
        },
        "stop": (
            "don't check any further rules" in low
            or "do not check any further rules" in low
        ),
    }


def compile_ruleset(ruleset):
    compiled = []

    for rule in ruleset.get("rules", []):
        if rule.get("enabled", True):
            compiled.append(compile_rule(rule))

    return {
        "version": ruleset.get("version"),
        "default": ruleset.get(
            "default",
            {"decision": "APPROVE", "reason": "NONE"},
        ),
        "rules": sorted(
            compiled,
            key=lambda r: (r["priority"], r["id"]),
        ),
    }
