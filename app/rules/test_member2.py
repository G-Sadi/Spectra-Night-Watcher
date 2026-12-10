from rules.rule_parser import compile_ruleset
from rules.rule_engine import evaluate_rules

def test_p03_rato03():
    ruleset = {
        "version": "R-2",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R-ATO-02", "priority": 10, "enabled": True,
                "text": "Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules."
            },
            {
                "id": "R-ATO-03", "priority": 20, "enabled": True,
                "text": "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest."
            }
        ]
    }
    session = {
        "history": [
            {"seq": 2, "type": "LOGIN", "ts": "2026-12-10T22:40:00+06:00",
             "customer": {"id": "C-113"}, "success": False},
            {"seq": 3, "type": "LOGIN", "ts": "2026-12-10T23:03:00+06:00",
             "customer": {"id": "C-113"}, "success": False},
            {"seq": 4, "type": "SIM_SWAP", "ts": "2026-12-10T23:05:00+06:00",
             "customer": {"id": "C-113"}}
        ],
        "accounts": {"A-113": {"balance": 80000}},
        "confirmed_fraud_payees": set()
    }
    event = {
        "seq": 6, "type": "TRANSFER", "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-113", "amount": 15000,
        "customer": {"id": "C-113", "home_geo": "Rajshahi", "avg_monthly_out": 30000},
        "geo": "Dhaka",
        "counterparty": {"account_id": "X-771", "first_seen": None}
    }
    result = evaluate_rules(event, session, ruleset)
    assert result["decision"] == "HOLD"
    assert result["reason_codes"] == ["ACCOUNT_TAKEOVER"]
    assert result["matched_rules"] == ["R-ATO-03"]
    assert result["facts"]["f.failed_logins_45m"] == 2
    assert result["facts"]["f.mins_since_sim_swap"] == 15
    assert result["facts"]["f.out_count_10m"] == 0
