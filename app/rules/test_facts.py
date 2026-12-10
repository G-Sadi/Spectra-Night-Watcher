from rules.facts import build_builtin_facts, resolve_fact

def test_money_out_builtin_facts():
    event = {
        "type": "TRANSFER",
        "ts": "2026-12-10T23:20:00+06:00",
        "account_id": "A-113",
        "amount": 15000,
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

    session = {
        "accounts": {
            "A-113": {"balance": 50000}
        },
        "confirmed_fraud_payees": set(),
        "history": []
    }

    facts = build_builtin_facts(event, session)

    assert facts["account.balance"] == 50000
    assert facts["txn.hour"] == 23
    assert facts["txn.geo_is_home"] is False
    assert facts["txn.amount_pct_of_monthly_avg"] == 50
    assert facts["counterparty.is_new"] is True


def test_counterparty_first_seen_days():
    event = {
        "type": "TRANSFER",
        "ts": "2026-12-10T00:30:00+06:00",
        "customer": {"id": "C-1"},
        "counterparty": {
            "account_id": "X-1",
            "first_seen": "2026-12-09"
        }
    }

    facts = build_builtin_facts(event, {
        "confirmed_fraud_payees": set(),
        "history": []
    })

    assert facts["counterparty.is_new"] is False
    assert facts["counterparty.first_seen_days"] == 1


def test_confirmed_fraud_payee():
    event = {
        "type": "TRANSFER",
        "ts": "2026-12-10T12:00:00+06:00",
        "customer": {"id": "C-1"},
        "counterparty": {
            "account_id": "X-99",
            "first_seen": "2026-12-01"
        }
    }

    session = {
        "confirmed_fraud_payees": {"X-99"},
        "history": []
    }

    facts = build_builtin_facts(event, session)

    assert facts["counterparty.confirmed_fraud"] is True


def test_minutes_since_beneficiary_add():
    event = {
        "type": "TRANSFER",
        "ts": "2026-12-10T12:30:00+06:00",
        "customer": {"id": "C-1"},
        "counterparty": {
            "account_id": "X-5",
            "first_seen": None
        }
    }

    session = {
        "confirmed_fraud_payees": set(),
        "history": [
            {
                "type": "BENEFICIARY_ADD",
                "ts": "2026-12-10T12:00:00+06:00",
                "customer": {"id": "C-1"},
                "beneficiary": {"account_id": "X-5"}
            }
        ]
    }

    facts = build_builtin_facts(event, session)

    assert facts["counterparty.mins_since_beneficiary_add"] == 30


def test_resolve_fact():
    event = {
        "type": "TRANSFER",
        "amount": 500,
        "customer": {"id": "C-1"}
    }

    features = {"f.failed_logins_45m": 2}
    builtins = {"account.balance": 1000}

    assert resolve_fact("event.amount", event, {}, features, builtins) == 500
    assert resolve_fact("event.customer.id", event, {}, features, builtins) == "C-1"
    assert resolve_fact("f.failed_logins_45m", event, {}, features, builtins) == 2
    assert resolve_fact("account.balance", event, {}, features, builtins) == 1000
    assert resolve_fact("unknown.fact", event, {}, features, builtins) is None
