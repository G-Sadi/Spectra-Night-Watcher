from rules.rule_parser import _find_threshold

text = "failed logins in the last 45 minutes are 2 or more"

count = _find_threshold(
    text,
    [r"failed logins in the last 45 minutes are\s+(\d+)\s+or more"]
)

print("Detected threshold:", count)
