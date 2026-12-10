import unicodedata

def _same_json_type(a, b):
    # bool is a subclass of int in Python, but not in JSON's type system.
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return True
    return type(a) is type(b)

def compare(value, op, target=None):
    if op == "is_missing":
        return value is None
    if value is None:
        return False

    if op in ("eq", "neq"):
        if not _same_json_type(value, target):
            return False
        equal = value == target
        return equal if op == "eq" else not equal

    if op in ("gt", "gte", "lt", "lte"):
        if isinstance(value, bool) or not isinstance(value, int):
            return False
        if isinstance(target, bool) or not isinstance(target, int):
            return False
        return {
            "gt": value > target,
            "gte": value >= target,
            "lt": value < target,
            "lte": value <= target,
        }[op]

    if op in ("in", "not_in"):
        if not isinstance(target, list):
            return False
        found = any(_same_json_type(value, x) and value == x for x in target)
        return found if op == "in" else not found

    if op == "contains_any":
        if not isinstance(value, str) or not isinstance(target, list):
            return False
        left = unicodedata.normalize("NFC", value).lower()
        return any(
            isinstance(x, str)
            and unicodedata.normalize("NFC", x).lower() in left
            for x in target
        )
    return False
