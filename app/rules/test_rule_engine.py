
import sys
from pathlib import Path

# Allow importing the project as a package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rules.rule_engine import evaluate_rules


def make_ruleset():
    return {
        "version": "R-2",
        "default": {
            "decision": "APPROVE",
            "reason": "NONE"
        },
        "rules": [
            {
                "id": "R-ATO-02",
                "priority": 10,
                "enabled": True,
                "text": (
                    "Decline it as an account takeover and freeze "
                    "the account when three things come together: "
                    "the customer's SIM was swapped 60 minutes ago "
                    "or less, it's a transfer to a payee this customer "
                    "has never paid before, and either the amount is "
                    "at least 50000 Taka or this account already made "
                    "at least 1 outgoing payment (a transfer, MFS "
                    "cash-out, card payment or bill payment) in the "
                    "10 minutes before this one. Once that matches, "
                    "don't check any further rules."
                )
            },
            {
                "id": "R-ATO-03",
                "priority": 20,
                "enabled": True,
                "text": (
                    "If the customer has failed to log in 2 or more "
                    "times in the last 45 minutes, and their SIM was "
                    "swapped 60 minutes ago or less, hold it for "
                    "the analysts as an account takeover, and keep "
                    "checking the rest."
                )
            }
        ]
    }


def make_event(amount=15000):
    return {
        "type": "TRANSFER",
        "seq": 6,
        "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-113",
        "amount": amount,
        "customer": {
            "id": "C-113",
            "home_geo": "Rajshahi",
            "avg_monthly_out": 30000
        },
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "X-771",
            "first_seen": None
        }
    }


def make_session():
    return {
        "accounts": {
            "A-113": {"balance": 100000}
        },
        "confirmed_fraud_payees": set(),
        "history": [
            {
                "type": "SIM_SWAP",
                "seq": 2,
                "ts": "2026-12-10T23:05:00+06:00",
                "customer": {"id": "C-113"}
            },
            {
                "type": "LOGIN",
                "seq": 3,
                "ts": "2026-12-10T23:00:00+06:00",
                "customer": {"id": "C-113"},
                "device_id": "D-1",
                "success": False
            },
            {
                "type": "LOGIN",
                "seq": 4,
                "ts": "2026-12-10T23:02:00+06:00",
                "customer": {"id": "C-113"},
                "device_id": "D-1",
                "success": False
            }
        ]
    }


def test_p03_returns_hold():
    result = evaluate_rules(
        make_event(),
        make_session(),
        make_ruleset()
    )

    assert result["decision"] == "HOLD"
    assert result["matched_rules"] == ["R-ATO-03"]
    assert result["reason_codes"] == ["ACCOUNT_TAKEOVER"]


def test_stop_true_stops_later_rules():
    result = evaluate_rules(
        make_event(amount=60000),
        make_session(),
        make_ruleset()
    )

    assert result["decision"] == "DECLINE"
    assert result["matched_rules"] == ["R-ATO-02"]
    assert result["freeze"] is True


def test_default_when_no_rules_match():
    ruleset = {
        "default": {
            "decision": "APPROVE",
            "reason": "NONE"
        },
        "rules": []
    }

    result = evaluate_rules(
        make_event(),
        make_session(),
        ruleset
    )

    assert result["decision"] == "APPROVE"
    assert result["matched_rules"] == []
