# Night Watch — Real-Time Banking Fraud Rule Engine

Low-latency, single-process HTTP decision service for real-time banking fraud enforcement across out-of-order event streams, dynamic natural-language rulesets, and concurrent account traffic.

---

## Architecture Overview

- **Runtime**: Python 3.11+, FastAPI, Uvicorn (`--workers 1`), in-memory per-`session_id` state.
- **Zero Database Overhead**: Isolated `SessionState` per `session_id` protected by a dedicated `asyncio.Lock`.
- **Integer-Only Ledger Math**: All balances, transaction amounts, reserves, and thresholds are strict Python `int` (booleans and floats are rejected at the API boundary).
- **LLM Isolation**: Natural-language fraud rules arriving in `SESSION_START` and `RULES_UPDATE` are compiled into typed JSON ASTs via Gemini (`gemini-3.5-flash-lite`, `temperature=0.0`) and cached by SHA-256 of the rule text. Customer memos, PII, and transaction decisions are never sent to any LLM.

```
night-watch/
├── app/
│   ├── main.py              # FastAPI app, GET/HEAD /health, raw-bytes POST /decide, JSON error handlers
│   ├── config.py            # Environment settings (GEMINI_API_KEY, GEMINI_MODEL, timeouts)
│   ├── api/
│   │   ├── errors.py        # Domain exceptions -> HTTP status + {"error": CODE}
│   │   └── validation.py    # Manual JSON parsing, 15-type schema & strict type checks
│   ├── session/
│   │   ├── registry.py      # Isolated session_id -> SessionState store
│   │   ├── state.py         # Accounts, reserves, frozen set, open holds, history, hourly hold counts
│   │   └── sequencer.py     # Per-session ordering, SHA-256 idempotency, gap timer, async compile
│   ├── domain/
│   │   ├── pipeline.py      # 7-step synchronous money-out decision pipeline
│   │   ├── ledger.py        # Credit, debit, reserve, release, capture, INTERNAL transfer mechanics
│   │   └── verdicts.py      # ANALYST_VERDICT hold resolution & confirmed_fraud_payees tracking
│   ├── features/
│   │   ├── registry.py      # Declarative spec table for all f.* window features
│   │   ├── compute.py       # 6 generic aggregators: count, distinct, sum, max, latest, mins_since
│   │   └── facts.py         # event.*, 8 built-in facts, and referenced f.* feature resolution
│   └── rules/
│       ├── models.py        # Typed AST nodes & strict JSON schema parser
│       ├── keywords.py      # Authoritative keyword allowlist
│       ├── compiler.py      # Async parallel Gemini compiler with SHA-256 cache & 422 fallback
│       ├── evaluator.py     # Strict-typed AST evaluator
│       └── combine.py       # Multi-match precedence (DECLINE > HOLD > APPROVE)
├── fixtures/
│   └── Night_Watch_Night_0.json
├── scripts/
│   └── load_test.py         # 30-request concurrent rush-hour & multi-session stress test
├── tests/
│   ├── test_validation.py
│   ├── test_sequencer.py
│   ├── test_ledger.py
│   ├── test_features.py
│   ├── test_evaluator.py
│   └── replay_night0.py     # OOO wave replay & field-by-field diff against Night_Watch_Night_0.json
├── docs/
│   └── DECISIONS.md
├── Dockerfile
├── pytest.ini
└── requirements.txt
```

---

## API Contract

### `GET /health` & `HEAD /health`
Returns HTTP `200` with `{"status": "ok"}`.

### `POST /decide`
Reads raw request bytes and validates all 15 event types (`SESSION_START`, `SESSION_END`, `RULES_UPDATE`, `LOGIN`, `DEVICE_CHANGE`, `SIM_SWAP`, `PASSWORD_RESET`, `BENEFICIARY_ADD`, `ANALYST_VERDICT`, `SALARY_CREDIT`, `REMITTANCE_IN`, `TRANSFER`, `MFS_CASHOUT`, `CARD_TXN`, `BILL_PAY`).

- **Error Responses** (`{"error": "<CODE>"}`):
  - `400`: `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT` (never mutates state or occupies `seq`)
  - `409`: `PAYLOAD_MISMATCH`, `STALE_SEQ`
  - `422`: `COMPILATION_FAILED` (on `SESSION_START` or `RULES_UPDATE`; occupies `seq` and caches `422` for duplicates)

---

## Decision Pipeline & Guarantees

1. **Sequencer & Out-of-Order Recovery**: Events are ordered per `session_id` by `seq`. Out-of-order arrivals wait in `pending[seq]` via `asyncio.shield` while a single non-resetting `gap_timeout_ms` (1500ms) timer advances `next_seq = min(pending)` on lost events.
2. **Idempotency**: Canonical JSON SHA-256 digests (`sort_keys=True, separators=(",", ":")`) guarantee identical responses for duplicate `seq` deliveries—even after mid-night `RULES_UPDATE` changes—and return `409 PAYLOAD_MISMATCH` on conflicting payloads.
3. **7-Step Money-Out Pipeline**:
   1. Money-in (`SALARY_CREDIT`, `REMITTANCE_IN`) credits immediately (even on frozen accounts).
   2. Frozen account check -> `DECLINE` (`ACCOUNT_FROZEN`).
   3. Available balance check -> `DECLINE` (`INSUFFICIENT_FUNDS`).
   4. Rule engine evaluation in `(priority, id)` order; populates `facts` exclusively for enabled rules' referenced built-in facts and `f.*` features.
   5. Dhaka-hour `hold_capacity_per_hour` enforcement (`HOLD_CAPACITY_EXCEEDED` -> `APPROVE`, non-refunding).
   6. Permanent session `FREEZE` when a winning `DECLINE` rule sets `freeze: true`.
   7. Ledger mutation (`APPROVE` debits & credits `INTERNAL` receiver; `HOLD` reserves funds; `DECLINE` is a no-op) and history recording.

---

## Local Setup & Running

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set GEMINI_API_KEY in .env

uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

### Docker

```bash
docker build -t night-watch .
docker run --rm -p 8000:8000 --env-file .env night-watch
```

---

## Verification

```bash
# Unit test suite (validation, sequencer, ledger, features, evaluator)
pytest -v

# Night 0 replay (local ASGI or against a live BASE_URL)
pytest tests/replay_night0.py -v
BASE_URL=http://127.0.0.1:8000 python tests/replay_night0.py

# 30-request concurrent multi-session & single-account rush-hour test
python scripts/load_test.py
```
