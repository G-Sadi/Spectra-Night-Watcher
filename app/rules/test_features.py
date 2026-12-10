
from rules.feature_calculator import calculate_features


def test_failed_logins_45m():
    history = [
        {
            "seq": 1,
            "type": "LOGIN",
            "ts": "2026-12-10T10:00:00+00:00",
            "customer": {"id": "C1"},
            "success": False,
        },
        {
            "seq": 2,
            "type": "LOGIN",
            "ts": "2026-12-10T10:10:00+00:00",
            "customer": {"id": "C1"},
            "success": True,
        },
    ]

    current = {
        "seq": 3,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+00:00",
        "customer": {"id": "C1"},
        "account_id": "A1",
        "amount": 500,
    }

    result = calculate_features(current, history)
    assert result["f.failed_logins_45m"] == 1


def test_out_count_and_sum():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:25:00+00:00",
            "account_id": "A1",
            "amount": 100,
        }
    ]

    current = {
        "seq": 2,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+00:00",
        "account_id": "A1",
        "amount": 200,
    }

    result = calculate_features(current, history)

    assert result["f.out_count_10m"] == 1
    assert result["f.out_sum_30m"] == 100
    assert result["f.out_sum_30m_inc"] == 300


def test_card_features():
    history = [
        {
            "seq": 1,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:25:00+00:00",
            "card_id": "CARD1",
            "amount": 100,
        }
    ]

    current = {
        "seq": 2,
        "type": "CARD_TXN",
        "ts": "2026-12-10T10:30:00+00:00",
        "card_id": "CARD1",
        "amount": 300,
    }

    result = calculate_features(current, history)

    assert result["f.card_count_10m"] == 1
    assert result["f.card_max_120m"] == 300


def test_counterparty_senders():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:20:00+00:00",
            "account_id": "A1",
            "counterparty": {"account_id": "P1"},
            "amount": 100,
        }
    ]

    current = {
        "seq": 2,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+00:00",
        "account_id": "A2",
        "counterparty": {"account_id": "P1"},
        "amount": 200,
    }

    result = calculate_features(current, history)

    assert result["f.cp_senders_30m"] == 2

def test_small_card_10m():
    history = [
        {
            "seq": 1,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:25:00+00:00",
            "card_id": "CARD1",
            "amount": 50,
        },
        {
            "seq": 2,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:27:00+00:00",
            "card_id": "CARD1",
            "amount": 100,
        },
        {
            "seq": 3,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:28:00+00:00",
            "card_id": "CARD1",
            "amount": 150,
        },
    ]

    current = {
        "seq": 4,
        "type": "CARD_TXN",
        "ts": "2026-12-10T10:30:00+00:00",
        "card_id": "CARD1",
        "amount": 300,
    }

    result = calculate_features(current, history)

    assert result["f.small_card_10m"] == 2


def test_tr_max_60m():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:00:00+00:00",
            "account_id": "A1",
            "amount": 500,
        },
        {
            "seq": 2,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:15:00+00:00",
            "account_id": "A1",
            "amount": 1200,
        },
        {
            "seq": 3,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:20:00+00:00",
            "account_id": "A2",
            "amount": 9000,
        },
    ]

    current = {
        "seq": 4,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+00:00",
        "account_id": "A1",
        "amount": 2000,
    }

    result = calculate_features(current, history)

    assert result["f.tr_max_60m"] == 1200


def test_exact_10_minute_boundary():
    history = [
        {
            "seq": 1,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:20:00+06:00",
            "card_id": "CARD1",
            "amount": 100,
        },
        {
            "seq": 2,
            "type": "CARD_TXN",
            "ts": "2026-12-10T10:19:59+06:00",
            "card_id": "CARD1",
            "amount": 50,
        },
    ]

    current = {
        "seq": 3,
        "type": "CARD_TXN",
        "ts": "2026-12-10T10:30:00+06:00",
        "card_id": "CARD1",
        "amount": 300,
    }

    result = calculate_features(current, history)

    assert result["f.small_card_10m"] == 1


def test_other_account_and_card_are_ignored():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:20:00+06:00",
            "account_id": "A1",
            "amount": 500,
        },
        {
            "seq": 2,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:25:00+06:00",
            "account_id": "A2",
            "amount": 9000,
        },
    ]

    current = {
        "seq": 3,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+06:00",
        "account_id": "A1",
        "amount": 2000,
    }

    result = calculate_features(current, history)

    assert result["f.tr_max_60m"] == 500


def test_current_event_not_included_in_tr_max():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:20:00+06:00",
            "account_id": "A1",
            "amount": 100,
        }
    ]

    current = {
        "seq": 2,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+06:00",
        "account_id": "A1",
        "amount": 5000,
    }

    result = calculate_features(current, history)

    assert result["f.tr_max_60m"] == 100


def test_boolean_amount_is_not_counted_as_money():
    history = [
        {
            "seq": 1,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:20:00+06:00",
            "account_id": "A1",
            "amount": True,
        },
        {
            "seq": 2,
            "type": "TRANSFER",
            "ts": "2026-12-10T10:25:00+06:00",
            "account_id": "A1",
            "amount": 500,
        },
    ]

    current = {
        "seq": 3,
        "type": "TRANSFER",
        "ts": "2026-12-10T10:30:00+06:00",
        "account_id": "A1",
        "amount": 1000,
    }

    result = calculate_features(current, history)

    assert result["f.out_sum_30m"] == 500
    assert result["f.tr_max_60m"] == 500
