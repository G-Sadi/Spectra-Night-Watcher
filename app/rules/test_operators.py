from rules.operators import compare

def test_operators():

    assert compare(10, "eq", 10) is True
    assert compare(10, "neq", 5) is True

    assert compare(10, "gt", 5) is True
    assert compare(10, "gte", 10) is True

    assert compare(5, "lt", 10) is True
    assert compare(5, "lte", 5) is True

    assert compare("login", "in", ["login", "transfer"]) is True
    assert compare("logout", "not_in", ["login", "transfer"]) is True

    assert compare("Payment failed", "contains_any", ["failed"]) is True

    assert compare(None, "is_missing") is True

    # Boolean must not behave like an integer
    assert compare(True, "eq", 1) is False
    assert compare(True, "gte", 1) is False

    # Empty string must match a present string
    assert compare("hello", "contains_any", [""]) is True

    print("All operator tests passed!")


if __name__ == "__main__":
    test_operators()
