
from datetime import datetime, date
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")

MONEY_OUT = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY",
}


def get_path(obj, dotted):
    cur = obj

    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]

    return cur


def parse_timestamp(value):
    if not isinstance(value, str):
        return None

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def is_money_out(event):
    return event.get("type") in MONEY_OUT


def build_builtin_facts(event, session):
    result = {}
    typ = event.get("type")

    if is_money_out(event):
        account_id = event.get("account_id")
        account = session.get("accounts", {}).get(account_id, {})

        result["account.balance"] = account.get("balance")

        ts = parse_timestamp(event.get("ts"))

        if ts is not None:
            result["txn.hour"] = ts.astimezone(DHAKA).hour

        customer = event.get("customer") or {}

        if (
            event.get("geo") is not None
            and customer.get("home_geo") is not None
        ):
            result["txn.geo_is_home"] = (
                event["geo"] == customer["home_geo"]
            )

        avg = customer.get("avg_monthly_out")
        amount = event.get("amount")

        if (
            isinstance(avg, int)
            and not isinstance(avg, bool)
            and isinstance(amount, int)
            and not isinstance(amount, bool)
        ):
            result["txn.amount_pct_of_monthly_avg"] = (
                amount * 100 // max(1, avg)
            )

    if typ == "TRANSFER":
        cp = event.get("counterparty") or {}
        first_seen = cp.get("first_seen")

        result["counterparty.is_new"] = first_seen is None

        if first_seen is not None:
            try:
                first_date = date.fromisoformat(first_seen)
                now = parse_timestamp(event.get("ts"))

                if now is not None:
                    result["counterparty.first_seen_days"] = (
                        now.astimezone(DHAKA).date() - first_date
                    ).days
            except (ValueError, TypeError):
                pass

        cp_account_id = cp.get("account_id")

        result["counterparty.confirmed_fraud"] = (
            cp_account_id
            in session.get("confirmed_fraud_payees", set())
        )

        # Find the latest earlier matching beneficiary-add event.
        current_ts = parse_timestamp(event.get("ts"))
        customer_id = (event.get("customer") or {}).get("id")

        if current_ts is not None and customer_id is not None:
            latest_add = None

            for previous in session.get("history", []):
                if previous.get("type") != "BENEFICIARY_ADD":
                    continue

                previous_customer = (
                    previous.get("customer") or {}
                ).get("id")

                beneficiary_id = (
                    previous.get("beneficiary") or {}
                ).get("account_id")

                if (
                    previous_customer != customer_id
                    or beneficiary_id != cp_account_id
                ):
                    continue

                previous_ts = parse_timestamp(previous.get("ts"))

                if previous_ts is None:
                    continue

                elapsed = (
                    current_ts - previous_ts
                ).total_seconds()

                if elapsed < 0:
                    continue

                if latest_add is None or previous_ts > latest_add:
                    latest_add = previous_ts

            if latest_add is not None:
                result["counterparty.mins_since_beneficiary_add"] = (
                    int((current_ts - latest_add).total_seconds()) // 60
                )

    return result


def resolve_fact(name, event, session, features=None, builtins=None):
    if name.startswith("event."):
        return get_path(event, name[len("event."):])

    if name.startswith("f."):
        return (features or {}).get(name)

    return (builtins or {}).get(name)
