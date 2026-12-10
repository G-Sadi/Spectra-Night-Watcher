# Member 2 — Rule Engine (P-03 starter)

This folder contains a deterministic starter implementation for the Member 2 module.

## Scope
- Compiles the two P-03 rule patterns (R-ATO-02 and R-ATO-03) from the supplied English wording.
- Evaluates compiled `all`, `any`, `not` conditions.
- Implements strict comparison operators from the Rule Language.
- Calculates the three P-03 features:
  - `f.mins_since_sim_swap`
  - `f.failed_logins_45m`
  - `f.out_count_10m`
- Resolves `event.*` fields and the built-in facts needed by P-03.

**Important:** This is a working P-03 starter, not a complete compiler for every possible hidden English rule or the full keyword table. Extend the parser and feature calculator against the official Rule Language before treating it as submission-ready.

## Setup in VS Code
1. Create/open your team's repository folder.
2. Copy this `rules` folder into the repo.
3. Open VS Code terminal and run:
   ```bash
   py -m venv .venv
   .venv\\Scripts\\activate
   pip install -r requirements.txt
   ```
4. Keep the folder name `rules` and put these files inside it.
5. Import with:
   ```python
   from rules.rule_engine import evaluate_rules
   ```

## Interface with Member 1
```python
result = evaluate_rules(event, session, ruleset)
```
`session` should look like:
```python
{
    "history": [earlier_valid_events_in_seq_order],
    "accounts": {"A-113": {"balance": 80000}},
    "confirmed_fraud_payees": set()
}
```
`ruleset` is the current raw ruleset object from SESSION_START / RULES_UPDATE.

The returned dictionary contains `decision`, `reason_codes`, `matched_rules`, `freeze`, `facts`, and `features`.

## Important integration note
Member 1 must call this only after the event has reached the correct seq turn. Add the current event to `session["history"]` only after the rule evaluation / event processing is complete, so the current event is not accidentally counted as a prior event.
