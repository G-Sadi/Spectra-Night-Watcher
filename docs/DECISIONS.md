# Night Watch Architecture Decisions

1. **Single-Process In-Memory State (`--workers 1`)**:
   Session state (accounts, reserved holds, frozen set, event history, and active rulesets) is stored in-memory per `session_id` under a per-session `asyncio.Lock`. This avoids distributed lock/DB round-trips on the hot decision path.

2. **Strict Integer-Only Currency Math**:
   All monetary amounts, balances, and thresholds are validated as strict Python `int` (`type(v) is int`, rejecting `bool` and `float`).

3. **LLM Isolation & Deterministic Evaluation**:
   Gemini is used exclusively during `SESSION_START` / `RULES_UPDATE` to compile English rule text into a structured JSON AST, cached by SHA-256 of rule text. Transaction payloads, memos, and decisions are never sent to an LLM.

4. **Raw JSON Parsing**:
   `POST /decide` reads raw request bytes and parses/validates manually so FastAPI never emits automatic 422s, preserving exact `400` / `409` / `422` domain error codes.

5. **Out-of-Order Sequencing with Non-Resetting Gap Timer**:
   Out-of-order events are held in `pending[seq]` and await `asyncio.shield(fut)`. A single gap timer (`GAP_TIMEOUT_MS`, default 1500ms) is armed for `next_seq` without resetting on new arrivals, advancing `next_seq = min(pending)` on timeout.
