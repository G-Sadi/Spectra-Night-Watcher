
from datetime import datetime, timezone

OUT_TYPES = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY",
}

def _dt(event):
    """Parse an event timestamp into a comparable datetime."""
    value = event.get("ts")

    if not isinstance(value, str):
        return None

    try:
        dt = datetime.fromisoformat(value)

        # Normalize timestamps to UTC.
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def _value(event, dotted):
    cur = event

    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]

    return cur


def _same(a, b):
    return (
        a is not None
        and b is not None
        and type(a) is type(b)
        and a == b
    )


def _distinct_count(values):
    unique = []

    for value in values:
        if value is None:
            continue

        if not any(_same(value, old) for old in unique):
            unique.append(value)

    return len(unique)


def _prior_rows(event, history, event_types, key_path,
                key_value, window=None, current=False):

    now = _dt(event)

    if now is None or key_value is None:
        return []

    rows = []

    for old in history:
        if old.get("seq", 0) >= event.get("seq", 0):
            continue

        if old.get("type") not in event_types:
            continue

        if not _same(_value(old, key_path), key_value):
            continue

        old_ts = _dt(old)

        if old_ts is None:
            continue

        minutes = (now - old_ts).total_seconds() / 60

        if minutes < 0:
            continue

        if window is not None and minutes > window:
            continue

        rows.append(old)

    if current and event.get("type") in event_types:
        if _same(_value(event, key_path), key_value):
            rows.append(event)

    return rows


def _sum_amount(rows):
    total = 0

    for row in rows:
        amount = row.get("amount")

        if isinstance(amount, int) and not isinstance(amount, bool):
            total += amount

    return total


def _max_amount(rows):
    amounts = [
        row["amount"]
        for row in rows
        if isinstance(row.get("amount"), int)
        and not isinstance(row.get("amount"), bool)
    ]

    return max(amounts) if amounts else None


def _latest(rows):
    valid = [(row, _dt(row)) for row in rows]
    valid = [(row, ts) for row, ts in valid if ts is not None]

    if not valid:
        return None

    return max(valid, key=lambda item: item[1])[0]


def _minutes_since(event, rows):
    latest = _latest(rows)

    if latest is None:
        return None

    now = _dt(event)
    previous = _dt(latest)

    if now is None or previous is None:
        return None

    seconds = (now - previous).total_seconds()

    if seconds < 0:
        return None

    return int(seconds // 60)


def calculate_features(event, history):
    """
    Calculate features defined in the BYTE CITY Rule Language
    keyword table.

    history must contain earlier valid, nonduplicate events
    in sequence order. Current-event inclusion is feature-specific.
    """

    result = {}

    typ = event.get("type")
    customer_id = _value(event, "customer.id")
    account_id = event.get("account_id")
    device_id = event.get("device_id")
    card_id = event.get("card_id")
    counterparty_id = _value(event, "counterparty.account_id")

    def rows(types, path, key, window=None, current=False):
        return _prior_rows(
            event, history, types, path, key, window, current
        )

    # --------------------------------------------------
    # LOGIN FEATURES
    # --------------------------------------------------

    if customer_id is not None:

        failed_types = {"LOGIN"}

        for window in (20, 30, 45, 60):
            matching = [
                h for h in rows(
                    failed_types, "customer.id", customer_id, window
                )
                if _value(h, "success") is False
            ]

            result[f"f.failed_logins_{window}m"] = len(matching)

        failed_25 = [
            h for h in rows(
                {"LOGIN"}, "customer.id", customer_id, 25
            )
            if _value(h, "success") is False
        ]

        result["f.failed_25m"] = len(failed_25)

        # Latest successful and failed login
        logins = rows({"LOGIN"}, "customer.id", customer_id)

        result["f.mins_since_fail"] = _minutes_since(
            event,
            [h for h in logins if _value(h, "success") is False]
        )

        result["f.mins_since_login"] = _minutes_since(
            event,
            [h for h in logins if _value(h, "success") is True]
        )

        # Distinct devices used by this customer
        device_rows = rows(
            {"LOGIN"}, "customer.id", customer_id, 60
        )

        result["f.devices_60m"] = _distinct_count(
            [_value(h, "device_id") for h in device_rows]
        )

    # --------------------------------------------------
    # SIM SWAP AND DEVICE CHANGE
    # --------------------------------------------------

    if customer_id is not None:

        swaps = rows(
            {"SIM_SWAP"}, "customer.id", customer_id
        )

        result["f.mins_since_sim_swap"] = _minutes_since(
            event, swaps
        )

        changes = rows(
            {"DEVICE_CHANGE"}, "customer.id", customer_id
        )

        result["f.mins_since_device_change"] = _minutes_since(
            event, changes
        )

        latest_change = _latest(changes)

        if latest_change is not None:
            new_device = latest_change.get("new_device_id")

            if new_device is not None:
                result["f.new_device"] = new_device

    # --------------------------------------------------
    # ACCOUNT OUTGOING FEATURES
    # --------------------------------------------------

    if account_id is not None:

        for window in (10, 15, 20, 25, 30):
            matching = rows(
                OUT_TYPES, "account_id", account_id, window
            )

            result[f"f.out_count_{window}m"] = len(matching)

        out_60 = rows(
            OUT_TYPES, "account_id", account_id, 60
        )

        result["f.out_cnt_60m"] = len(out_60)

        result["f.mins_since_out"] = _minutes_since(
            event,
            rows(OUT_TYPES, "account_id", account_id)
        )

        for window in (15, 30, 60, 90):
            matching = rows(
                OUT_TYPES, "account_id", account_id, window
            )

            result[f"f.out_sum_{window}m"] = _sum_amount(matching)

        # Current event is included for this feature only.
        out_30_inc = rows(
            OUT_TYPES, "account_id", account_id, 30, current=True
        )

        result["f.out_sum_30m_inc"] = _sum_amount(out_30_inc)

        # Earlier transfers to new/unknown counterparties
        new_payee_rows = rows(
            {"TRANSFER"}, "account_id", account_id, 90
        )

        new_payee_rows = [
            h for h in new_payee_rows
            if _value(h, "counterparty.first_seen") is None
        ]

        result["f.out_new_sum_90m"] = _sum_amount(
            new_payee_rows
        )

        # Latest outgoing memo
        transfers = rows(
            {"TRANSFER"}, "account_id", account_id
        )

        latest_transfer = _latest(transfers)

        if latest_transfer is not None:
            memo = latest_transfer.get("memo")

            if memo is not None:
                result["f.last_memo"] = memo

        transfer_cashouts = rows(
            {"TRANSFER", "MFS_CASHOUT"},
            "account_id",
            account_id
        )

        latest_out = _latest(transfer_cashouts)

        if latest_out is not None:
            memo = latest_out.get("memo")

            if memo is not None:
                result["f.last_out_memo"] = memo

        # Cash-out features
        cashouts = rows(
            {"MFS_CASHOUT"}, "account_id", account_id, 10
        )

        result["f.cashouts_10m"] = len(cashouts)

        cash_max_rows = rows(
            {"MFS_CASHOUT"}, "account_id", account_id, 45
        )

        cash_max = _max_amount(cash_max_rows)

        if cash_max is not None:
            result["f.cash_max_45m"] = cash_max

        bills = rows(
            {"BILL_PAY"}, "account_id", account_id, 20
        )

        result["f.bills_20m"] = len(bills)
        
        # Largest earlier transfer in the last 60 minutes
        transfer_rows = rows(
            {"TRANSFER"}, "account_id", account_id, 60
        )

        transfer_max = _max_amount(transfer_rows)

        if transfer_max is not None:
            result["f.tr_max_60m"] = transfer_max

    # --------------------------------------------------
    # CUSTOMER CASH-OUT AND AMOUNT FEATURES
    # --------------------------------------------------

    if customer_id is not None:

        cash_customer = rows(
            {"MFS_CASHOUT"}, "customer.id", customer_id, 60
        )

        result["f.cash_count_60m"] = len(cash_customer)

        customer_amount_rows = rows(
            {"TRANSFER", "LOGIN"},
            "customer.id",
            customer_id,
            60
        )

        result["f.cust_amt_60m"] = _sum_amount(
            customer_amount_rows
        )

    # --------------------------------------------------
    # DEVICE FEATURES
    # --------------------------------------------------

    if device_id is not None:

        device_failures = [
            h for h in rows(
                {"LOGIN"}, "device_id", device_id, 30
            )
            if _value(h, "success") is False
        ]

        result["f.dev_fail_30m"] = len(device_failures)

        device_people = rows(
            {"LOGIN", "TRANSFER"}, "device_id", device_id, 60
        )

        result["f.dev_people_60m"] = _distinct_count(
            [_value(h, "customer.id") for h in device_people]
        )

        big_device_rows = rows(
            {"TRANSFER", "MFS_CASHOUT"},
            "device_id",
            device_id,
            60
        )

        result["f.dev_big_60m"] = sum(
            1 for h in big_device_rows
            if isinstance(h.get("amount"), int)
            and not isinstance(h.get("amount"), bool)
            and h["amount"] >= 10000
        )

    # --------------------------------------------------
    # CARD FEATURES
    # --------------------------------------------------

    if card_id is not None:

        for window in (5, 10, 15, 30):
            matching = rows(
                {"CARD_TXN"}, "card_id", card_id, window
            )

            if window == 5:
                name = "f.card_cnt_5m"
            elif window == 10:
                name = "f.card_count_10m"
            elif window == 15:
                name = "f.card_txn_15m"
            else:
                name = "f.card_30m"

            result[name] = len(matching)

        card_max_120 = rows(
            {"CARD_TXN"}, "card_id", card_id, 120, current=True
        )

        maximum = _max_amount(card_max_120)

        if maximum is not None:
            result["f.card_max_120m"] = maximum

        card_max_30 = rows(
            {"CARD_TXN"}, "card_id", card_id, 30
        )

        maximum = _max_amount(card_max_30)

        if maximum is not None:
            result["f.card_max_30m"] = maximum

        # Small card transactions in the last 10 minutes
        small_card_rows = rows(
            {"CARD_TXN"}, "card_id", card_id, 10
        )

        result["f.small_card_10m"] = sum(
            1 for h in small_card_rows
            if isinstance(h.get("amount"), int)
            and not isinstance(h.get("amount"), bool)
            and h["amount"] <= 100
        )

    # --------------------------------------------------
    # COUNTERPARTY / PAYEE FEATURES
    # --------------------------------------------------

    if counterparty_id is not None:

        payee_rows_60 = rows(
            {"TRANSFER"},
            "counterparty.account_id",
            counterparty_id,
            60
        )

        result["f.payers_60m"] = _distinct_count(
            [h.get("account_id") for h in payee_rows_60]
        )

        cp_30 = rows(
            {"TRANSFER"},
            "counterparty.account_id",
            counterparty_id,
            30,
            current=True
        )

        result["f.cp_senders_30m"] = _distinct_count(
            [h.get("account_id") for h in cp_30]
        )

        senders_15 = rows(
            {"TRANSFER"},
            "counterparty.account_id",
            counterparty_id,
            15,
            current=True
        )

        result["f.senders_15m"] = _distinct_count(
            [h.get("account_id") for h in senders_15]
        )

        senders_60 = rows(
            {"TRANSFER"},
            "counterparty.account_id",
            counterparty_id,
            60,
            current=True
        )

        result["f.senders_to_cp_60m"] = _distinct_count(
            [h.get("account_id") for h in senders_60]
        )

    # --------------------------------------------------
    # MFS AGENT FEATURE
    # --------------------------------------------------

    if account_id is not None:

        agents = rows(
            {"MFS_CASHOUT"},
            "account_id",
            account_id,
            90,
            current=True
        )

        result["f.agents_90m"] = _distinct_count(
            [h.get("agent_id") for h in agents]
        )

    # --------------------------------------------------
    # PASSWORD RESET FEATURE
    # --------------------------------------------------

    if customer_id is not None:

        resets = rows(
            {"PASSWORD_RESET"},
            "customer.id",
            customer_id
        )

        result["f.mins_since_reset"] = _minutes_since(
            event, resets
        )

        latest_reset = _latest(resets)

        if latest_reset is not None:
            method = latest_reset.get("method")

            if method is not None:
                result["f.last_reset_method"] = method

    return result
